"""Comprehensive tests for Phase 22 Deterministic Cross-Vault Refactor Engine."""
from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import sys

import pytest
from textual.widgets import Button, Input, Select, Static

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from schemarin.app import RefactorModal, SettingsModal, VaultApp
from schemarin.cli import main as cli_main
from schemarin.history import list_revisions
from schemarin.model import demo_vault, load_vault
from schemarin.refactor import (
    execute_refactor_plan,
    has_refactor_undo,
    list_broken_link_targets,
    plan_redirect_broken_link,
    plan_rename_note_id,
    undo_last_refactor,
    validate_note_id,
)


def _create_refactor_vault(root: Path) -> Path:
    (root / "concept").mkdir(parents=True, exist_ok=True)
    (root / "claim").mkdir(parents=True, exist_ok=True)
    (root / "_staging").mkdir(parents=True, exist_ok=True)

    # CRLF note with custom unmanaged YAML frontmatter keys + indented nested block + fenced & inline code
    old_note_text = (
        "---\r\n"
        "id: con_old_topic\r\n"
        'title: "Old Topic"\r\n'
        "type: concept\r\n"
        "confidence: 0.85\r\n"
        "author: Dr. Somchai\r\n"
        "aliases:\r\n"
        "  - legacy topic\r\n"
        "links:\r\n"
        "  - con_other\r\n"
        "---\r\n"
        "\r\n"
        "Primary concept linked to [[con_other]] (related, 0.80) and [[con_missing_ref]] (uses, 0.70).\r\n"
        "Self example in inline code: `[[con_old_topic]]` should stay untouched.\r\n"
    )
    (root / "concept" / "con_old_topic.md").write_bytes(old_note_text.encode("utf-8"))

    # Referencing note with multiple wikilink formats, YAML link dict, and fenced code blocks
    other_text = (
        "---\n"
        "id: con_other\n"
        'title: "Other Concept"\n'
        "type: concept\n"
        "confidence: 0.90\n"
        "links:\n"
        "  - target: con_old_topic\n"
        "    relation: extends\n"
        "    weight: 0.9\n"
        "---\n\n"
        "See [[con_old_topic]] (extends, 0.90), [[con_old_topic|Alias Text]], and [[con_old_topic#details]].\n"
        "Inline double backticks ``[[con_old_topic]]`` must stay verbatim.\n\n"
        "```markdown\n"
        "# Code example\n"
        "[[con_old_topic]]\n"
        "[[con_missing_ref]]\n"
        "```\n\n"
        "~~~\n"
        "[[con_old_topic]]\n"
        "~~~\n"
    )
    (root / "concept" / "con_other.md").write_text(other_text, encoding="utf-8")

    # Separate note referencing folder-qualified [[concept/con_old_topic]]
    (root / "concept" / "con_folder_ref.md").write_text(
        "---\n"
        "id: con_folder_ref\n"
        'title: "Folder Ref"\n'
        "type: concept\n"
        "---\n\n"
        "Folder-qualified ref: [[concept/con_old_topic]] (related, 0.82).\n",
        encoding="utf-8",
    )

    # Mapping-style YAML links + broken link
    claim_text = (
        "---\n"
        "id: clm_evidence\n"
        'title: "Evidence Claim"\n'
        "type: claim\n"
        "confidence: 0.78\n"
        "links:\n"
        "  con_old_topic: 0.75\n"
        "  con_missing_ref: 0.50\n"
        "---\n\n"
        "Supports [[con_old_topic]] (supports, 0.75) and cites [[con_missing_ref]].\n"
        "- [c1] Empirical support holds (active, conf: 0.78, src: ep_01)\n"
    )
    (root / "claim" / "clm_evidence.md").write_text(claim_text, encoding="utf-8")

    return root


