import asyncio
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import LocalGraphView, NewNoteModal, VaultApp, VaultCommands
from graph import _load_layout_cache, _save_layout_cache, make_layout
from model import STAGING, TYPES, dump_note_markdown, load_vault, parse_note_content


import pytest

@pytest.mark.asyncio
async def test_all_four_tracks():
    print("--- Starting 4 Tracks Test Suite ---")
    temp_dir = Path(tempfile.mkdtemp())
    try:
        # Prepare a mock disk vault
        claim_dir = temp_dir / "claim"
        claim_dir.mkdir(parents=True)
        staging_dir = temp_dir / "staging"
        staging_dir.mkdir(parents=True)

        note1 = claim_dir / "clm_ai.md"
        note1.write_text(
            "---\nid: clm_ai\ntitle: \"Artificial Intelligence Foundations\"\ntype: claim\ntags: [ai, ml]\nconfidence: 0.95\ngovernance: active\n---\n# Artificial Intelligence Foundations\nKey concepts about [[clm_neural]].\n",
            encoding="utf-8",
        )

        note2 = claim_dir / "clm_neural.md"
        note2.write_text(
            "---\nid: clm_neural\ntitle: \"Neural Networks\"\ntype: claim\ntags: [ai, neural]\nconfidence: 0.90\ngovernance: active\n---\n# Neural Networks\nFoundation of deep learning.\n",
            encoding="utf-8",
        )

        note3 = staging_dir / "clm_candidate.md"
        note3.write_text(
            "---\nid: clm_candidate\ntitle: \"Candidate In Staging\"\ntype: claim\ntags: [draft]\nconfidence: 0.50\ngovernance: staging\n---\n# Candidate In Staging\nAwaiting review.\n",
            encoding="utf-8",
        )

        note4 = staging_dir / "clm_candidate2.md"
        note4.write_text(
            "---\nid: clm_candidate2\ntitle: \"Candidate 2 In Staging\"\ntype: claim\ntags: [draft]\nconfidence: 0.50\ngovernance: staging\n---\n# Candidate 2\nAwaiting review.\n",
            encoding="utf-8",
        )

        vault = load_vault(temp_dir)
        assert len(vault.notes) == 4
        app = VaultApp(vault)

        # ── Track 1: Command Palette ──
        cmd_provider = VaultCommands(app)
        discover_hits = [h async for h in cmd_provider.discover()]
        assert len(discover_hits) > 0, "discover_hits should not be empty"
        print(f"Track 1: discover yielded {len(discover_hits)} hits")

        search_hits = [h async for h in cmd_provider.search("neural")]
        assert any("Neural Networks" in str(h.match_display) for h in search_hits), "Should match neural note"
        print("Track 1: search note hit verified")

        action_hits = [h async for h in cmd_provider.search("theme")]
        assert any("Toggle Theme" in str(h.match_display) for h in action_hits), "Should match action"
        print("Track 1: search action hit verified")

        # ── Track 4: Layout Cache ──
        pos = {"clm_ai": (10.0, 20.0), "clm_neural": (-15.0, 35.0), "clm_candidate": (0.0, 0.0), "clm_candidate2": (5.0, 5.0)}
        _save_layout_cache(vault, pos)
        loaded_pos = _load_layout_cache(vault)
        assert loaded_pos is not None and len(loaded_pos) == 4
        layout = make_layout(vault.notes, vault.edges, vault.weights, init=loaded_pos)
        assert layout.temp < 2.0, f"Expected fast settle, got temp {layout.temp}"
        print("Track 4: Layout cache save/load and fast-settle verified")

        # ── Track 2: Authoring & Governance ──
        async with app.run_test(size=(120, 32)) as pilot:
            # Test Zen Mode (Track 3)
            tree = app.query_one("#file-tree")
            side = app.query_one("#note-side")
            assert tree.display is True and side.display is True
            app.action_toggle_left_sidebar()
            assert tree.display is False
            app.action_toggle_left_sidebar()
            assert tree.display is True
            app.action_toggle_right_sidebar()
            assert side.display is False
            app.action_toggle_right_sidebar()
            assert side.display is True
            print("Track 3: Zen mode toggles verified")

            # Test right sidebar links & connections pairing (Track 3)
            app.open_note("clm_ai")
            await pilot.pause()
            assert app.query_one("#note-links").parent is side
            assert app.query_one("#note-back").parent is side
            assert len(app.query(LocalGraphView)) == 0
            print("Track 3: Right sidebar Graph links & Backlinks pairing verified")

            # Test Staging Review (Track 2)
            app.open_note("clm_candidate")
            await pilot.pause()
            st_note = app.vault.notes["clm_candidate"]
            assert st_note.group == STAGING
            # Approve staging
            print("Before approve:", list(temp_dir.rglob("*.md")))
            app.action_approve_staging()
            await pilot.pause()
            print("After approve:", list(temp_dir.rglob("*.md")))
            promoted_note = app.vault.notes["clm_candidate"]
            assert promoted_note.governance == "approved"
            assert promoted_note.group == "claim"
            assert (temp_dir / "claim" / "clm_candidate.md").exists()
            assert not (temp_dir / "staging" / "clm_candidate.md").exists()
            print("Track 2: Staging note approval & disk move verified")

            # Test NewNoteModal submission and note creation (Track 2)
            modal = NewNoteModal()
            # Test slug generation
            modal_submits = []
            # Mock dismiss to capture
            modal.dismiss = lambda res: modal_submits.append(res)
            # Mount modal to test DOM
            app.push_screen(modal)
            await pilot.pause()
            modal.query_one("#modal-title").value = "Knowledge Distillation"
            modal.query_one("#modal-tags").value = "ai, dl"
            modal._submit()
            await pilot.pause()
            assert len(modal_submits) == 1
            res = modal_submits[0]
            assert res["title"] == "Knowledge Distillation"
            assert res["id"] == "not_knowledge_distillation"
            assert "ai" in res["tags"] and "dl" in res["tags"]
            print("Track 2: NewNoteModal submit & slug auto-generation verified")

            # Test Reject Staging
            app.open_note("clm_candidate2")
            await pilot.pause()
            app.action_reject_staging()
            await pilot.pause()
            rejected_note = app.vault.notes["clm_candidate2"]
            assert rejected_note.governance == "rejected"
            print("Track 2: Staging rejection verified")

            # Test Auto-reload watcher (Track 2)
            # Create a new note file externally on disk
            ext_note = temp_dir / "claim" / "clm_external.md"
            ext_note.write_text(
                "---\nid: clm_external\ntitle: \"External Note\"\ntype: claim\ntags: [ext]\nconfidence: 0.8\n---\n# External Note\n",
                encoding="utf-8",
            )
            # Trigger check
            app._check_vault_auto_reload()
            await pilot.pause()
            assert "clm_external" in app.vault.notes, "Vault should auto-reload external note"
            print("Track 2: Background file auto-reload verified")

        print("=== ALL 4 TRACKS VERIFIED SUCCESSFULLY! ===")
    finally:
        shutil.rmtree(temp_dir)


if __name__ == "__main__":
    asyncio.run(test_all_four_tracks())
