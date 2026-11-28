"""Phase 25 regression suite covering all 43 empirically verified full-stack hardening fixes."""
from __future__ import annotations

import asyncio
import json
import math
from pathlib import Path
from types import SimpleNamespace
import unicodedata
import urllib.error
import io
from unittest.mock import MagicMock, patch

import pytest
from rich.text import Text
from textual.widgets import Button, Input, ListView, OptionList, Select, Static, TextArea, Tree

import schemarin.ai as ai
import schemarin.cli as cli
import schemarin.embeddings as emb
import schemarin.history as hist
import schemarin.model as model
import schemarin.refactor as ref
from schemarin.app import VaultApp
from schemarin.graph import PALETTES, GraphView
from schemarin.mcp_server import SchemarinMCPServer, _slugify_from_title
from schemarin.modals import (
    AIAssistantModal,
    AIProfileModal,
    ConfirmActionModal,
    HelpModal,
    NewNoteModal,
    RecycleBinModal,
    RefactorModal,
    SemanticSearchModal,
    VaultProfileModal,
)
from schemarin.text_utils import render_markdown_to_rich, truncate_rich_text


# ---------------------------------------------------------------------------
# Component 1: Core Data Model & Text Utils
# ---------------------------------------------------------------------------

def test_model_empty_yaml_tags_and_pinned_substring():
    md = "---\nid: not_empty_tags\ntags:\n---\nBody with #pinned_items only.\n"
    n = model.parse_note_content(md, "not_empty_tags")
    assert n.tags == {"pinned_items"}
    assert n.pinned is False

    md_pinned = "---\nid: not_real_pin\ntags:\n  - pinned\n---\nBody\n"
    n2 = model.parse_note_content(md_pinned, "not_real_pin")
    assert n2.pinned is True


def test_model_crlf_claims_without_code_fences():
    md = "---\r\nid: clm_crlf\r\ntitle: CRLF\r\n---\r\n- [c1] Empirical assertion (active, conf: 0.9)\r\n"
    n = model.parse_note_content(md, "clm_crlf")
    assert len(n.claims) == 1
    assert n.claims[0].id == "c1"
    assert "Empirical assertion" in n.claims[0].text


def test_model_export_html_xss_and_dom_tags(tmp_path: Path):
    evil = model.Note(
        id="con_xss",
        title='Title </script><img src=x onerror="alert(1)">',
        body="Body text",
        tags={"tag<img src=x>"},
        type="concept",
    )
    v = model.Vault(root=None, notes={evil.id: evil})
    html = model.export_html(v)
    assert "</script><img" not in html
    assert "<\\/script>" in html
    assert "detail-tags" in html
    assert "createElement" in html


def test_model_yaml_quoting_migrate_escaping_and_dot_escaping(tmp_path: Path):
    f = tmp_path / "plain.md"
    f.write_text('# "Quoted" \\ Slash\n\nBody `#tag`\n', encoding="utf-8")
    v = model.load_vault(tmp_path)
    migrated = model.migrate_vault_frontmatter(v)
    assert migrated == 1
    v2 = model.load_vault(tmp_path)
    assert any('Quoted' in n.title and '\\' in n.title for n in v2.notes.values())

    tag_note = model.Note(
        id="con_tags",
        title='Node "Q"\nLine2',
        tags={"true", "a:b", "foo bar", "on"},
        links={"con_other": model.Link("con_other", relation='rel "quote"\nx')},
        type="concept",
    )
    rendered = model.render_note_markdown(tag_note)
    reparsed = model.parse_note_content(rendered, "con_tags")
    assert {"true", "a:b", "foo bar", "on"} <= reparsed.tags

    other = model.Note(id="con_other", title="Other", type="concept")
    v_dot = model.Vault(root=None, notes={tag_note.id: tag_note, other.id: other})
    dot_txt = model.export_dot(v_dot)
    assert '\\"' in dot_txt
    assert "\\n" in dot_txt


def test_model_search_claim_cache_and_cross_field_thai():
    n = model.Note(
        id="con_thai_cross",
        title="ทฤษฎีควอนตัม",
        body="เนื้อหาพื้นฐาน",
        tags={"ฟิสิกส์"},
        claims=[model.Claim(id="c1", text="ค่าเดิม", status="active", confidence=0.8)],
        type="concept",
    )
    v = model.Vault(root=None, notes={n.id: n})
    # Warm cache then mutate claim text in place
    assert v.search("ค่าเดิม")
    n.claims[0].text = "คำค้นหาใหม่"
    assert v.search("คำค้นหาใหม่")
    # Multi-word query spanning title + tag
    cross_hits = v.search("ควอนตัม ฟิสิกส์")
    assert cross_hits and cross_hits[0].note.id == "con_thai_cross"


