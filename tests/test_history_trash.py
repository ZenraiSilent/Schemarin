"""Tests for schemarin.history (note snapshots, rollback, unified diff, and vault recycle bin)."""

from __future__ import annotations

from pathlib import Path
import sys
import time

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from schemarin.history import (
    MAX_REVISIONS_PER_NOTE,
    compute_unified_diff,
    empty_trash,
    ensure_baseline_revision,
    get_revision,
    list_revisions,
    list_trash,
    move_note_to_trash,
    purge_trash_item,
    restore_trash_item,
    rollback_note_revision,
    snapshot_note,
    trash_count,
)
from schemarin.model import STAGING, Claim, Link, Vault, demo_vault, load_vault, render_note_markdown


def _write_sample_note(path: Path, nid: str, title: str, ntype: str = "concept", gov: str = "confirmed", body: str = "Initial body.\n") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = (
        "---\n"
        f"id: {nid}\n"
        f"title: {title}\n"
        f"type: {ntype}\n"
        f"governance: {gov}\n"
        "tags: [alpha]\n"
        "---\n\n"
        f"{body}"
    )
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def sample_vault_dir(tmp_path: Path) -> Path:
    _write_sample_note(
        tmp_path / "concepts" / "con_alpha.md",
        "con_alpha",
        "Alpha Concept",
        body="Links to [[con_beta]].\n",
    )
    _write_sample_note(
        tmp_path / "concepts" / "con_beta.md",
        "con_beta",
        "Beta Concept",
        body="Secondary note.\n",
    )
    _write_sample_note(
        tmp_path / STAGING / "con_stage.md",
        "con_stage",
        "Staged Concept",
        gov="staging",
        body="Staging content.\n",
    )
    return tmp_path


class TestRenderAndVaultMutation:
    def test_render_note_markdown_reflects_in_memory_edits_over_disk(self, sample_vault_dir: Path):
        vault = load_vault(sample_vault_dir)
        note = vault.notes["con_alpha"]
        note.type = "procedure"
        note.tags.add("urgent")
        note.claims.append(Claim(id="c1", text="Rendered claim", status="active", confidence=0.88))

        rendered = render_note_markdown(note)
        assert "type: procedure" in rendered
        assert "urgent" in rendered
        assert "Rendered claim" in rendered
        # Original disk file must not be mutated by render_note_markdown
        disk_text = (sample_vault_dir / note.file).read_text(encoding="utf-8")
        assert "type: concept" in disk_text
        assert "Rendered claim" not in disk_text

    def test_remove_note_updates_graph_and_search(self, sample_vault_dir: Path):
        vault = load_vault(sample_vault_dir)
        assert "con_alpha" in vault.notes
        assert ("con_alpha", "con_beta") in vault.edges

        removed = vault.remove_note("con_alpha")
        assert removed is not None
        assert "con_alpha" not in vault.notes
        assert ("con_alpha", "con_beta") not in vault.edges
        assert all(r.note.id != "con_alpha" for r in vault.search("Alpha"))


class TestRevisionHistoryAndRollback:
    def test_snapshot_dedup_order_and_cap_on_disk(self, sample_vault_dir: Path):
        vault = load_vault(sample_vault_dir)
        note = vault.notes["con_alpha"]

        r1 = snapshot_note(vault, note, reason="baseline")
        r1_dup = snapshot_note(vault, note, reason="duplicate")
        assert r1 is not None and r1_dup is not None
        assert r1.rev_id == r1_dup.rev_id
        assert len(list_revisions(vault, note.id)) == 1

        # Distinct revisions accumulate up to MAX_REVISIONS_PER_NOTE
        for idx in range(MAX_REVISIONS_PER_NOTE + 5):
            content = render_note_markdown(note) + f"\nLine {idx}\n"
            snapshot_note(vault, note, reason=f"edit_{idx}", content_override=content)

        revs = list_revisions(vault, note.id)
        assert len(revs) == MAX_REVISIONS_PER_NOTE
        # Newest-first ordering
        assert revs[0].reason == f"edit_{MAX_REVISIONS_PER_NOTE + 4}"

        # load_vault must ignore .schemarin/history files
        reloaded = load_vault(sample_vault_dir)
        assert set(reloaded.notes.keys()) == {"con_alpha", "con_beta", "con_stage"}

    def test_rollback_snapshots_current_state_and_restores_disk(self, sample_vault_dir: Path):
        vault = load_vault(sample_vault_dir)
        note = vault.notes["con_alpha"]
        orig_md = (sample_vault_dir / note.file).read_text(encoding="utf-8")
        r1 = ensure_baseline_revision(vault, note)[0]

        # Modify note on disk and in vault
        modified_md = orig_md.replace("Alpha Concept", "Mutated Concept").replace("Links to [[con_beta]].", "Changed body.")
        (sample_vault_dir / note.file).write_text(modified_md, encoding="utf-8")
        vault = load_vault(sample_vault_dir)
        assert vault.notes["con_alpha"].title == "Mutated Concept"

        # Rollback to r1 should preserve Mutated state in a pre_rollback snapshot first!
        restored = rollback_note_revision(vault, vault.notes["con_alpha"], r1.rev_id)
        assert restored.title == "Alpha Concept"
        assert "Links to [[con_beta]]." in (sample_vault_dir / restored.file).read_text(encoding="utf-8")
        assert vault.notes["con_alpha"].title == "Alpha Concept"

        revs = list_revisions(vault, "con_alpha")
        assert any(r.reason == f"pre_rollback_{r1.rev_id}" for r in revs)
        assert get_revision(vault, "con_alpha", r1.rev_id) is not None

        with pytest.raises(FileNotFoundError):
            rollback_note_revision(vault, restored, "rev_999")

    def test_history_and_rollback_on_demo_vault(self):
        dv = demo_vault()
        nid = next(iter(dv.notes))
        note = dv.notes[nid]
        orig_title = note.title
        base_revs = ensure_baseline_revision(dv, note)
        assert len(base_revs) == 1

        snapshot_note(dv, note, reason="pre_ai", content_override=render_note_markdown(note).replace(orig_title, "Temp Title"))
        note.title = "Even Newer Title"
        dv.update_note(note)

        restored = rollback_note_revision(dv, dv.notes[nid], base_revs[0].rev_id)
        assert restored.title == orig_title
        assert len(list_revisions(dv, nid)) >= 2


