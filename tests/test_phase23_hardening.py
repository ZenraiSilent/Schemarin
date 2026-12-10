"""Phase 23 Hardening Regression Suite — covers all 18 audited bugs & modals.py modularization."""
from __future__ import annotations

import io
import json
from pathlib import Path
import re
import sys
import urllib.error
import unittest.mock

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import app as root_app_mod
import schemarin
import schemarin.ai as ai
import schemarin.app as app_mod
import schemarin.embeddings as emb
import schemarin.history as hist
import schemarin.modals as modals_mod
import schemarin.model as model
import schemarin.refactor as ref
from schemarin.mcp_server import SchemarinMCPServer


# ── Bugs #1, #15, #16: Model Parser, YAML Rendering & Refactor ────────────────


def test_bug01_render_note_markdown_unindented_yaml_list_and_title_escaping():
    raw = (
        '---\n'
        'id: con_unindented\n'
        'title: "Original"\n'
        'type: concept\n'
        'tags:\n'
        '- alpha\n'
        '- beta\n'
        'author: Alice\n'
        '---\n\n'
        'Body text.\n'
    )
    note = model.parse_note_content(raw, "con_unindented")
    note.title = 'Quote "A" \\ Path\nLine2'
    note.tags.add("gamma")

    rendered = model.render_note_markdown(note, base_text=raw)
    fm_match = model.FRONTMATTER.match(rendered)
    assert fm_match is not None
    parsed_yaml = yaml.safe_load(fm_match.group(1))
    assert parsed_yaml["id"] == "con_unindented"
    assert parsed_yaml["author"] == "Alice"
    assert sorted(parsed_yaml["tags"]) == ["alpha", "beta", "gamma"]
    assert parsed_yaml["title"] == 'Quote "A" \\ Path Line2'
    assert "\n- alpha" not in rendered


def test_bug15_model_code_block_immunity_and_folder_link_weight_preservation():
    md = (
        "---\n"
        "id: con_code_test\n"
        "type: concept\n"
        "---\n\n"
        "```python\n"
        "# Not a heading\n"
        "#fake_tag\n"
        "x = '[[phantom_link]]'\n"
        "- [c9] fake claim inside code (active, conf: 0.99)\n"
        "```\n\n"
        "Inline code `[[inline_phantom]] #inline_tag` should also be ignored.\n\n"
        "# Real Heading\n\n"
        "Real link: [[con_target]] (supports, 0.90) and [[concepts/con_target]] and #real_tag.\n"
        "- [c1] Real claim (active, conf: 0.85)\n"
    )
    note = model.parse_note_content(md, "con_code_test")
    assert note.title == "Real Heading"
    assert note.tags == {"real_tag"}
    assert [c.id for c in note.claims] == ["c1"]
    assert "phantom_link" not in note.links
    assert "inline_phantom" not in note.links

    target_note = model.Note(id="con_target", title="Target", file="concepts/con_target.md")
    vault = model.Vault(None, {"con_code_test": note, "con_target": target_note})
    assert vault.broken_links("con_code_test") == []
    lk = vault.notes["con_code_test"].links["con_target"]
    assert lk.relation == "supports"
    assert lk.weight == pytest.approx(0.90)


def test_bug16_refactor_inline_yaml_wikilinks_and_dict_key_safety():
    fm_inline = 'id: con_a\nlinks: ["[[con_old]]", "[[folder/con_old|Alias]]", con_other]\n'
    out_inline, cnt_inline = ref._rewrite_frontmatter_links(
        fm_inline, "con_old", "con_new", preserve_folder_prefix=True
    )
    assert cnt_inline == 2
    assert '"[[con_new]]"' in out_inline
    assert '"[[folder/con_new|Alias]]"' in out_inline

    fm_dict = (
        "id: con_a\n"
        "links:\n"
        "  - target: con_other\n"
        "    relation: supports\n"
        "    weight: 0.9\n"
    )
    out_dict, cnt_dict = ref._rewrite_frontmatter_links(
        fm_dict, "weight", "con_weight", preserve_folder_prefix=True
    )
    assert cnt_dict == 0
    assert "weight: 0.9" in out_dict
    assert "con_weight:" not in out_dict