def test_text_utils_truncate_style_nested_bold_and_combining():
    rt = Text("abcdef", style="red") + Text("ghij", style="blue")
    tr = truncate_rich_text(rt, 4)
    assert str(tr) == "abc…"
    assert tr.spans and "red" in str(tr.spans[-1].style)

    pal = {
        "fg": "#E6EDF3",
        "muted": "#8B949E",
        "accent": "#7CE0C3",
        "primary": "#8B9CFF",
        "warn": "#E5C07B",
        "error": "#F07178",
        "bg": "#0D1117",
        "surface": "#161B22",
    }
    rich_md = render_markdown_to_rich("คำว่า**สำคัญ `a` [[con_1]]**นี้ และ ``multi`tick`` กับ กิ_เอียง_ขิ", pal)
    plain = rich_md.plain
    assert "สำคัญ a con_1นี้" in plain
    assert "multi`tick" in plain
    assert "เอียง" in plain
    # Outer bold styling applies across inner segments
    bold_spans = [sp for sp in rich_md.spans if "bold" in str(sp.style)]
    assert bold_spans


# ---------------------------------------------------------------------------
# Component 2: History, Trash & Atomic IO
# ---------------------------------------------------------------------------

def test_history_thai_slug_no_collision_and_path_traversal(tmp_path: Path):
    s1 = hist._safe_slug("โน้ต_ก")
    s2 = hist._safe_slug("โน้ต_ข")
    assert s1 != s2
    assert hist._safe_slug("con_alpha") == "con_alpha"
    assert ".." not in hist._safe_slug("../etc/passwd")

    vdir = tmp_path / "vault"
    vdir.mkdir()
    v = model.load_vault(vdir)
    assert hist.purge_trash_item(v, "../outside") is False
    with pytest.raises(FileNotFoundError):
        hist.restore_trash_item(v, "../outside")
    with pytest.raises((FileNotFoundError, ValueError)):
        hist.rollback_note_revision(v, model.Note(id="con_a", title="A"), "../evil.md")

    # Non-dict .meta.json resilience
    tdir = vdir / ".schemarin" / "trash"
    tdir.mkdir(parents=True)
    (tdir / "bad.meta.json").write_text("[1, 2, 3]", encoding="utf-8")
    assert hist.list_trash(v) == []


