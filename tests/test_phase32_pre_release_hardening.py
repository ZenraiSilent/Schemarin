"""Regression suite for Phase 32 — Final Pre-Release Hardening (All 27 Verified Bugs)."""

from __future__ import annotations

import argparse
from datetime import date, datetime
import io
import json
import math
from pathlib import Path
import sys
import types
import unittest.mock

import pytest
from textual.widgets import TextArea

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import ai as root_ai
import schemarin.ai as pkg_ai
import schemarin.cli as cli_mod
import schemarin.embeddings as emb_mod
import schemarin.history as history_mod
import schemarin.model as model_mod
from schemarin.app import VaultApp, _rewrite_claim_statuses_in_text
from schemarin.mcp_server import SchemarinMCPServer
from schemarin.modals import (
    AIAssistantModal,
    InsertClaimModal,
    NewNoteModal,
    RecycleBinModal,
    VaultProfileModal,
    find_text_matches,
    format_okf_wikilink,
)
from schemarin.model import (
    ALIASES,
    FRONTMATTER,
    PREFIX,
    STAGING,
    TYPES,
    Claim,
    Link,
    Note,
    Vault,
    VaultProfile,
    create_vault_from_template,
    demo_vault,
    export_svg,
    group_meta,
    load_vault,
    migrate_vault_frontmatter,
    parse_note_content,
    render_note_markdown,
    upsert_vault_profile,
)
from schemarin.refactor import (
    _load_refactor_log,
    execute_refactor_plan,
    has_refactor_undo,
    plan_rename_note_id,
    undo_last_refactor,
)


def _iso_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path, Path]:
    home = tmp_path / ".schemarin"
    vaults_json = home / "vaults.json"
    guide_dir = home / "guide_vault"
    diary_dir = home / "diary_vault"
    profiles_json = home / "profiles.json"
    monkeypatch.setenv("SCHEMARIN_VAULTS_PATH", str(vaults_json))
    monkeypatch.setenv("SCHEMARIN_GUIDE_VAULT_PATH", str(guide_dir))
    monkeypatch.setenv("SCHEMARIN_DIARY_VAULT_PATH", str(diary_dir))
    monkeypatch.setenv("SCHEMARIN_PROFILES_PATH", str(profiles_json))
    return vaults_json, guide_dir, diary_dir