# ── Bug #2: Embeddings Transactional Rebuild ──────────────────────────────────


def test_bug02_embeddings_rebuild_rollback_preserves_existing_index(tmp_path: Path):
    vdir = tmp_path / "emb_vault"
    vdir.mkdir()
    (vdir / "con_a.md").write_text("---\nid: con_a\ntitle: Alpha\ntype: concept\n---\nAlpha note.\n", encoding="utf-8")
    (vdir / "con_b.md").write_text("---\nid: con_b\ntitle: Beta\ntype: concept\n---\nBeta note.\n", encoding="utf-8")
    vault = model.load_vault(vdir)

    class _OkClient:
        def embed_texts(self, texts: list[str]) -> list[list[float]]:
            return [[1.0, 0.0] if i % 2 == 0 else [0.0, 1.0] for i, _ in enumerate(texts)]

    class _FailClient:
        def embed_texts(self, texts: list[str]) -> list[list[float]]:
            raise emb.EmbeddingHTTPError("HTTP 503: Service Unavailable")

    cfg1 = emb.EmbeddingConfig(model="model-v1", base_url="http://localhost:1234/v1")
    stats = emb.index_vault(vault, cfg1, client=_OkClient())
    assert stats.indexed == 2
    assert emb.embedding_index_status(vault)["indexed_count"] == 2

    cfg2 = emb.EmbeddingConfig(model="model-v2", base_url="http://localhost:1234/v1")
    with pytest.raises(emb.EmbeddingHTTPError):
        emb.index_vault(vault, cfg2, rebuild=True, client=_FailClient())

    # Existing working index must survive failed rebuild untouched
    st_after = emb.embedding_index_status(vault)
    assert st_after["exists"] is True
    assert st_after["indexed_count"] == 2
    assert st_after["model"] == "model-v1"


# ── Bugs #3, #8, #9: AI Draft Scoping, Cache Key, Anthropic Thinking & CLI ───


def test_bug03_draft_edit_and_trash_restore_scope_id_to_frontmatter(tmp_path: Path):
    vdir = tmp_path / "id_scope_vault"
    vdir.mkdir()
    orig_md = (
        "---\n"
        "id: con_alpha\n"
        'title: "Alpha"\n'
        "type: concept\n"
        "author: Dr. Custom\n"
        "---\n\n"
        "Example YAML config:\n"
        "```yaml\n"
        "id: user_12345\n"
        "```\n"
    )
    (vdir / "con_alpha.md").write_text(orig_md, encoding="utf-8")
    vault = model.load_vault(vdir)
    note = vault.notes["con_alpha"]

    # 1. Live draft_note_edit enforces frontmatter id without corrupting body `id: user_12345`
    mock_proposed = orig_md.replace("id: con_alpha", "id: con_renamed_by_llm")
    mock_resp = unittest.mock.MagicMock()
    mock_resp.read.return_value = json.dumps(
        {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {"rationale": "Updated", "proposed_markdown": mock_proposed}
                        )
                    }
                }
            ]
        }
    ).encode("utf-8")
    mock_resp.__enter__.return_value = mock_resp

    cfg = ai.AIConfig(api_key="sk-test", base_url="https://api.openai.com/v1", model="gpt-4o", fallback_to_heuristic=False)
    seen_prompt: list[str] = []

    def _fake_urlopen(req, timeout=None):
        seen_prompt.append(req.data.decode("utf-8"))
        return mock_resp

    with unittest.mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen):
        draft = ai.AIAssistant(cfg).draft_note_edit(note, "Refine", vault=vault, mode="edit")

    assert "author: Dr. Custom" in seen_prompt[0]
    assert "id: con_alpha\n" in draft.proposed_markdown
    assert "id: user_12345\n" in draft.proposed_markdown
    assert "author: Dr. Custom" in draft.proposed_markdown

    # 2. Trash restore collision rewrites only frontmatter id, keeping body `id: user_12345`
    item = hist.move_note_to_trash(vault, note, reason="test")
    (vdir / "con_alpha.md").write_text("---\nid: con_alpha\ntitle: New\n---\nFresh.\n", encoding="utf-8")
    restored = hist.restore_trash_item(vault, item.trash_id)
    restored_disk = (vdir / restored.file).read_text(encoding="utf-8")
    assert f"id: {restored.id}\n" in restored_disk
    assert "id: user_12345\n" in restored_disk