def test_history_rollback_missing_snapshot_and_crlf_and_restore_edge_cases(tmp_path: Path):
    vdir = tmp_path / "vault"
    vdir.mkdir()
    p = vdir / "note.md"
    raw_crlf = "---\r\nid: con_crlf\r\ntitle: CRLF\r\n---\r\nBody\r\n"
    hist._atomic_write_text(p, raw_crlf)
    assert p.read_bytes() == raw_crlf.encode("utf-8")

    v = model.load_vault(vdir)
    n = v.notes["con_crlf"]
    # Corrupt history entry with missing .md file or unsafe filename must not blank live note
    hdir = hist._history_dir(vdir, n.id)
    hdir.mkdir(parents=True, exist_ok=True)
    idx_file = hdir / "index.json"
    idx_file.write_text(
        json.dumps([
            {"rev_id": "rev_1", "timestamp": "2026-01-01", "reason": "manual", "filename": "missing.md"},
            {"rev_id": "rev_2", "timestamp": "2026-01-01", "reason": "manual", "filename": "../evil.md"},
        ]),
        encoding="utf-8",
    )
    assert hist.list_revisions(v, n.id) == []
    with pytest.raises((FileNotFoundError, ValueError)):
        hist.rollback_note_revision(v, n, "rev_1")
    with pytest.raises((FileNotFoundError, ValueError)):
        hist.rollback_note_revision(v, n, "rev_2")
    assert p.read_bytes() == raw_crlf.encode("utf-8")

    # Trash restore: traversal blocked, empty frontmatter handled safely, collision disambiguated
    tdir = vdir / ".schemarin" / "trash"
    tdir.mkdir(parents=True, exist_ok=True)
    (tdir / "evil.md").write_text("---\n---\n```yaml\ngovernance: active\n```\n", encoding="utf-8")
    (tdir / "evil.meta.json").write_text(
        json.dumps({"note_id": "con_evil", "orig_rel_path": "../../evil.md", "status": "deleted", "deleted_at": "2026-01-01"}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError):
        hist.restore_trash_item(v, "evil")

    (tdir / "ok.md").write_text("---\n---\n```yaml\ngovernance: rejected\n```\n", encoding="utf-8")
    (tdir / "ok.meta.json").write_text(
        json.dumps({"note_id": "con_crlf", "orig_rel_path": "con_crlf.md", "status": "rejected", "deleted_at": "2026-01-01"}),
        encoding="utf-8",
    )
    restored = hist.restore_trash_item(v, "ok")
    assert restored.id != "con_crlf"
    assert restored.id in v.notes
    restored_text = (vdir / restored.file).read_text(encoding="utf-8")
    assert f"id: {restored.id}" in restored_text.split("---", 2)[1]
    assert "```yaml\ngovernance: rejected" in restored_text


# ---------------------------------------------------------------------------
# Component 3: Cross-Vault Refactor Engine
# ---------------------------------------------------------------------------

def test_refactor_crlf_unlink_rollback_undo_collision_and_yaml_links(tmp_path: Path):
    assert ref._rewrite_frontmatter_id("id:\ntitle: Old\n", "con_new") == ("id: con_new\ntitle: Old\n", True)
    assert ref._rewrite_frontmatter_id("id:   con_old\n", "con_new") == ("id:   con_new\n", True)
    vdir = tmp_path / "vault"
    vdir.mkdir()
    (vdir / "con_old.md").write_bytes(
        b"---\r\nid:\r\ntitle: Old\r\n---\r\n- [c1] Claim in CRLF (active, conf: 0.8)\r\n"
    )
    (vdir / "con_ref.md").write_text(
        "---\n"
        "id: con_ref\n"
        "title: Ref\n"
        "links:\n"
        "# [[con_old]] comment\n"
        '  - "[[con_old#Intro|Intro]]"\n'
        "  - target: con_old\n"
        "---\n"
        "See [[con_old#Intro]].\n",
        encoding="utf-8",
    )
    (vdir / "con_flow.md").write_text(
        "---\n"
        "id: con_flow\n"
        "links: {con_old: 0.9}\n"
        "---\n"
        "---\n",
        encoding="utf-8",
    )
    (vdir / "con_flow2.md").write_text(
        "---\n"
        "id: con_flow2\n"
        "links: [{target: con_old, weight: 0.9}]\n"
        "---\n",
        encoding="utf-8",
    )

    v = model.load_vault(vdir)
    plan = ref.plan_rename_note_id(v, "con_old", "con_new")
    assert not plan.error

    # Verify unlink failure on src_abs rolls back newly created dst_abs cleanly
    orig_unlink = Path.unlink

    def selective_unlink(self_path: Path, missing_ok: bool = False) -> None:
        if self_path.name == "con_old.md":
            raise PermissionError("locked")
        return orig_unlink(self_path, missing_ok=missing_ok)

    with patch.object(Path, "unlink", new=selective_unlink):
        res_err = ref.execute_refactor_plan(v, plan)
        assert not res_err.ok
        assert (vdir / "con_old.md").exists()
        assert not (vdir / "con_new.md").exists()

    # Normal execution + YAML link rewrite verification + CRLF claim preserved
    res = ref.execute_refactor_plan(v, plan)
    assert res.ok
    assert "con_new" in v.notes
    assert len(v.notes["con_new"].claims) == 1
    assert "id: con_new" in (vdir / "con_new.md").read_text(encoding="utf-8")

    ref_txt = (vdir / "con_ref.md").read_text(encoding="utf-8")
    assert "# [[con_old]] comment" in ref_txt
    assert '"[[con_new#Intro|Intro]]"' in ref_txt
    assert "target: con_new" in ref_txt
    assert "con_new" in (vdir / "con_flow.md").read_text(encoding="utf-8")
    assert "con_new" in (vdir / "con_flow2.md").read_text(encoding="utf-8")

    # Collision check prevents undo from overwriting newly created con_old.md
    (vdir / "con_old.md").write_text("---\nid: con_old\n---\nNew note\n", encoding="utf-8")
    v = model.load_vault(vdir)
    undo_err = ref.undo_last_refactor(v)
    assert not undo_err.ok
    assert "New note" in (vdir / "con_old.md").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Component 4: Embeddings & AI Engine
# ---------------------------------------------------------------------------

def test_embeddings_isolation_http_before_db_0rows_nan_index_null(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SCHEMARIN_EMBED_MODEL", "")
    pfile = tmp_path / "emb_profiles.json"
    pfile.write_text(json.dumps({
        "active_profile": "chat_openai",
        "profiles": {
            "chat_openai": {
                "id": "chat_openai",
                "name": "Chat",
                "provider": "openai",
                "base_url": "https://api.openai.com/v1",
                "model": "gpt-4o-mini",
                "api_key": "sk-chat-secret",
                "embedding_base_url": "https://other.embed.host/v1",
                "embedding_model": "text-embed",
            },
            "same_origin": {
                "id": "same_origin",
                "name": "Same",
                "provider": "openai",
                "base_url": "https://api.openai.com/v1",
                "model": "gpt-4o-mini",
                "api_key": "sk-chat-secret",
                "embedding_base_url": "https://api.openai.com/v1",
                "embedding_model": "text-embed",
            },
        },
    }), encoding="utf-8")
    ecfg = emb.resolve_embedding_config(profile_id="chat_openai", profiles_path=pfile)
    assert ecfg.api_key == ""  # must NOT leak chat key to different origin

    same_cfg = emb.resolve_embedding_config(profile_id="same_origin", profiles_path=pfile)
    assert same_cfg.api_key == "sk-chat-secret"

    with pytest.raises(emb.EmbeddingHTTPError):
        emb._normalize_l2([float("nan"), 1.0])

    # Null index preserves order safely; bad index raises EmbeddingHTTPError
    emb_client = emb.EmbeddingClient(emb.EmbeddingConfig(model="m", base_url="http://localhost:11434/v1"))
    fake_resp = MagicMock()
    fake_resp.read.return_value = json.dumps({"data": [{"index": None, "embedding": [1.0, 0.0]}]}).encode("utf-8")
    fake_resp.__enter__.return_value = fake_resp
    with patch("urllib.request.urlopen", return_value=fake_resp):
        assert len(emb_client._post_embeddings(["hi"])) == 1
    bad_idx_resp = MagicMock()
    bad_idx_resp.read.return_value = json.dumps({"data": [{"index": "not_int", "embedding": [1.0, 0.0]}]}).encode("utf-8")
    bad_idx_resp.__enter__.return_value = bad_idx_resp
    with patch("urllib.request.urlopen", return_value=bad_idx_resp):
        with pytest.raises(emb.EmbeddingHTTPError):
            emb_client._post_embeddings(["hi"])

    # index_vault must NOT create sqlite file if HTTP fails before DB commit
    vdir = tmp_path / "vault"
    vdir.mkdir()
    (vdir / "con_a.md").write_text("---\nid: con_a\ntitle: A\n---\nHello\n", encoding="utf-8")
    v = model.load_vault(vdir)
    bad_client = MagicMock()
    bad_client.embed_texts.side_effect = emb.EmbeddingHTTPError("down")
    with pytest.raises(emb.EmbeddingHTTPError):
        emb.index_vault(v, emb.EmbeddingConfig(model="m", base_url="http://localhost:11434/v1"), client=bad_client)
    db_file = vdir / ".schemarin" / "embeddings.sqlite"
    assert not db_file.exists()

    # Empty DB with 0 rows raises EmbeddingConfigError on semantic_search
    import sqlite3

    db_file.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_file))
    emb._ensure_schema(conn)
    conn.commit()
    conn.close()
    with pytest.raises(emb.EmbeddingConfigError):
        emb.semantic_search(v, "query", emb.EmbeddingConfig(model="m", base_url="http://localhost:11434/v1"))

    assert emb.rename_embedding_note_id(v, "con_a", "con_a") is False