class TestUnifiedDiff:
    def test_compute_unified_diff_counts_and_identical(self):
        rows_same, add_0, del_0 = compute_unified_diff("hello\nworld", "hello\nworld")
        assert add_0 == 0 and del_0 == 0
        assert rows_same == [("meta", "(No differences)")]

        rows, added, removed = compute_unified_diff("a\nb\nc\n", "a\nx\nc\ny\n")
        assert added == 2
        assert removed == 1
        kinds = {k for k, _ in rows}
        assert {"meta", "hunk", "add", "del", "ctx"}.issubset(kinds)


class TestRecycleBin:
    def test_soft_delete_and_restore_disk_and_collision(self, sample_vault_dir: Path):
        vault = load_vault(sample_vault_dir)
        note = vault.notes["con_alpha"]
        orig_path = sample_vault_dir / note.file
        assert orig_path.exists()

        item = move_note_to_trash(vault, note, reason="deleted")
        assert not orig_path.exists()
        assert "con_alpha" not in vault.notes
        assert trash_count(vault) == 1

        # Deleted item must not reappear when reloading vault
        assert "con_alpha" not in load_vault(sample_vault_dir).notes

        # Create colliding file at original path, then restore -> non-colliding _restored.md
        _write_sample_note(orig_path, "con_alpha", "Replacement Alpha")
        restored = restore_trash_item(vault, item.trash_id)
        assert restored.id == "con_alpha_restored"
        assert (sample_vault_dir / "concepts" / "con_alpha_restored.md").exists()
        assert trash_count(vault) == 0

    def test_legacy_rejected_staging_restore_and_purge(self, sample_vault_dir: Path):
        vault = load_vault(sample_vault_dir)
        stage_note = vault.notes["con_stage"]
        stage_path = sample_vault_dir / stage_note.file

        # Simulate legacy action_reject_staging write into .schemarin/trash/<name>.md
        rejected_text = stage_path.read_text(encoding="utf-8").replace("governance: staging", "governance: rejected")
        stage_path.write_text(rejected_text, encoding="utf-8")
        stage_note.governance = "rejected"
        vault.update_note(stage_note)
        tdir = sample_vault_dir / ".schemarin" / "trash"
        tdir.mkdir(parents=True, exist_ok=True)
        (tdir / stage_path.name).write_text(rejected_text, encoding="utf-8")

        items = list_trash(vault)
        assert len(items) == 1
        assert items[0].is_legacy is True
        assert items[0].status == "rejected"

        # Restore legacy rejected staging copy -> flips governance back to staging and removes trash copy
        restored = restore_trash_item(vault, items[0].trash_id)
        assert restored.governance == "staging"
        assert "governance: staging" in stage_path.read_text(encoding="utf-8")
        assert list_trash(vault) == []

    def test_purge_and_empty_trash(self, sample_vault_dir: Path):
        vault = load_vault(sample_vault_dir)
        it1 = move_note_to_trash(vault, vault.notes["con_alpha"], reason="deleted")
        time.sleep(0.01)
        it2 = move_note_to_trash(vault, vault.notes["con_beta"], reason="deleted")
        assert trash_count(vault) == 2

        assert purge_trash_item(vault, it1.trash_id) is True
        assert purge_trash_item(vault, it1.trash_id) is False
        assert [x.trash_id for x in list_trash(vault)] == [it2.trash_id]

        removed_cnt = empty_trash(vault)
        assert removed_cnt == 1
        assert trash_count(vault) == 0

    def test_trash_works_on_demo_vault(self):
        dv = demo_vault()
        initial_n = len(dv.notes)
        nid = next(iter(dv.notes))
        item = move_note_to_trash(dv, dv.notes[nid], reason="deleted")
        assert len(dv.notes) == initial_n - 1
        assert trash_count(dv) == 1

        restored = restore_trash_item(dv, item.trash_id)
        assert restored.id in dv.notes
        assert len(dv.notes) == initial_n
        assert trash_count(dv) == 0