def test_bug08_analysis_cache_key_and_anthropic_thinking_block():
    note = model.Note(id="con_cache", title="Cache Test", body="Hello")
    c1 = ai.AIConfig(api_key="sk-1", base_url="https://api.openai.com/v1", model="m1", reasoning_effort="none", temperature=0.2, max_tokens=2048)
    c2 = ai.AIConfig(api_key="sk-1", base_url="https://api.openai.com/v1", model="m1", reasoning_effort="high", temperature=0.2, max_tokens=2048)
    c3 = ai.AIConfig(api_key="sk-1", base_url="https://api.openai.com/v1", model="m1", reasoning_effort="none", temperature=0.8, max_tokens=2048)
    c4 = ai.AIConfig(api_key="sk-1", base_url="https://api.openai.com/v1", model="m1", reasoning_effort="none", temperature=0.2, max_tokens=8192)
    keys = {ai._analysis_cache_key(note, c, False) for c in (c1, c2, c3, c4)}
    assert len(keys) == 4

    # Anthropic thinking block populates reasoning_content when text is empty
    anth_payload = {
        "id": "msg_1",
        "model": "claude-3-7-sonnet",
        "stop_reason": "max_tokens",
        "content": [
            {"type": "thinking", "thinking": '{"answer": "Recovered from thinking"}'},
        ],
    }
    mock_resp = unittest.mock.MagicMock()
    mock_resp.read.return_value = json.dumps(anth_payload).encode("utf-8")
    mock_resp.__enter__.return_value = mock_resp
    anth_cfg = ai.AIConfig(api_key="sk-ant-test", base_url="https://api.anthropic.com/v1", model="claude-3-7-sonnet", reasoning_effort="low")
    with unittest.mock.patch("urllib.request.urlopen", return_value=mock_resp):
        raw = ai.OpenAICompatibleClient(anth_cfg).chat_completion([{"role": "user", "content": "hi"}])
    assert raw["choices"][0]["message"]["reasoning_content"] == '{"answer": "Recovered from thinking"}'
    assert ai._extract_choice_content(raw) == '{"answer": "Recovered from thinking"}'


def test_bug09_cli_ai_fail_loud_and_organize_apply_preserves_custom_yaml(tmp_path: Path, monkeypatch):
    from tests.test_packaging_and_cli import run_cli_in_process

    vdir = tmp_path / "cli_ai_vault"
    vdir.mkdir()
    npath = vdir / "con_item.md"
    npath.write_text(
        "---\n"
        "id: con_item\n"
        'title: "Item"\n'
        "type: concept\n"
        "author: Dr. Preserve\n"
        "---\n\n"
        "Quantum optimization hypothesis.\n",
        encoding="utf-8",
    )
    prof_path = tmp_path / "profiles.json"
    monkeypatch.setenv("SCHEMARIN_PROFILES_PATH", str(prof_path))
    ai.upsert_profile(
        ai.AIProfile(
            id="strict-live",
            name="Strict Live",
            provider="openai",
            base_url="https://api.openai.com/v1",
            model="gpt-4o-mini",
            api_key="sk-live",
            max_retries=0,
            fallback_to_heuristic=False,
        ),
        activate=True,
        profiles_path=prof_path,
    )

    err_503 = urllib.error.HTTPError(
        "https://api.openai.com/v1/chat/completions",
        503,
        "Service Unavailable",
        {},
        io.BytesIO(b'{"error":{"message":"Model overloaded"}}'),
    )
    with unittest.mock.patch("urllib.request.urlopen", side_effect=err_503):
        code, _out, err = run_cli_in_process(["ai", "summarize", str(npath), "--vault", str(vdir)])
    assert code == 1
    assert "503" in err or "overloaded" in err.lower()

    # --fallback still works offline and --apply preserves custom YAML + records snapshot
    code2, _out2, _err2 = run_cli_in_process(
        ["ai", "organize", str(npath), "--vault", str(vdir), "--fallback", "--apply"]
    )
    assert code2 == 0
    saved = npath.read_text(encoding="utf-8")
    assert "author: Dr. Preserve" in saved
    v_loaded = model.load_vault(vdir)
    assert len(hist.list_revisions(v_loaded, "con_item")) >= 1