class TestRefactorUnitAndEdgeCases:
    def test_validate_note_id_rules(self):
        assert validate_note_id("con_valid-01") == (True, "con_valid-01", "")
        assert validate_note_id("  CON_UPPER ")[0] is True
        assert validate_note_id("CON_UPPER")[1] == "con_upper"
        for bad in ("", "a", "../secret", "dir/note", "dir\\note", "bad space", "_leading"):
            ok, _, err = validate_note_id(bad)
            assert not ok and err

    def test_rename_note_id_preserves_code_crlf_custom_yaml_and_undoes_cleanly(self, tmp_path: Path):
        vdir = _create_refactor_vault(tmp_path / "vault")
        vault = load_vault(vdir)

        plan = plan_rename_note_id(vault, "con_old_topic", "con_new_topic")
        assert plan.is_valid
        assert len(plan.changes) == 4
        assert plan.file_moves == [("concept/con_old_topic.md", "concept/con_new_topic.md")]
        assert "a/concept/con_old_topic.md" in plan.combined_diff
        assert "b/concept/con_new_topic.md" in plan.combined_diff

        res = execute_refactor_plan(vault, plan)
        assert res.ok
        assert res.modified_files == 4
        assert has_refactor_undo(vault) is True

        # Old file removed, new file exists with CRLF + unmanaged custom YAML keys preserved
        assert not (vdir / "concept" / "con_old_topic.md").exists()
        new_bytes = (vdir / "concept" / "con_new_topic.md").read_bytes()
        assert b"\r\n" in new_bytes
        new_text = new_bytes.decode("utf-8")
        assert "id: con_new_topic\r\n" in new_text
        assert "author: Dr. Somchai\r\n" in new_text
        assert "aliases:\r\n  - legacy topic\r\n" in new_text
        # Inline code untouched
        assert "`[[con_old_topic]]`" in new_text

        # Referencing note updated everywhere EXCEPT code spans / fenced blocks
        other_after = (vdir / "concept" / "con_other.md").read_text(encoding="utf-8")
        assert "target: con_new_topic" in other_after
        assert "[[con_new_topic]] (extends, 0.90)" in other_after
        assert "[[con_new_topic|Alias Text]]" in other_after
        assert "[[con_new_topic#details]]" in other_after
        assert "``[[con_old_topic]]``" in other_after
        assert "```markdown\n# Code example\n[[con_old_topic]]" in other_after
        assert "~~~\n[[con_old_topic]]\n~~~" in other_after

        folder_after = (vdir / "concept" / "con_folder_ref.md").read_text(encoding="utf-8")
        assert "[[concept/con_new_topic]] (related, 0.82)" in folder_after

        # Mapping-style YAML link updated
        claim_after = (vdir / "claim" / "clm_evidence.md").read_text(encoding="utf-8")
        assert "  con_new_topic: 0.75" in claim_after
        assert "Supports [[con_new_topic]] (supports, 0.75)" in claim_after

        # Vault in-memory index updated
        assert "con_old_topic" not in vault.notes
        assert "con_new_topic" in vault.notes
        assert "con_new_topic" in vault.notes["con_other"].links
        assert vault.notes["con_other"].links["con_new_topic"].weight == pytest.approx(0.9)

        # Snapshots created in .schemarin/history/
        assert list_revisions(vault, "con_other")
        assert list_revisions(vault, "clm_evidence")

        # Undo restores byte-identical original disk files & vault state
        undo_res = undo_last_refactor(vault)
        assert undo_res.ok
        assert not has_refactor_undo(vault)
        assert (vdir / "concept" / "con_old_topic.md").exists()
        assert not (vdir / "concept" / "con_new_topic.md").exists()
        assert "con_old_topic" in vault.notes
        assert "con_new_topic" not in vault.notes
        assert "target: con_old_topic" in (vdir / "concept" / "con_other.md").read_text(encoding="utf-8")

    def test_rename_collision_and_in_memory_demo_vault_undo(self):
        dv = demo_vault()
        bad_missing = plan_rename_note_id(dv, "nonexistent_note", "con_x")
        assert not bad_missing.is_valid

        bad_collide = plan_rename_note_id(dv, "ent_lab_agent", "con_cognitive_telemetry")
        assert not bad_collide.is_valid and "collision" in bad_collide.error.lower()

        bad_same = plan_rename_note_id(dv, "ent_lab_agent", "ent_lab_agent")
        assert not bad_same.is_valid

        # In-memory vault execution & undo roundtrip
        plan = plan_rename_note_id(dv, "ent_lab_agent", "ent_subject_alpha")
        assert plan.is_valid
        res = execute_refactor_plan(dv, plan)
        assert res.ok
        assert "ent_subject_alpha" in dv.notes and "ent_lab_agent" not in dv.notes
        u_res = undo_last_refactor(dv)
        assert u_res.ok
        assert "ent_lab_agent" in dv.notes and "ent_subject_alpha" not in dv.notes

    def test_rename_migrates_embeddings_sqlite_key(self, tmp_path: Path):
        vdir = _create_refactor_vault(tmp_path / "vault")
        vault = load_vault(vdir)
        dbp = vdir / ".schemarin" / "embeddings.sqlite"
        dbp.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(dbp))
        try:
            conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            conn.execute(
                "CREATE TABLE note_embeddings (note_id TEXT PRIMARY KEY, content_hash TEXT, model TEXT, dims INTEGER, vec BLOB, updated_at TEXT)"
            )
            conn.execute(
                "INSERT INTO note_embeddings VALUES (?, ?, ?, ?, ?, ?)",
                ("con_old_topic", "abc", "m1", 2, b"\x00" * 8, "now"),
            )
            conn.commit()
        finally:
            conn.close()

        plan = plan_rename_note_id(vault, "con_old_topic", "con_migrated_id")
        res = execute_refactor_plan(vault, plan)
        assert res.ok

        conn = sqlite3.connect(str(dbp))
        try:
            ids = {r[0] for r in conn.execute("SELECT note_id FROM note_embeddings").fetchall()}
            assert "con_migrated_id" in ids and "con_old_topic" not in ids
        finally:
            conn.close()

        undo_res = undo_last_refactor(vault)
        assert undo_res.ok
        conn = sqlite3.connect(str(dbp))
        try:
            ids = {r[0] for r in conn.execute("SELECT note_id FROM note_embeddings").fetchall()}
            assert "con_old_topic" in ids and "con_migrated_id" not in ids
        finally:
            conn.close()

    def test_bulk_redirect_broken_links_and_listing(self, tmp_path: Path):
        vdir = _create_refactor_vault(tmp_path / "vault")
        vault = load_vault(vdir)

        broken_list = list_broken_link_targets(vault)
        assert len(broken_list) == 1
        assert broken_list[0]["target"] == "con_missing_ref"
        assert "clm_evidence" in broken_list[0]["sources"]
        assert "con_old_topic" in broken_list[0]["sources"]

        plan = plan_redirect_broken_link(vault, "con_missing_ref", "con_other")
        assert plan.is_valid
        # Only the 2 real notes are rewritten; con_other's fenced code block is skipped
        assert [ch.note_id for ch in plan.changes] == ["clm_evidence", "con_old_topic"]
        res = execute_refactor_plan(vault, plan)
        assert res.ok
        assert ("clm_evidence", "con_missing_ref") not in vault.all_broken_links()
        assert ("con_old_topic", "con_missing_ref") not in vault.all_broken_links()
        # Fenced block inside con_other still keeps [[con_missing_ref]] untouched
        assert "[[con_missing_ref]]" in (vdir / "concept" / "con_other.md").read_text(encoding="utf-8")