def _rpc(server: SchemarinMCPServer, method: str, params: dict) -> dict:
    resp = server.handle_message({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    assert resp is not None
    return resp


class TestPhase32CoreModelAndPackaging:
    def test_bug24_25_root_ai_shim_identity_and_pyproject_license_table(self):
        assert root_ai is pkg_ai
        pyproject_text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        assert 'license = "MIT"' in pyproject_text
        for pyver in ("3.10", "3.11", "3.12", "3.13", "3.14", "3.15"):
            assert f"Programming Language :: Python :: {pyver}" in pyproject_text
        gitignore_text = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
        for pat in (".schemarin/", "History Chat/", "export_graph.svg", "export_graph.html", ".venv/", "venv/"):
            assert pat in gitignore_text

    def test_bug02_nine_typologies_unified_everywhere(self, tmp_path: Path):
        assert set(TYPES.keys()) == {
            "entity", "concept", "event", "place", "procedure", "claim", "source", "question", "note",
        }
        assert PREFIX["src"] == "source"
        assert PREFIX["qst"] == "question"
        assert PREFIX["not"] == "note"
        assert ALIASES["sources"] == "source"
        assert ALIASES["questions"] == "question"

        assert NewNoteModal._compute_slug(None, "Attention Paper", "source") == "src_attention_paper"
        assert NewNoteModal._compute_slug(None, "Why Decay Works", "question") == "qst_why_decay_works"

        heur = pkg_ai.LocalHeuristicAssistant()
        assert heur.organize_note(Note(id="src_paper", title="Paper", body="Ref [[con_a]]")).recommended_type == "source"
        assert heur.organize_note(Note(id="qst_why", title="Why?", body="Open question")).recommended_type == "question"

        vdir = tmp_path / "mcp_9types"
        (vdir / "_staging").mkdir(parents=True)
        srv = SchemarinMCPServer(vault_path=vdir)
        _rpc(srv, "initialize", {})
        for nt in ("source", "question"):
            res = _rpc(srv, "tools/call", {
                "name": "stage_note",
                "arguments": {"title": f"Test {nt}", "body": "Body text", "note_type": nt},
            })["result"]
            assert not res.get("isError"), res
            payload = json.loads(res["content"][0]["text"])
            assert payload["status"] == "staged"
            assert payload["path"].startswith(f"_staging/{'src_' if nt == 'source' else 'qst_'}")

        v = load_vault(vdir)
        svg = export_svg(v)
        assert "<svg" in svg

    def test_bug03_claims_yaml_plus_body_merge_and_render_non_duplication(self):
        raw = (
            "---\n"
            "id: clm_mix\n"
            "title: Mixed Claims\n"
            "type: claim\n"
            "governance: staging\n"
            "claims:\n"
            "  - id: c1\n"
            '    text: "YAML claim"\n'
            "    status: pending\n"
            "---\n"
            "# Mixed Claims\n\n"
            "- [c2] Body claim (pending, conf: 0.75)\n"
        )
        note = parse_note_content(raw, "clm_mix")
        assert [c.id for c in note.claims] == ["c1", "c2"]

        note.claims.append(Claim("c3", "Added via AI", "pending", 0.65))
        rendered = render_note_markdown(note, base_text=raw)
        assert rendered.count("[c1]") == 0
        assert "id: c1" in rendered
        assert "[c2]" in rendered
        assert "[c3]" in rendered

        promoted = _rewrite_claim_statuses_in_text(raw, target_status="active")
        reparsed = parse_note_content(promoted, "clm_mix")
        assert {c.id: c.status for c in reparsed.claims} == {"c1": "active", "c2": "active"}

        reverted = _rewrite_claim_statuses_in_text(
            promoted,
            target_status="pending",
            status_map={"c1": "pending", "c2": "pending"},
            from_statuses=("active",),
        )
        assert {c.id: c.status for c in parse_note_content(reverted, "clm_mix").claims} == {
            "c1": "pending",
            "c2": "pending",
        }

    def test_bug07_empty_and_eof_frontmatter_no_duplicate_migrate(self, tmp_path: Path):
        vdir = tmp_path / "fm_vault"
        vdir.mkdir()
        empty_fm = vdir / "not_empty.md"
        eof_fm = vdir / "con_eof.md"
        empty_fm.write_bytes(b"---\n---\nJust body.\n")
        eof_fm.write_bytes(b"---\nid: con_eof\ntitle: EOF Only\ntype: concept\n---")

        assert FRONTMATTER.match(empty_fm.read_text(encoding="utf-8")) is not None
        assert FRONTMATTER.match(eof_fm.read_text(encoding="utf-8")) is not None
        n_empty = parse_note_content(empty_fm.read_text(encoding="utf-8"), "not_empty")
        assert n_empty.body.strip() == "Just body."

        v = load_vault(vdir)
        assert migrate_vault_frontmatter(v) == 0
        assert empty_fm.read_text(encoding="utf-8").count("---") == 2

    def test_bug10_half_life_zero_negative_nan_guarded_and_validated(self):
        for bad_hl in (0.0, -0.01, float("nan"), float("inf")):
            n = Note(id="n1", title="N1", confidence=0.8, half_life=bad_hl, mtime=1000.0)
            assert n.effective_confidence(now=2000.0) == 0.8
            v = Vault(None, {"n1": n})
            issues = v.validate()
            assert any("half_life" in msg for msg in issues), (bad_hl, issues)

    def test_bug17_18b_20_governance_case_rejected_group_and_unpin_tag(self):
        n_cand = parse_note_content("---\nid: c_1\ngovernance: Candidate\n---\nBody\n", "c_1")
        n_conf = parse_note_content("---\nid: c_2\ngovernance: Confirmed\n---\nBody\n", "c_2")
        assert n_cand.governance == "candidate"
        assert n_conf.governance == "confirmed"

        n_rej = Note(id="clm_rej", title="Rejected", type="claim", folder="_staging", governance="rejected")
        assert n_rej.group == "rejected"
        assert n_rej.group != STAGING
        assert n_rej.group != "claim"
        assert group_meta("rejected") == ("Rejected", "⊘")

        raw_pinned = "---\nid: not_pin\ntitle: Pin Tag Test\ntype: note\npinned: true\n---\n#pinned\n"
        n_pin = parse_note_content(raw_pinned, "not_pin")
        n_pin.pinned = False
        rendered = render_note_markdown(n_pin, base_text=raw_pinned)
        assert "pinned: false" in rendered
        assert parse_note_content(rendered, "not_pin").pinned is False

    def test_bug21_midnight_template_creation_preserves_streak(self, tmp_path: Path, monkeypatch):
        class MidnightDateTime(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime(2026, 11, 26, 0, 0, 5, tzinfo=tz)

        class MidnightDate(date):
            @classmethod
            def today(cls):
                return date(2026, 11, 26)

        monkeypatch.setattr(model_mod, "datetime", MidnightDateTime)
        monkeypatch.setattr(model_mod, "date", MidnightDate)
        monkeypatch.setattr(model_mod.time, "time", lambda: datetime(2026, 11, 26, 0, 0, 5).timestamp())

        gdir = tmp_path / "guide_midnight"
        v = create_vault_from_template(gdir, "guide")
        activity = history_mod.collect_vault_daily_activity(v)
        days = sorted(activity.keys())
        for d_off in range(7):
            assert date(2026, 11, 26 - d_off) in days
        assert history_mod.compute_activity_streak(activity, today=date(2026, 11, 26)) == 7


class TestPhase32RefactorAiCliAndMcp:
    def test_bug06_15_rename_migrates_history_preserves_meta_and_safe_undo(self, tmp_path: Path):
        vdir = tmp_path / "ref_vault"
        (vdir / "concept").mkdir(parents=True)
        old_p = vdir / "concept" / "con_old.md"
        old_p.write_bytes(
            b"---\r\nid: con_old\r\ntitle: Old Concept\r\ntype: concept\r\ncommit: abc1234\r\n---\r\nBody line\r\n"
        )
        v = load_vault(vdir)
        old_created = v.notes["con_old"].created
        history_mod.snapshot_note(v, v.notes["con_old"], reason="initial")

        plan = plan_rename_note_id(v, "con_old", "con_new")
        res = execute_refactor_plan(v, plan)
        assert res.ok
        assert "con_new" in v.notes
        assert v.notes["con_new"].commit == "abc1234"
        assert pytest.approx(v.notes["con_new"].created, abs=1.0) == old_created
        revs = history_mod.list_revisions(v, "con_new")
        assert revs and all(r.note_id == "con_new" for r in revs)

        # Modify note post-refactor before undoing -> pre_refactor_undo snapshot saved
        new_p = vdir / "concept" / "con_new.md"
        new_p.write_bytes(new_p.read_bytes() + b"Post-refactor edit\r\n")

        # Simulate collision on destination -> undo must FAIL WITHOUT dropping undo log!
        old_p.write_bytes(b"---\nid: con_blocker\n---\n")
        blocked = undo_last_refactor(v)
        assert not blocked.ok
        assert has_refactor_undo(v) is True
        assert len(_load_refactor_log(v)) == 1
        old_p.unlink()

        undone = undo_last_refactor(v)
        assert undone.ok
        revs_back = history_mod.list_revisions(v, "con_old")
        assert any(r.reason == "pre_refactor_undo" for r in revs_back)
        assert not (vdir / ".schemarin" / "history" / "con_new").exists()

    def test_bug09_hybrid_search_field_filter_cli_and_mcp(self, tmp_path: Path, monkeypatch):
        vdir = tmp_path / "search_vault"
        (vdir / "concept").mkdir(parents=True)
        (vdir / "concept" / "con_title_hit.md").write_text(
            "---\nid: con_title_hit\ntitle: Kubernetes Guide\ntype: concept\n---\nUnrelated text\n",
            encoding="utf-8",
        )
        (vdir / "concept" / "con_body_hit.md").write_text(
            "---\nid: con_body_hit\ntitle: Unrelated Title\ntype: concept\n---\nMentions kubernetes in prose.\n",
            encoding="utf-8",
        )
        v = load_vault(vdir)

        fake_hits = [
            model_mod.SearchHit(v.notes["con_body_hit"], 0.95, "prose", "hybrid"),
            model_mod.SearchHit(v.notes["con_title_hit"], 0.85, "title", "hybrid"),
        ]
        monkeypatch.setattr(emb_mod, "resolve_embedding_config", lambda **kw: object())
        monkeypatch.setattr(emb_mod, "hybrid_search", lambda *a, **kw: list(fake_hits))

        # CLI --hybrid --field title
        buf = io.StringIO()
        monkeypatch.setattr(sys, "stdout", buf)
        rc = cli_mod.cmd_search(
            argparse.Namespace(
                vault=str(vdir), query="kubernetes", limit=10, hybrid=True, semantic=False,
                embed_model=None, embed_url=None, field="title", json=True,
            )
        )
        assert rc == 0
        cli_ids = [r["id"] for r in json.loads(buf.getvalue())]
        assert cli_ids == ["con_title_hit"]

        # MCP search_vault mode="hybrid", field="title"
        import schemarin.mcp_server as mcp_mod
        monkeypatch.setattr(mcp_mod, "resolve_embedding_config", lambda **kw: object())
        monkeypatch.setattr(mcp_mod, "hybrid_search", lambda *a, **kw: list(fake_hits))
        srv = SchemarinMCPServer(vault_path=vdir)
        _rpc(srv, "initialize", {})
        mres = _rpc(srv, "tools/call", {
            "name": "search_vault",
            "arguments": {"query": "kubernetes", "mode": "hybrid", "field": "title"},
        })["result"]
        mcp_ids = [r["id"] for r in json.loads(mres["content"][0]["text"])["results"]]
        assert mcp_ids == ["con_title_hit"]

    def test_bug11_13_16_mcp_diary_read_created_links_and_overwrite_snapshot(self, tmp_path: Path, monkeypatch):
        vaults_json, guide_dir, diary_dir = _iso_env(tmp_path, monkeypatch)
        model_mod.set_active_vault_profile("diary", vaults_path=vaults_json)
        srv = SchemarinMCPServer()
        loaded = srv._load_vault()
        assert loaded.root == diary_dir.resolve()
        assert len(loaded.notes) == 15

        # Legacy note without explicit created: -> read_note uses min(history earliest, mtime)
        legacy_dir = tmp_path / "mcp_legacy"
        (legacy_dir / "_staging").mkdir(parents=True)
        (legacy_dir / "_staging" / "con_s.md").write_text("---\nid: con_s\ntitle: S\n---\nInitial\n", encoding="utf-8")
        v = load_vault(legacy_dir)
        hist_dir = history_mod._history_dir(legacy_dir, "con_s")
        hist_dir.mkdir(parents=True)
        (hist_dir / "rev_1.md").write_text("---\nid: con_s\ntitle: S\n---\nOld\n", encoding="utf-8")
        (hist_dir / "index.json").write_text(json.dumps([
            {"rev_id": "rev_1", "note_id": "con_s", "timestamp": "2024-02-03 10:00:00", "reason": "manual_save", "sha256": "abc", "filename": "rev_1.md"}
        ]), encoding="utf-8")

        srv_l = SchemarinMCPServer(vault_path=legacy_dir)
        _rpc(srv_l, "initialize", {})
        read_res = json.loads(_rpc(srv_l, "tools/call", {"name": "read_note", "arguments": {"note_id": "con_s"}})["result"]["content"][0]["text"])
        assert read_res["created"] == "2024-02-03"

        # stage_note strips [[...#...|...]] links + snapshots on overwrite_staging=True
        stage_res = json.loads(_rpc(srv_l, "tools/call", {
            "name": "stage_note",
            "arguments": {
                "note_id": "con_s",
                "title": "Updated S",
                "body": "Body v2",
                "overwrite_staging": True,
                "links": ["[[Con_Other#Top|Alias]]"],
            },
        })["result"]["content"][0]["text"])
        assert stage_res["status"] == "staged"
        md_after = (legacy_dir / "_staging" / "con_s.md").read_text(encoding="utf-8")
        assert "[[con_other]]" in md_after and "[[[[" not in md_after
        assert any(r.reason == "pre_mcp_stage_overwrite" for r in history_mod.list_revisions(load_vault(legacy_dir), "con_s"))

    def test_bug12_13a_16_23_ai_heuristics_draft_guard_clamp_and_cli_active_vault(self, tmp_path: Path, monkeypatch):
        vaults_json, guide_dir, _ = _iso_env(tmp_path, monkeypatch)
        model_mod.ensure_guide_vault(guide_dir=guide_dir, vaults_path=vaults_json)
        (guide_dir / ".schemarin").mkdir(parents=True, exist_ok=True)
        (guide_dir / ".schemarin" / "config.yaml").write_text(
            "ai:\n  model: gpt-4.1-mini-from-active-vault\n", encoding="utf-8"
        )

        # CLI active vault fallback without --vault
        note, rvault = pkg_ai._resolve_cli_note_and_vault("not_welcome_guide", None)
        assert note.id == "not_welcome_guide"
        assert rvault is not None and rvault.root == guide_dir.resolve()

        buf = io.StringIO()
        monkeypatch.setattr(sys, "stdout", buf)
        assert pkg_ai.run_ai_config(argparse.Namespace(vault=None, json=True)) == 0
        assert json.loads(buf.getvalue())["model"] == "gpt-4.1-mini-from-active-vault"

        # Heuristics ignores ![[embed.svg]] and assets
        org = pkg_ai.LocalHeuristicAssistant().organize_note(
            Note(id="not_x", title="Test", body="![[diagram.svg]] [[pic.png]] [[con_real]]"),
        )
        assert [l.target for l in org.suggested_links] == ["con_real"]

        # Body-only draft keeps YAML frontmatter
        base_note = Note(id="con_b", title="Keep Title", type="concept", confidence=0.9, governance="confirmed", tags={"ai"}, created=1700000000.0, created_explicit=True)
        enforced = pkg_ai._enforce_frontmatter_id("# New Body Only\nText\n", "con_b", fallback_note=base_note)
        parsed = parse_note_content(enforced, "con_b")
        assert parsed.title == "Keep Title"
        assert parsed.governance == "confirmed"
        assert parsed.created_explicit is True

        # AIAssistant clamps out-of-range/NaN confidence and strips [[...]] on suggested links
        svc = pkg_ai.AIAssistant(pkg_ai.AIConfig(api_key="sk-test"))
        assert [l.target for l in svc._parse_suggested_links([{"target": "[[Con_X#Top|Alias]]", "weight": 2.5}])] == ["con_x"]

        bad_resp = {
            "choices": [{
                "message": {
                    "content": json.dumps({
                        "summary": "Ok",
                        "key_points": [],
                        "epistemic_status": "hypothesis",
                        "confidence_assessment": float("nan"),
                        "recommended_type": "source",
                        "recommended_tags": ["Cafe\u0301"],
                        "extracted_claims": [],
                        "suggested_links": [{"target": "[[con_y]]"}],
                    })
                }
            }]
        }
        monkeypatch.setattr(svc.client, "chat_completion", lambda *a, **kw: bad_resp)
        res = svc.analyze_note(base_note)
        assert math.isfinite(res.summary.confidence_assessment or 0.0)
        assert 0.0 <= (res.summary.confidence_assessment or 0.0) <= 1.0
        assert res.organization.recommended_tags == ["caf\u00e9"]
        assert res.organization.suggested_links[0].target == "con_y"

        # run_ai_organize --apply preserves CRLF
        crlf_p = tmp_path / "crlf.md"
        crlf_p.write_bytes(b"---\r\nid: con_crlf\r\ntitle: \"CRLF\"\r\ntype: concept\r\n---\r\nBody #ai\r\n")
        assert pkg_ai.run_ai_organize(argparse.Namespace(note_path=str(crlf_p), vault=None, fallback=True, model=None, apply=True, json=True)) == 0
        assert b"\r\r\n" not in crlf_p.read_bytes()

    def test_bug13c_rollback_and_trash_restore_preserve_created(self, tmp_path: Path):
        vdir = tmp_path / "hist_created"
        (vdir / "note").mkdir(parents=True)
        np = vdir / "note" / "not_legacy.md"
        np.write_text("---\nid: not_legacy\ntitle: Legacy\n---\nV1\n", encoding="utf-8")
        v = load_vault(vdir)
        orig_created = 1600000000.0
        v.notes["not_legacy"].created = orig_created
        history_mod.snapshot_note(v, v.notes["not_legacy"], reason="save")
        np.write_text("---\nid: not_legacy\ntitle: Legacy\n---\nV2\n", encoding="utf-8")
        rolled = history_mod.rollback_note_revision(v, v.notes["not_legacy"], history_mod.list_revisions(v, "not_legacy")[0].rev_id)
        assert pytest.approx(rolled.created, abs=1e-3) == orig_created

        titem = history_mod.move_note_to_trash(v, rolled, reason="deleted")
        restored = history_mod.restore_trash_item(v, titem.trash_id)
        assert pytest.approx(restored.created, abs=1e-3) == orig_created


class TestPhase32TuiModalsAndEditingGuards:
    def test_bug19_22_find_text_matches_unicode_case_and_wikilink_format(self):
        assert find_text_matches("İstanbul target", "target", case_sensitive=False) == [((0, 9), (0, 15))]
        assert format_okf_wikilink("[[con_a#Sec|Alias]]", relation="rel: supports", weight=0.8) == "[[con_a|Alias]] (rel: supports, w: 0.80)"
        modal = InsertClaimModal(suggested_id="c1", source_options=[("src_1", "S1")])
        assert not hasattr(modal, "_source_options")

    @pytest.mark.asyncio
    async def test_bug01_05_active_edit_guards_and_reload_zombie_recovery(self, tmp_path: Path, monkeypatch):
        _iso_env(tmp_path, monkeypatch)
        vdir = tmp_path / "edit_guards"
        (vdir / "concept").mkdir(parents=True)
        (vdir / "_staging").mkdir(parents=True)
        c1 = vdir / "concept" / "con_one.md"
        c2 = vdir / "concept" / "con_two.md"
        c1.write_text("---\nid: con_one\ntitle: One\ntype: concept\n---\n# One\nAlpha\n", encoding="utf-8")
        c2.write_text("---\nid: con_two\ntitle: Two\ntype: concept\n---\n# Two\nBeta\n", encoding="utf-8")

        v = load_vault(vdir)
        item = history_mod.move_note_to_trash(v, v.notes["con_two"])
        assert item is not None

        app = VaultApp(v)
        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause(0.1)
            app.open_note("con_one")
            app.action_edit()
            await pilot.pause(0.05)
            ed = app.query_one("#note-editor", TextArea)
            ed.load_text(ed.text + "\nUNSAVED BUFFER\n")

            # Critical #1 & #5: active-edit blocks RecycleBin, AI Workbench, History, Pin, UndoGov, Refactor, Migrate
            app.action_open_recycle_bin()
            app.action_ai_assistant()
            app.action_open_note_history()
            app.action_toggle_pinned()
            app.action_undo_governance()
            app.action_open_refactor()
            app.action_undo_refactor()
            app.action_migrate_vault()
            await pilot.pause(0.05)
            assert len(app.screen_stack) == 1
            assert app.current == "con_one"

            # action_edit while already editing + previewing keeps unsaved text
            app.previewing_note = True
            app.action_edit()
            await pilot.pause(0.05)
            assert not app.previewing_note
            assert "UNSAVED BUFFER" in app.query_one("#note-editor", TextArea).text

            # Terminal $EDITOR blocked while dirty
            monkeypatch.setenv("EDITOR", "vim")
            monkeypatch.setattr("subprocess.call", lambda *a, **kw: pytest.fail("Should not launch terminal editor while dirty"))
            app.action_external_edit()

            # Reload blocked while dirty
            app.action_reload()
            assert app.editing_note is True

            # Unmodified edit + disk file deleted -> Reload exits edit mode cleanly (no zombie trap!)
            ed.load_text(app._edit_initial_text)
            c1.unlink()
            app.action_reload()
            await pilot.pause(0.05)
            assert app.editing_note is False
            assert app.current is None
            app.action_quit()

        # Defense-in-depth: RecycleBinModal._sync_parent_app never switches app.current during editing_note
        fake_app = types.SimpleNamespace(editing_note=True, current="con_one")
        rb = RecycleBinModal(vault=demo_vault())
        object.__setattr__(rb, "_app", fake_app)
        rb._sync_parent_app("con_two")
        assert fake_app.current == "con_one"

    @pytest.mark.asyncio
    async def test_bug04_08_13_14_18_27_save_crlf_preview_delete_profile_demo_trash_and_folders(self, tmp_path: Path, monkeypatch):
        vaults_json, guide_dir, _ = _iso_env(tmp_path, monkeypatch)

        # Bug #4 CRLF & #8 deleting YAML keys + editing H1 updates in-memory Note on Preview and Save
        vdir = tmp_path / "structured_v"
        (vdir / "_staging").mkdir(parents=True)
        c_p = vdir / "concept"
        c_p.mkdir()
        crlf_note = c_p / "con_edit.md"
        crlf_note.write_bytes(
            b"---\r\nid: con_edit\r\ntitle: Old Title\r\ntype: concept\r\nconfidence: 0.90\r\ntags: [old]\r\n---\r\n# Old Title\r\nBody\r\n"
        )
        upsert_vault_profile(VaultProfile(id="user_tmp", name="User Tmp", path=str(vdir)), activate=True, vaults_path=vaults_json)
        model_mod.ensure_guide_vault(guide_dir=guide_dir, vaults_path=vaults_json)

        app = VaultApp(load_vault(vdir))
        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause(0.1)
            app.open_note("con_edit")
            app.action_edit()
            ed = app.query_one("#note-editor", TextArea)
            ed.load_text("---\r\nid: con_edit\r\ntype: concept\r\n---\r\n# Renamed H1 Heading\r\nUpdated\r\n")
            app._render_editor_preview()
            app.action_save_note()
            await pilot.pause(0.05)

            n_saved = app.vault.notes["con_edit"]
            assert n_saved.title == "Renamed H1 Heading"
            assert n_saved.confidence is None
            assert n_saved.tags == set()
            assert b"\r\r\n" not in crlf_note.read_bytes()

            # #graph-info includes 9-type glyphs (src & qst)
            assert "◇ src" in app.query_one("#graph-info").render().plain

            # Bug #27 + #18c: + New Note auto-creates <type>/ folder in structured vault & writes governance: confirmed
            app.action_new_note()
            await pilot.pause(0.05)
            app.screen.query_one("#modal-title").value = "Paper Ref"
            app.screen.query_one("#modal-type").value = "source"
            app.screen._submit()
            await pilot.pause(0.1)
            if app.editing_note:
                app.action_cancel_edit(force=True)
            assert (vdir / "source" / "src_paper_ref.md").is_file()
            assert app.vault.notes["src_paper_ref"].governance == "confirmed"
            assert app.vault.notes["src_paper_ref"].folder == "source"

            # Bug #14: VaultProfileModal deleting active profile switches app.vault immediately to "guide"
            app.action_open_vault_profiles()
            await pilot.pause(0.1)
            vpm = app.screen
            assert isinstance(vpm, VaultProfileModal)
            vpm._load_selection_into_form("user_tmp")
            vpm._handle_delete()
            await pilot.pause(0.1)
            assert app.vault.root == guide_dir.resolve()
            await pilot.press("escape")
            await pilot.pause(0.05)

            # Bug #6: _after_vault_mutation updates _nav_history & clears old analysis cache
            app._nav_history = ["not_welcome_guide", "old_ghost_id"]
            app._after_vault_mutation(renamed_pair=("old_ghost_id", "con_neural_bridge"))
            assert app._nav_history == ["not_welcome_guide", "con_neural_bridge"]

        # Bug #27 flat vault exception: stays flat if neither _staging nor type folders exist
        flat_dir = tmp_path / "flat_v"
        flat_dir.mkdir()
        (flat_dir / "not_flat0.md").write_text("# Flat\n", encoding="utf-8")
        app_flat = VaultApp(load_vault(flat_dir))
        async with app_flat.run_test(size=(120, 36)) as pilot:
            await pilot.pause(0.05)
            app_flat.action_new_note()
            await pilot.pause(0.05)
            app_flat.screen.query_one("#modal-title").value = "Flat Child"
            app_flat.screen._submit()
            await pilot.pause(0.1)
            assert (flat_dir / "not_flat_child.md").is_file()
            assert not (flat_dir / "note").exists()

        # Bug #18a: --demo reject / undo populates and clears list_trash(vault)
        dv = demo_vault()
        app_demo = VaultApp(dv)
        async with app_demo.run_test(size=(120, 36)) as pilot:
            await pilot.pause(0.1)
            stg = next(n for n in app_demo.vault.notes.values() if n.group == STAGING)
            app_demo.open_note(stg.id)
            app_demo.action_reject_staging()
            await pilot.pause(0.05)
            trash = history_mod.list_trash(app_demo.vault)
            assert any(t.note_id == stg.id and t.status == "rejected" for t in trash)
            app_demo.action_undo_governance()
            await pilot.pause(0.05)
            assert not any(t.note_id == stg.id and t.status == "rejected" for t in history_mod.list_trash(app_demo.vault))

        # Bug #4/#13b/#13c: AIAssistantModal _clone_note, _approve_and_save_draft, _save_note_to_disk CRLF
        crlf_note.write_bytes(b"---\r\nid: con_edit\r\ntitle: Stay\r\ntype: concept\r\ncreated: 2025-05-01\r\n---\r\n# Stay\r\nBody\r\n")
        v2 = load_vault(vdir)
        m = AIAssistantModal(note=v2.notes["con_edit"], vault=v2)
        cloned = m._clone_note()
        assert cloned.created_explicit is True and cloned.created == v2.notes["con_edit"].created
        m._save_note_to_disk(raw_markdown="---\r\nid: con_edit\r\ntitle: Stay\r\n---\r\nBody\r\n")
        assert b"\r\r\n" not in crlf_note.read_bytes()