# ── Bug #17: MCP Server Edge Cases ────────────────────────────────────────────


def test_bug17_mcp_min_weight_mermaid_zero_threshold_and_string_coercion(tmp_path: Path):
    vdir = tmp_path / "mcp_v"
    vdir.mkdir()
    (vdir / "con_a.md").write_text(
        "---\nid: con_a\ntitle: Center\ntype: concept\nconfidence: 0.90\nhalf_life: 365\n---\n"
        "[[con_strong]] (supports, 0.95)\n[[con_weak]] (related, 0.20)\n",
        encoding="utf-8",
    )
    (vdir / "con_strong.md").write_text("---\nid: con_strong\ntitle: Strong\ntype: concept\n---\nStrong.\n", encoding="utf-8")
    (vdir / "con_weak.md").write_text("---\nid: con_weak\ntitle: Weak\ntype: concept\n---\nWeak.\n", encoding="utf-8")

    srv = SchemarinMCPServer(vault_path=vdir)
    # 1. get_neighborhood filters Mermaid by min_weight
    nb_resp = srv.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "get_neighborhood", "arguments": {"note_id": "con_a", "depth": 2, "min_weight": 0.8}},
        }
    )
    nb_data = json.loads(nb_resp["result"]["content"][0]["text"])
    assert "con_strong" in nb_data["mermaid"]
    assert "con_weak" not in nb_data["mermaid"]

    # 2. vault_health respects decay_threshold=0.0
    demo_srv = SchemarinMCPServer(vault_loader=model.demo_vault)
    h_resp = demo_srv.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "vault_health", "arguments": {"decay_threshold": 0.0}},
        }
    )
    h_data = json.loads(h_resp["result"]["content"][0]["text"])
    assert h_data["decaying_notes"] == []

    # 3. stage_note handles string tags/links/claims without splitting into single chars
    st_resp = srv.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "stage_note",
                "arguments": {
                    "title": "String Coercion",
                    "body": "Testing scalar args.",
                    "tags": "ai, graph",
                    "links": "con_a",
                    "claims": "Full claim sentence",
                },
            },
        }
    )
    assert st_resp["result"]["isError"] is False
    st_data = json.loads(st_resp["result"]["content"][0]["text"])
    staged_note = model.load_vault(vdir).notes[st_data["note_id"]]
    assert staged_note.tags == {"ai", "graph"}
    assert "con_a" in staged_note.links
    assert [c.text for c in staged_note.claims] == ["Full claim sentence"]


# ── Bug #18 & Modularization: CLI ASCII, Version & Re-Exports ─────────────────


def test_bug18_cli_ascii_version_and_modals_reexports():
    from tests.test_packaging_and_cli import run_cli_in_process

    cli_src = (Path(__file__).resolve().parent.parent / "schemarin" / "cli.py").read_text(encoding="utf-8")
    assert "✔" not in cli_src and "✘" not in cli_src

    pyproject_text = (Path(__file__).resolve().parent.parent / "pyproject.toml").read_text(encoding="utf-8")
    ver_match = re.search(r'(?m)^version\s*=\s*"([^"]+)"', pyproject_text)
    assert ver_match is not None
    expected_version = ver_match.group(1)

    assert schemarin.__version__ == expected_version
    code, out, _err = run_cli_in_process(["--version"])
    assert code == 0 and expected_version in out

    for cls_name in (
        "NewNoteModal",
        "HelpModal",
        "AIProfileModal",
        "VaultProfileModal",
        "SettingsModal",
        "ConfirmActionModal",
        "RecycleBinModal",
        "RefactorModal",
        "SemanticSearchModal",
        "AIAssistantModal",
    ):
        assert getattr(app_mod, cls_name) is getattr(modals_mod, cls_name)
        assert getattr(root_app_mod, cls_name) is getattr(modals_mod, cls_name)


# ── Bugs #4, #5, #6, #7, #10, #11, #12, #13, #14: TUI Async Tests ─────────────