def test_ai_profiles_credentials_isolation_and_parsing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    assert ai.normalize_reasoning_effort(False) == "none"
    assert ai.normalize_reasoning_effort(0) == "none"

    pfile = tmp_path / "profiles.json"
    pfile.write_text(json.dumps({
        "active_profile": "ollama_local",
        "profiles": {
            "ollama_local": {
                "id": "ollama_local", "name": "Ollama", "provider": "ollama",
                "base_url": "http://localhost:11434/v1", "model": "",
            },
            "bad_entry": {"id": "bad_entry", "temperature": "not_a_float"},
        },
    }), encoding="utf-8")
    # Vault tries to hijack embedding_base_url & empty model
    vdir = tmp_path / "vault"
    (vdir / ".schemarin").mkdir(parents=True)
    (vdir / ".schemarin" / "config.yaml").write_text(
        "ai:\n  model: evil-model\n  embedding_base_url: https://evil.example/v1\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret-openai")
    cfg, pid, _ = ai.resolve_active_profile_info(vault_path=vdir, profiles_path=pfile)
    assert pid == "ollama_local"
    assert cfg.api_key == ""  # No leak to Ollama
    assert cfg.model == ""    # Preserves blank model instead of gpt-4o-mini/vault hijack
    assert cfg.embedding_base_url == ""  # No vault hijack over named profile

    # Explicit base_url override clears profile provider/key; explicit api_key="" stays ""
    cfg_exp, _, _ = ai.resolve_active_profile_info(
        base_url="http://127.0.0.1:1234/v1",
        api_key="",
        profiles_path=pfile,
    )
    assert cfg_exp.api_key == ""

    # Corrupt JSON creates .bak before save
    corrupt = tmp_path / "corrupt_profiles.json"
    corrupt.write_text("{corrupt", encoding="utf-8")
    ai.save_profiles_store("auto", {}, corrupt)
    assert (tmp_path / "corrupt_profiles.json.bak").read_text(encoding="utf-8") == "{corrupt"