class TestRefactorCLIAndTUI:
    def test_cli_refactor_workflow(self, tmp_path: Path, capsys):
        vdir = _create_refactor_vault(tmp_path / "vault")

        # 1. broken
        rc = cli_main(["refactor", "broken", "--vault", str(vdir), "--json"])
        assert rc == 0
        brk = json.loads(capsys.readouterr().out)
        assert brk["broken_targets"][0]["target"] == "con_missing_ref"

        # 2. dry-run rename
        rc = cli_main(["refactor", "rename", "con_old_topic", "con_cli_renamed", "--vault", str(vdir), "--dry-run", "--json"])
        assert rc == 0
        dry = json.loads(capsys.readouterr().out)
        assert dry["dry_run"] is True
        assert (vdir / "concept" / "con_old_topic.md").exists()

        # 3. apply redirect then undo
        rc = cli_main(["refactor", "redirect", "con_missing_ref", "con_other", "--vault", str(vdir), "--json"])
        assert rc == 0
        red = json.loads(capsys.readouterr().out)
        assert red["ok"] is True and red["modified_files"] == 2

        rc = cli_main(["refactor", "undo", "--vault", str(vdir), "--json"])
        assert rc == 0
        und = json.loads(capsys.readouterr().out)
        assert und["ok"] is True
        assert load_vault(vdir).all_broken_links()  # Broken links restored cleanly

    @pytest.mark.asyncio
    async def test_tui_refactor_modal_preview_apply_and_undo(self, tmp_path: Path):
        vdir = _create_refactor_vault(tmp_path / "vault")
        app = VaultApp(load_vault(vdir))
        async with app.run_test(size=(128, 38)) as pilot:
            await pilot.pause(0.1)
            app.open_note("con_old_topic")
            await pilot.pause(0.05)

            # Open via SettingsModal
            app.action_open_settings()
            await pilot.pause(0.05)
            assert isinstance(app.screen, SettingsModal)
            await pilot.click("#btn-settings-refactor")
            await pilot.pause(0.1)
            assert isinstance(app.screen, RefactorModal)

            modal = app.screen
            assert modal.query_one("#btn-ref-apply", Button).disabled is True
            modal.query_one("#ref-rename-target", Input).value = "con_ui_renamed"
            await pilot.click("#btn-ref-preview")
            await pilot.pause(0.05)

            diff_text = str(modal.query_one("#refactor-diff-view", Static).render())
            assert "con_ui_renamed" in diff_text
            assert modal.query_one("#btn-ref-apply", Button).disabled is False

            await pilot.click("#btn-ref-apply")
            await pilot.pause(0.1)
            assert len(app.screen_stack) == 1
            assert app.current == "con_ui_renamed"
            assert "con_ui_renamed" in app.vault.notes
            assert not (vdir / "concept" / "con_old_topic.md").exists()

            # Undo directly via VaultApp action
            app.action_undo_refactor()
            await pilot.pause(0.1)
            assert app.current == "con_old_topic"
            assert "con_old_topic" in app.vault.notes