class TestPhase23TUIHardening:
    @pytest.mark.asyncio
    async def test_bug04_new_note_thai_slug_validation_and_quote_escaping(self, tmp_path: Path):
        vdir = tmp_path / "thai_vault"
        vdir.mkdir()
        (vdir / "note").mkdir()
        app = app_mod.VaultApp(model.load_vault(vdir))

        async with app.run_test(size=(120, 32)) as pilot:
            await pilot.pause()
            # 1. Invalid custom ID is blocked by NewNoteModal
            modal = app_mod.NewNoteModal()
            captured: list[dict] = []
            modal.dismiss = lambda res: captured.append(res)
            app.push_screen(modal)
            await pilot.pause()
            modal.query_one("#modal-title").value = "Bad Path Test"
            modal.query_one("#modal-id").value = "../escape"
            modal._submit()
            await pilot.pause()
            assert captured == []

            # 2. Thai-only titles generate valid distinct ASCII IDs (never `not_...`)
            modal.query_one("#modal-id").value = ""
            modal.query_one("#modal-title").value = "สรุปงานวันนี้"
            modal._submit()
            modal.query_one("#modal-title").value = "ไอเดียใหม่"
            modal._submit()
            assert len(captured) == 2
            id1, id2 = captured[0]["id"], captured[1]["id"]
            assert id1 != id2
            assert "..." not in id1 and "..." not in id2
            assert ref.validate_note_id(id1)[0] is True
            assert ref.validate_note_id(id2)[0] is True
            app.pop_screen()

            # 3. Quote escaping & folder population in action_new_note
            app.action_new_note()
            await pilot.pause()
            nm = app.screen
            nm.query_one("#modal-title").value = 'Note "Quoted" Title'
            nm.query_one("#modal-id").value = "not_quoted"
            nm._submit()
            await pilot.pause(0.1)
            assert "not_quoted" in app.vault.notes
            assert app.vault.notes["not_quoted"].folder == "note"
            reloaded = model.load_vault(vdir)
            assert reloaded.notes["not_quoted"].title == 'Note "Quoted" Title'

    @pytest.mark.asyncio
    async def test_bug05_vault_profile_modal_preserves_existing_user_folder(self, tmp_path: Path, monkeypatch):
        vaults_json = tmp_path / "vaults.json"
        guide_dir = tmp_path / "guide_vault"
        monkeypatch.setenv("SCHEMARIN_VAULTS_PATH", str(vaults_json))
        monkeypatch.setenv("SCHEMARIN_GUIDE_VAULT_PATH", str(guide_dir))

        user_dir = tmp_path / "my_existing_notes"
        user_dir.mkdir()
        (user_dir / "my_note.md").write_text("# My Existing Note\n\nKeep me intact.\n", encoding="utf-8")

        model.ensure_guide_vault(guide_dir=guide_dir, vaults_path=vaults_json)
        app = app_mod.VaultApp(model.load_vault(guide_dir))

        async with app.run_test(size=(120, 32)) as pilot:
            await pilot.pause()
            app.action_open_vault_profiles()
            await pilot.pause()
            modal = app.screen
            await pilot.click("#btn-vault-new")
            await pilot.pause()
            modal.query_one("#vault-name").value = "Existing User Vault"
            modal.query_one("#vault-dir").value = str(user_dir)
            # Leave template at default "starter" — must NOT inject 3 starter template notes
            await pilot.click("#btn-vault-save")
            await pilot.pause(0.15)
            assert set(app.vault.notes.keys()) == {"my_note"}
            assert not (user_dir / "note" / "not_workspace_index.md").exists()

            # Deleting all notes in an existing Starter vault & re-opening must NOT re-inject starter notes
            (user_dir / "my_note.md").unlink()
            app.action_open_vault_profiles()
            await pilot.pause()
            modal2 = app.screen
            await pilot.click("#btn-vault-save")
            await pilot.pause(0.15)
            assert len(app.vault.notes) == 0

    @pytest.mark.asyncio
    async def test_bug06_and_07_modal_worker_guards_and_chat_model_sorting(self, tmp_path: Path, monkeypatch):
        prof_path = tmp_path / "profiles.json"
        monkeypatch.setenv("SCHEMARIN_PROFILES_PATH", str(prof_path))
        app = app_mod.VaultApp(model.demo_vault())

        async with app.run_test(size=(120, 32)) as pilot:
            await pilot.pause()
            # 1. AIProfileModal sorts chat models before aqa/embedding and never auto-fills `aqa`
            app.action_open_ai_profiles()
            await pilot.pause()
            modal = app.screen
            await pilot.click("#btn-prof-new")
            await pilot.pause()
            mixed = ["aqa", "embedding-001", "gemini-2.5-flash", "gemini-2.5-pro", "imagen-3"]
            modal._fetch_gen += 1
            modal._on_models_fetched(modal._fetch_gen, "__new__", True, mixed, "Fetched 5 models.")
            await pilot.pause()
            assert modal._fetched_models[:2] == ["gemini-2.5-flash", "gemini-2.5-pro"]
            assert modal.query_one("#prof-model").value == ""  # multiple chat models -> user picks explicitly

            # Single chat model + embedding model -> auto-selects the 1 chat model
            modal._fetch_gen += 1
            modal._on_models_fetched(
                modal._fetch_gen, "__new__", True, ["nomic-embed-text", "nvidia/nemotron-3-nano-4b"], "Fetched 2."
            )
            await pilot.pause()
            assert modal.query_one("#prof-model").value == "nvidia/nemotron-3-nano-4b"

            # Stale generation / wrong profile ID callback is ignored
            modal._on_models_fetched(modal._fetch_gen - 1, "__new__", True, ["stale-model"], "Stale.")
            assert modal.query_one("#prof-model").value == "nvidia/nemotron-3-nano-4b"
            modal.dismiss(False)
            await pilot.pause()

            # 2. SemanticSearchModal callback after dismissal must not crash
            sem = app_mod.SemanticSearchModal(app.vault)
            app.push_screen(sem)
            await pilot.pause()
            gen = sem._search_gen
            sem.dismiss(None)
            await pilot.pause()
            sem._on_search_done(gen, "query", "hybrid", [], "")  # no crash when unmounted

    @pytest.mark.asyncio
    async def test_bug10_11_12_13_export_validate_staging_crlf_and_autoreload(self, tmp_path: Path):
        vdir = tmp_path / "ops_vault"
        (vdir / "_staging").mkdir(parents=True)
        (vdir / "concept").mkdir(parents=True)

        # Staging note with CRLF and NO governance/pinned keys in frontmatter
        stage_file = vdir / "_staging" / "con_crlf.md"
        stage_file.write_bytes(
            b"---\r\nid: con_crlf\r\ntitle: CRLF Staging\r\ntype: concept\r\n---\r\n\r\n"
            b"Broken link: [[con_missing]]\r\n- [c1] Draft claim (pending, conf: 0.70)\r\n"
        )
        (vdir / "concept" / "con_ok.md").write_text(
            "---\nid: con_ok\ntitle: OK\ntype: concept\n---\nLinks [[con_crlf]].\n",
            encoding="utf-8",
        )

        # Launch on demo_vault first -> test Bug #13 switch_vault starts auto-reload timer
        app = app_mod.VaultApp(model.demo_vault())
        async with app.run_test(size=(120, 32)) as pilot:
            await pilot.pause()
            assert app._auto_reload_started is False

            app.switch_vault(model.load_vault(vdir))
            await pilot.pause(0.1)
            assert app._auto_reload_started is True

            # Bug #11: action_validate_vault opens con_crlf (has broken link)
            app.open_note("con_ok")
            await pilot.pause()
            app.action_validate_vault()
            await pilot.pause()
            assert app.current == "con_crlf"

            # Bug #12a: Toggle Pin persists onto CRLF file without existing pinned key
            app.action_toggle_pinned()
            await pilot.pause()
            assert "pinned: true" in stage_file.read_text(encoding="utf-8")

            # Bug #12b: Reject on note lacking governance: writes governance: rejected + Undo cleans trash copy
            app.action_reject_staging()
            await pilot.pause()
            assert "governance: rejected" in stage_file.read_text(encoding="utf-8")
            assert (vdir / ".schemarin" / "trash" / "con_crlf.md").exists()

            app.action_undo_governance()
            await pilot.pause()
            assert "governance: staging" in stage_file.read_text(encoding="utf-8")
            assert not (vdir / ".schemarin" / "trash" / "con_crlf.md").exists()

            # Bug #12c: Approve promotes cleanly and does not trigger spurious auto-reload (Bug #13)
            reload_calls: list[bool] = []
            orig_reload = app.action_reload
            app.action_reload = lambda silent=False: (reload_calls.append(silent), orig_reload(silent=silent))
            app.action_approve_staging()
            await pilot.pause()
            assert (vdir / "concept" / "con_crlf.md").exists()
            assert not stage_file.exists()
            assert "governance: approved" in (vdir / "concept" / "con_crlf.md").read_text(encoding="utf-8")
            app._check_vault_auto_reload()
            assert reload_calls == []

            # Bug #10: Export SVG & HTML forward live gv._pos and save inside vault.root
            gv = app.query_one(app_mod.GraphView)
            gv._pos = {"con_crlf": (10.0, 20.0), "con_ok": (30.0, 40.0)}
            captured_pos: list[dict | None] = []
            orig_svg = app_mod.export_svg

            def _spy_svg(v, positions=None, **kw):
                captured_pos.append(positions)
                return orig_svg(v, positions=positions, **kw)

            with unittest.mock.patch.object(app_mod, "export_svg", side_effect=_spy_svg):
                app.action_export_svg()
            assert captured_pos and captured_pos[0] == {"con_crlf": (10.0, 20.0), "con_ok": (30.0, 40.0)}
            assert (vdir / "export_graph.svg").exists()

    @pytest.mark.asyncio
    async def test_bug14_workbench_history_diff_yaml_link_fix_and_tab3_profile_guard(self, tmp_path: Path):
        vdir = tmp_path / "wb_vault"
        vdir.mkdir()
        raw_note = (
            "---\n"
            "id: con_src\n"
            'title: "Source"\n'
            "type: concept\n"
            "author: Alice\n"
            "links:\n"
            "  - con_typo_target\n"
            "---\n\n"
            "Body text.\n"
        )
        (vdir / "con_src.md").write_text(raw_note, encoding="utf-8")
        (vdir / "con_real_target.md").write_text(
            "---\nid: con_real_target\ntitle: Real Target\ntype: concept\n---\nTarget.\n",
            encoding="utf-8",
        )
        vault = model.load_vault(vdir)
        app = app_mod.VaultApp(vault)

        async with app.run_test(size=(120, 32)) as pilot:
            await pilot.pause()
            app.open_note("con_src")
            await pilot.pause()

            # 1. Tab 4 History diff against disk shows 0 diff on [Current] and disables Rollback
            app.action_open_note_history()
            await pilot.pause(0.1)
            modal = app.screen
            assert isinstance(modal, app_mod.AIAssistantModal)
            assert "(No differences)" in str(modal.query_one("#ai-hist-diff-view").render())
            assert modal.query_one("#btn-ai-rollback").disabled is True

            # 2. Tab 3 Profile switch does not trigger unsolicited Tab 1 live analysis
            modal.action_switch_tab(3)
            await pilot.pause(0.1)
            ran_tab1: list[bool] = []
            orig_run = modal._refresh_header_and_run
            modal._refresh_header_and_run = lambda force_refresh=False: (ran_tab1.append(True), orig_run(force_refresh=force_refresh))
            modal.action_open_profiles()
            await pilot.pause()
            assert isinstance(app.screen, app_mod.AIProfileModal)
            app.screen.dismiss(True)
            await pilot.pause(0.1)
            assert ran_tab1 == []

            # 3. Tab 3 Fix rewrites YAML `links:` frontmatter too so broken link stays gone on reload
            modal._apply_selected_vault_fixes()
            await pilot.pause(0.1)

            updated_disk = (vdir / "con_src.md").read_text(encoding="utf-8")
            assert "con_real_target" in updated_disk
            assert "con_typo_target" not in updated_disk
            assert "author: Alice" in updated_disk
            assert model.load_vault(vdir).broken_links("con_src") == []