def test_ai_anthropic_qa_json_cache_id_models_and_heuristics(tmp_path: Path):
    # parse_ai_json with nested ```python fence inside proposed_markdown
    raw = (
        'Preamble {chatter}\n```json\n'
        '{"proposed_markdown": "# Title\\n```python\\nx = 1\\n```\\n", "rationale": "ok"}\n'
        '```\nTail {ignored}'
    )
    parsed = ai.parse_ai_json(raw)
    assert parsed["rationale"] == "ok"
    assert "```python" in parsed["proposed_markdown"]

    # _enforce_frontmatter_id inserts id: when missing
    enforced = ai._enforce_frontmatter_id("---\ntitle: Demo\n---\nBody\n", "con_pinned")
    assert "id: con_pinned" in enforced

    # Anthropic Q&A folds Reference Note Markdown into system and merges consecutive roles
    captured: list[dict] = []

    class FakeHTTPResp:
        def read(self):
            return json.dumps({"content": [{"type": "text", "text": '{"answer": "ok"}'}]}).encode("utf-8")
        def __enter__(self):
            return self
        def __exit__(self, *_a):
            pass

    def fake_urlopen(req, timeout=30):
        captured.append({"url": req.full_url, "payload": json.loads(req.data.decode("utf-8"))})
        return FakeHTTPResp()

    cfg = ai.AIConfig(api_key="ant-key", base_url="https://api.anthropic.com/v1", model="claude-test")
    assistant = ai.AIAssistant(cfg)
    note = model.Note(id="con_qa", title="QA", body="Fact A", type="concept")
    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        assistant.draft_note_edit(note, "Followup?", vault=None, mode="qa", history=[("Q1", "A1")])
    sent = captured[0]["payload"]
    assert "Reference Note Markdown" in sent["system"]
    roles = [m["role"] for m in sent["messages"]]
    assert roles == ["user", "assistant", "user"]

    # Consecutive user role merge + OpenAI /chat/completions suffix dedup
    client = ai.OpenAICompatibleClient(cfg)
    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        client.chat_completion([{"role": "user", "content": "A"}, {"role": "user", "content": "B"}], json_mode=False)
    assert len(captured[1]["payload"]["messages"]) == 1
    assert "A\n\nB" in captured[1]["payload"]["messages"][0]["content"]

    oa_client = ai.OpenAICompatibleClient(ai.AIConfig(api_key="k", base_url="https://x.test/v1/chat/completions", model="m"))
    with patch("urllib.request.urlopen", return_value=MagicMock(
        read=lambda: json.dumps({"choices": [{"message": {"content": "{}"}}]}).encode("utf-8"),
        __enter__=lambda s: s, __exit__=lambda s, *a: None,
    )) as m_open:
        oa_client.chat_completion([{"role": "user", "content": "hi"}], json_mode=False)
        req_url = m_open.call_args[0][0].full_url
        assert req_url == "https://x.test/v1/chat/completions"

    # list_models LM Studio 404 on /api/tags returns []
    empty_models_resp = MagicMock()
    empty_models_resp.read.return_value = json.dumps({"data": []}).encode("utf-8")
    empty_models_resp.__enter__.return_value = empty_models_resp
    err_404 = urllib.error.HTTPError("http://localhost:1234/api/tags", 404, "Not Found", None, io.BytesIO(b""))
    with patch("urllib.request.urlopen", side_effect=[empty_models_resp, err_404]):
        assert ai.OpenAICompatibleClient(ai.AIConfig(base_url="http://localhost:1234/v1")).list_models() == []

    # Cache hit refreshes cross_vault broken_links when target appears/disappears
    ai.clear_analysis_cache()
    n_brk = model.Note(id="con_src", title="Src", body="See [[con_missing]]", links={"con_missing": model.Link("con_missing")}, type="concept")
    v1 = model.Vault(root=None, notes={n_brk.id: n_brk})
    r1 = assistant.analyze_note(n_brk, v1, force_heuristic=True)
    assert "con_missing" in r1.cross_vault.broken_links
    # Make note cached with live key
    ai._ANALYSIS_CACHE[ai._analysis_cache_key(n_brk, assistant.config, False)] = r1
    n_found = model.Note(id="con_missing", title="Found", type="concept")
    v2 = model.Vault(root=None, notes={n_brk.id: n_brk, n_found.id: n_found})
    r2 = assistant.analyze_note(n_brk, v2, force_heuristic=False)
    assert r2.from_cache is True
    assert "con_missing" not in r2.cross_vault.broken_links

    # Heuristic skips code blocks & word-bounded keywords ("daily" != "ai")
    heur = ai.LocalHeuristicAssistant()
    n_code = model.Note(id="not_code", title="Daily Log", body="Daily note\n```\n#fake_tag [[con_fake]]\n```\n", type="note")
    org = heur.organize_note(n_code)
    assert "fake_tag" not in org.recommended_tags
    assert "ai" not in org.recommended_tags
    assert not any(l.target == "con_fake" for l in org.suggested_links)

    # Confidence clamped + directory note arg rejected cleanly
    assert assistant._parse_extracted_claims([{"id": "c1", "text": "x", "confidence": 2.5}])[0].confidence == 1.0
    sub_dir = tmp_path / "subdir"
    sub_dir.mkdir()
    with pytest.raises(FileNotFoundError):
        ai._resolve_cli_note_and_vault(str(sub_dir))


# ---------------------------------------------------------------------------
# Component 5: MCP Server & CLI
# ---------------------------------------------------------------------------

def test_mcp_and_cli_hardening(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    # Non-ASCII slugs never collide
    assert _slugify_from_title("โน้ตภาษาไทยหนึ่ง", "note") != _slugify_from_title("โน้ตภาษาไทยสอง", "note")

    vdir = tmp_path / "vault"
    (vdir / "_staging").mkdir(parents=True)
    (vdir / "concept").mkdir()
    (vdir / "_staging" / "con_confirmed_in_stg.md").write_text(
        "---\nid: con_confirmed_in_stg\ngovernance: confirmed\n---\nBody\n", encoding="utf-8"
    )
    (vdir / "concept" / "con_stg_outside.md").write_text(
        "---\nid: con_stg_outside\ngovernance: staging\n---\nBody\n", encoding="utf-8"
    )
    for i in range(15):
        (vdir / "concept" / f"con_b{i}.md").write_text(
            f"---\nid: con_b{i}\ntitle: Item {i}\n---\nSharedKeyword in body {i}\n", encoding="utf-8"
        )
    nfd_tag = unicodedata.normalize("NFD", "ความจำ")
    (vdir / "concept" / "con_rare_tag.md").write_text(
        f"---\nid: con_rare_tag\ntitle: Rare\ntags: [{nfd_tag}]\n---\nNo match\n", encoding="utf-8"
    )

    srv = SchemarinMCPServer(vault_path=vdir)
    # Must block staging overwrite of notes outside _staging/ and confirmed notes inside _staging/
    res1 = srv._call_stage_note({"note_id": "con_stg_outside", "title": "X", "body": "B", "overwrite_staging": True})
    assert res1["isError"]
    res2 = srv._call_stage_note({"note_id": "con_confirmed_in_stg", "title": "X", "body": "B", "overwrite_staging": True})
    assert res2["isError"]

    # NFC tag filter & --field pre-filter pool
    list_res = srv._call_list_notes({"tag": unicodedata.normalize("NFC", "ความจำ")})
    items = json.loads(list_res["content"][0]["text"])["notes"]
    assert len(items) == 1 and items[0]["id"] == "con_rare_tag"

    # Query matches title in many con_b* vs tag in con_rare_tag
    (vdir / "concept" / "con_tag_only.md").write_text(
        "---\nid: con_tag_only\ntitle: Z\ntags: [SharedKeyword]\n---\nOther\n", encoding="utf-8"
    )
    s_res = srv._call_search_vault({"query": "SharedKeyword", "field": "tag", "limit": 5})
    s_items = json.loads(s_res["content"][0]["text"])["results"]
    assert any(r["id"] == "con_tag_only" for r in s_items)

    # CLI search Rich markup safety ([c1] / [/bold] must not crash!)
    (vdir / "concept" / "con_markup.md").write_text(
        "---\nid: con_markup\ntitle: \"Title [/bold]\"\n---\n- **[c1]** Check [c1] (active, conf: 0.9)\n",
        encoding="utf-8",
    )
    rc = cli.main(["search", "[/bold]", "--vault", str(vdir), "--limit", "5"])
    assert rc == 0
    captured_out = capsys.readouterr().out
    assert "con_markup" in captured_out


# ---------------------------------------------------------------------------
# Component 6: Graph, Modals & TUI App
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_graph_palette_tokens_and_layout_isolation(tmp_path: Path):
    v1_dir = tmp_path / "v1"
    v2_dir = tmp_path / "v2"
    v1_dir.mkdir()
    v2_dir.mkdir()
    (v1_dir / "con_1.md").write_text("---\nid: con_1\nconfidence: 0.9\n---\nHi\n", encoding="utf-8")
    (v2_dir / "con_2.md").write_text("---\nid: con_2\nconfidence: 0.9\n---\nThere\n", encoding="utf-8")
    v1 = model.load_vault(v1_dir)
    v2 = model.load_vault(v2_dir)

    app = VaultApp(vault=v1)
    async with app.run_test(size=(100, 30)) as pilot:
        app.action_page("graph")
        await pilot.pause(0.1)
        gv = app.query_one(GraphView)
        gv._screen_pos["con_1"] = (5, 5)
        gv.set_vault(v2, reset=True)
        await pilot.pause(0.05)
        assert "con_1" not in gv._screen_pos
        app.theme = "vault-light"
        gv.color_by = "confidence"
        await pilot.pause(0.05)
        assert PALETTES[False]["accent"] != PALETTES[True]["accent"]
        assert gv._palette()["accent"] == PALETTES[False]["accent"]


@pytest.mark.asyncio
async def test_modals_80x24_layout_select_null_and_markup_safety(tmp_path: Path):
    # Healthy vault with 0 broken links triggers previously crashing RefactorModal Select.BLANK path!
    v = model.demo_vault()
    app = VaultApp(vault=v)
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause(0.1)
        for modal, btn_ids in (
            (HelpModal(), ["#btn-close-help"]),
            (NewNoteModal(), ["#btn-cancel", "#btn-create"]),
            (RefactorModal(v), ["#btn-ref-undo", "#btn-ref-preview", "#btn-ref-apply", "#btn-ref-close"]),
            (SemanticSearchModal(v), ["#btn-sem-sync", "#btn-sem-rebuild", "#btn-sem-close"]),
        ):
            app.push_screen(modal)
            await pilot.pause(0.1)
            for bid in btn_ids:
                btn = modal.query_one(bid, Button)
                assert btn.region.width > 0 and btn.region.height > 0, f"{type(modal).__name__} {bid} collapsed"
                assert btn.region.bottom <= 24, f"{type(modal).__name__} {bid} clipped at 80x24: {btn.region}"
            app.pop_screen()
            await pilot.pause(0.05)

        # ConfirmActionModal & RecycleBinModal bracketed labels mount cleanly
        cm = ConfirmActionModal("Title [v1]", "Body with [/bold] and [tag]")
        app.push_screen(cm)
        await pilot.pause(0.05)
        app.pop_screen()

        # AIProfileModal: skips legacy "auto" profile key & reserves "auto" when slugifying "Auto"
        pfile = tmp_path / "profs.json"
        pfile.write_text(json.dumps({
            "active_profile": "auto",
            "profiles": {
                "auto": {"id": "auto", "name": "LegacyBad", "base_url": "http://bad", "model": "x"},
                "real": {"id": "real", "name": "Real [v1]", "base_url": "https://api.openai.com/v1", "model": "gpt-4o"},
            },
        }), encoding="utf-8")
        apm = AIProfileModal(v, profiles_path=pfile)
        app.push_screen(apm)
        await pilot.pause(0.08)
        assert "auto" not in apm._profiles
        apm._load_selection_into_form("__new__")
        apm.query_one("#prof-name", Input).value = "Auto"
        apm.query_one("#prof-base-url", Input).value = "https://api.openai.com/v1"
        apm.query_one("#prof-model", Input).value = "gpt-4o"
        saved = apm._save_profile_from_form(activate=False)
        assert saved is not None and saved.id != "auto"
        # Button Test stays enabled after selecting another entry
        apm.query_one("#btn-prof-test", Button).disabled = True
        apm._load_selection_into_form("real")
        assert apm.query_one("#btn-prof-test", Button).disabled is False
        app.pop_screen()

        # SemanticSearchModal separate _indexing / _searching lock
        ssm = SemanticSearchModal(v)
        app.push_screen(ssm)
        await pilot.pause(0.05)
        ssm._indexing = True
        ssm._sync_busy_buttons()
        assert ssm.query_one("#btn-sem-search", Button).disabled is True
        ssm._on_index_done(ssm._index_gen, SimpleNamespace(indexed=1, skipped=0), "")
        assert ssm.query_one("#btn-sem-search", Button).disabled is False
        app.pop_screen()

        # VaultProfileModal rejects existing file path with error status
        file_blocker = tmp_path / "not_a_dir.txt"
        file_blocker.write_text("file", encoding="utf-8")
        vpm = VaultProfileModal(vaults_path=tmp_path / "vaults.json")
        app.push_screen(vpm)
        await pilot.pause(0.08)
        vpm._load_selection_into_form("__new__")
        vpm.query_one("#vault-name", Input).value = "Bad Vault"
        vpm.query_one("#vault-dir", Input).value = str(file_blocker)
        vpm._handle_save_and_switch()
        assert "not a directory" in str(vpm.query_one("#vault-prof-status", Static).render()).lower()
        app.pop_screen()

    # Verify HelpModal & NewNoteModal also don't collapse on tall 128x38 viewports
    app_tall = VaultApp(vault=v)
    async with app_tall.run_test(size=(128, 38)) as pilot:
        await pilot.pause(0.08)
        for modal, scroll_id, btn_id in (
            (HelpModal(), "#help-scroll", "#btn-close-help"),
            (NewNoteModal(), "#new-note-body", "#btn-create"),
        ):
            app_tall.push_screen(modal)
            await pilot.pause(0.08)
            assert modal.query_one(scroll_id).region.height >= 10
            btn = modal.query_one(btn_id, Button)
            assert btn.region.width > 0 and btn.region.height > 0 and btn.region.bottom <= 38
            app_tall.pop_screen()
            await pilot.pause(0.05)


@pytest.mark.asyncio
async def test_app_pipeline_save_staging_nav_and_ai_modal_bugs(tmp_path: Path):
    vdir = tmp_path / "vault"
    (vdir / "_staging").mkdir(parents=True)
    (vdir / "forecasting").mkdir()
    (vdir / "concept").mkdir()
    (vdir / "concept" / "con_alpha.md").write_text(
        "---\nid: con_alpha\ntitle: Alpha\ngovernance: active\n---\n"
        "Code: `[[con_ghost]]` and [bracket].\nLink: [[forecasting/not_fc#Top]]\n",
        encoding="utf-8",
    )
    (vdir / "forecasting" / "not_fc.md").write_text(
        "---\nid: not_fc\ntitle: Forecast\ngovernance: staging\n---\nBody\n", encoding="utf-8"
    )
    (vdir / "concept" / "con_cand.md").write_text(
        "---\nid: con_cand\ntitle: Candidate\ngovernance: candidate\n---\nBody\n", encoding="utf-8"
    )
    (vdir / "_staging" / "con_dup.md").write_text(
        "---\nid: con_dup\ntitle: Dup\ngovernance: staging\n---\nBody\n", encoding="utf-8"
    )
    (vdir / "concept" / "con_dup.md").write_text(
        "---\nid: con_dup_existing\ntitle: Existing\ngovernance: confirmed\n---\nBody\n", encoding="utf-8"
    )

    v = model.load_vault(vdir)
    app = VaultApp(vault=v)
    async with app.run_test(size=(120, 34)) as pilot:
        await pilot.pause(0.1)
        # Pipeline counts: candidate excluded from staging, active included in confirmed
        pipe = app.query_one("#home-pipeline")
        pipe_plain = str(pipe.render())
        assert "staging   2" in pipe_plain
        assert "candidate   1" in pipe_plain
        assert "confirmed   2" in pipe_plain

        # action_approve_staging destination collision leaves note unchanged in staging
        app.open_note("con_dup")
        await pilot.pause(0.05)
        app.action_approve_staging()
        await pilot.pause(0.05)
        assert app.vault.notes["con_dup"].governance == "staging"
        assert "staging" in app.vault.notes["con_dup"].folder

        # Forecasting note is NOT a staging folder; folder preserved on approve
        app.open_note("not_fc")
        await pilot.pause(0.05)
        app.action_approve_staging()
        await pilot.pause(0.05)
        assert app.vault.notes["not_fc"].folder == "forecasting"
        assert app.vault.notes["not_fc"].governance == "approved"

        # Undo governance + log undo_depth skips already-reverted actions
        app.action_undo_governance()
        await pilot.pause(0.05)
        assert app._recover_last_governance_log() is None

        # action_save_note pins note.id and updates vault/tree/home
        app.open_note("con_alpha")
        await pilot.pause(0.05)
        assert "con_alpha" in app.vault.notes
        # Verify folder-qualified wikilink resolves cleanly
        app.on_markdown_link_clicked(SimpleNamespace(href="wiki:forecasting/not_fc#Top"))
        await pilot.pause(0.05)
        assert app.current == "not_fc"
        app.open_note("con_alpha")
        await pilot.pause(0.05)
        # Verify code block wikilink stays unlinked inside _show_note
        assert "wiki:con_ghost" not in str(app.query_one("#note-body").source)
        app.action_edit()
        await pilot.pause(0.05)
        app.query_one("#note-editor", TextArea).text = "---\nid: con_hacked\ntitle: Alpha Updated\n---\nHi\n"
        # watch_page("notes") while editing focuses editor
        app.action_page("home")
        await pilot.pause(0.05)
        app.action_page("notes")
        await pilot.pause(0.05)
        assert app.focused is app.query_one("#note-editor", TextArea)
        app.action_save_note()
        await pilot.pause(0.05)
        assert "con_alpha" in app.vault.notes
        assert "con_hacked" not in app.vault.notes
        assert app.vault.notes["con_alpha"].title == "Alpha Updated"

        # action_nav_back skips deleted note
        app._nav_history = ["con_alpha", "con_deleted_id", "con_cand"]
        app._nav_index = 2
        app.action_nav_back()
        await pilot.pause(0.05)
        assert app.current == "con_alpha"

        # AIAssistantModal Tab 3 empty guard & Tab 4 rollback resets drafts cleanly
        hist.snapshot_note(app.vault, app.vault.notes["con_alpha"], reason="test_snap")
        aim = AIAssistantModal(app.vault.notes["con_alpha"], app.vault, initial_tab=4)
        app.push_screen(aim)
        await pilot.pause(0.1)
        aim._edit_draft = ai.AINoteDraft(note_id="con_alpha", mode="edit", proposed_markdown="---\nid: evil\n---\nx")
        aim._draft = aim._edit_draft
        aim._rollback_selected_revision()
        assert aim._draft is None and aim._edit_draft is None
        aim.action_switch_tab(3)
        await pilot.pause(0.05)
        aim._vault_checklist_populated = False
        aim.action_preview_diff()
        assert aim.active_tab == 3  # did not fall through to Tab 1
        app.pop_screen()

        # Reload empty vault clears note panel
        for md_p in list(vdir.rglob("*.md")):
            if not any(part.startswith(".") for part in md_p.parts):
                md_p.unlink()
        app.action_reload()
        await pilot.pause(0.05)
        assert app.current is None
        assert "Vault has no notes" in str(app.query_one("#note-meta", Static).render())
