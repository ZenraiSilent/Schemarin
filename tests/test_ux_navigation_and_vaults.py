"""Tests for Phase 17 UX Overhaul:
1. Basic-key-only invariant & zero prohibited emojis
2. 2D spatial arrow & Tab navigation with zero focus traps across screens and modals
3. Vault Profiles, Interactive Guide Sandbox, Templates, and live switch_vault
4. Staging Review Queue (Prev/Next/Approve/Reject auto-advance + Undo reachability)
5. SillyTavern-inspired AI Connection Settings (fetch_provider_models & Advanced Settings)
"""

from __future__ import annotations

import io
import json
from pathlib import Path
import sys
import unittest.mock
import urllib.error

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import schemarin.ai as ai
import schemarin.app as app_mod
from schemarin.app import (
    AIAssistantModal,
    AIProfileBadge,
    AIProfileModal,
    ConfirmActionModal,
    HelpModal,
    LocalGraphView,
    NewNoteModal,
    PipelineBar,
    RecycleBinModal,
    SettingsModal,
    VaultApp,
    VaultProfileModal,
    _ActionChip,
)
from schemarin.graph import GraphView
from schemarin.model import (
    STAGING,
    VAULT_TEMPLATES,
    create_vault_from_template,
    delete_vault_profile,
    demo_vault,
    ensure_guide_vault,
    load_vault,
    load_vault_profiles_store,
    reset_guide_vault,
)


ALLOWED_BASIC_KEYS = {"escape", "enter", "space", "up", "down", "left", "right", "tab", "shift+tab"}


def _write_note(path: Path, nid: str, title: str, ntype: str = "concept", gov: str = "confirmed", body: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"---\nid: {nid}\ntitle: \"{title}\"\ntype: {ntype}\ngovernance: {gov}\ntags: [ux]\n---\n\n{body}\n",
        encoding="utf-8",
    )


def _isolate_profiles(tmp_path: Path, monkeypatch) -> tuple[Path, Path, Path]:
    home_dir = tmp_path / "home" / ".schemarin"
    ai_json = home_dir / "ai_profiles.json"
    vaults_json = home_dir / "vaults.json"
    guide_dir = home_dir / "guide_vault"
    diary_dir = home_dir / "diary_vault"
    monkeypatch.setattr(ai, "DEFAULT_PROFILES_PATH", ai_json)
    monkeypatch.setenv("SCHEMARIN_PROFILES_PATH", str(ai_json))
    monkeypatch.setenv("SCHEMARIN_VAULTS_PATH", str(vaults_json))
    monkeypatch.setenv("SCHEMARIN_GUIDE_VAULT_PATH", str(guide_dir))
    monkeypatch.setenv("SCHEMARIN_DIARY_VAULT_PATH", str(diary_dir))
    return ai_json, vaults_json, guide_dir


class TestBasicKeyOnlyAndCleanUI:
    def test_only_basic_bindings_on_app_graph_and_modals(self):
        targets = [
            VaultApp,
            GraphView,
            HelpModal,
            NewNoteModal,
            AIProfileModal,
            VaultProfileModal,
            ConfirmActionModal,
            RecycleBinModal,
            AIAssistantModal,
        ]
        for cls in targets:
            for binding in getattr(cls, "BINDINGS", []):
                keys_raw = binding.key if hasattr(binding, "key") else binding[0]
                for token in keys_raw.split(","):
                    tok = token.strip().lower()
                    assert tok in ALLOWED_BASIC_KEYS, f"Disallowed non-basic binding {tok!r} on {cls.__name__}"

    def test_zero_prohibited_emojis_in_core_modules(self):
        forbidden = set("↻⚙✓✎💬✖🗑⚡✔✗↩⚠")
        for rel in ("schemarin/app.py", "schemarin/modals.py", "schemarin/graph.py", "schemarin/monkey_patches.py", "schemarin/model.py", "schemarin/text_utils.py"):
            content = (REPO_ROOT / rel).read_text(encoding="utf-8")
            found = forbidden.intersection(content)
            assert not found, f"Found prohibited emojis {found} in {rel}"

    @pytest.mark.asyncio
    async def test_legacy_letter_shortcuts_do_not_fire(self, tmp_path: Path, monkeypatch):
        _isolate_profiles(tmp_path, monkeypatch)
        app = VaultApp(demo_vault())
        async with app.run_test(size=(120, 32)) as pilot:
            await pilot.pause()
            app.query_one("#recent").focus()
            await pilot.pause()
            start_page = app.page
            for key in ("n", "e", "q", "a", "T", "H", "p", "u", "d", "1", "2", "3", "4", "question_mark", "slash"):
                await pilot.press(key)
                await pilot.pause()
                assert app.is_running is True
                assert app.page == start_page
                assert app.editing_note is False
                assert len(app.screen_stack) == 1


class TestSpatial2DNavigation:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("size", [(120, 32), (80, 24)])
    async def test_topbar_home_notes_graph_index_and_modals_navigation(self, tmp_path: Path, monkeypatch, size: tuple[int, int]):
        _isolate_profiles(tmp_path, monkeypatch)
        guide_dir = ensure_guide_vault()
        v = load_vault(guide_dir)
        app = VaultApp(v)

        async with app.run_test(size=size) as pilot:
            await pilot.pause()

            # Topbar left -> right across Vault switcher & tabs -> Trash
            app.query_one("#topbar-vault").focus()
            await pilot.pause()
            assert app.focused and app.focused.id == "topbar-vault"
            await pilot.press("right")
            await pilot.pause()
            assert app.focused and app.focused.id == "tab-home"
            await pilot.press("right")
            await pilot.pause()
            assert app.focused and app.focused.id == "tab-notes"
            await pilot.press("enter")
            await pilot.pause()
            assert app.page == "notes"

            # Notes screen: Arrow keys stay confined inside FileTree zone; Tab moves to Main Content
            tree = app.query_one("#file-tree")
            tree.focus()
            await pilot.pause()
            await pilot.press("right")
            await pilot.pause()
            entry_left = app._find_zone_entry(app.focused)
            assert entry_left is not None and entry_left[1] == "notes:left"
            await pilot.press("tab")
            await pilot.pause()
            assert app.focused is not tree
            entry = app._find_zone_entry(app.focused)
            assert entry is not None and entry[1] == "notes:main"

            app.query_one("#btn-note-edit").focus()
            await pilot.pause()
            await pilot.press("right")
            await pilot.pause()
            assert app.focused and app.focused.id == "btn-note-ext-edit"
            await pilot.press("right")
            await pilot.pause()
            assert app.focused and app.focused.id == "btn-note-pin"

            # Note Editor TextArea escapes cleanly via Tab (`tab_behavior == "focus"`)
            ed = app.query_one("#note-editor")
            assert ed.tab_behavior == "focus"
            app.action_edit()
            await pilot.pause()
            assert app.focused is ed
            await pilot.press("tab")
            await pilot.pause()
            assert app.focused is not ed
            app.action_cancel_edit()
            await pilot.pause()

            # Footer chips focusable & navigable via Left/Right (Vaults moved to Topbar only)
            app.query_one("#footer-btn-new").focus()
            await pilot.pause()
            await pilot.press("right")
            await pilot.pause()
            assert app.focused and app.focused.id == "footer-btn-reload"

            # Graph screen: Arrow keys navigate GraphView nodes without trapping Tab escape
            app.action_page("graph")
            await pilot.pause(0.1)
            gv = app.query_one("#graph-view", GraphView)
            gv.focus()
            await pilot.pause()
            await pilot.press("right")
            await pilot.pause()
            await pilot.press("tab")
            await pilot.pause()
            assert app.focused is not gv

            # Index screen: Index tabs arrow right, Enter activates tab, Down enters DataTable, Tab/Right escapes
            app.action_page("tags")
            await pilot.pause(0.05)
            app.query_one("#idx-tab-tags").focus()
            await pilot.pause()
            await pilot.press("right")
            await pilot.pause()
            assert app.focused and app.focused.id == "idx-tab-types"
            await pilot.press("enter")
            await pilot.pause()
            assert app.index_tab == "types"
            await pilot.press("down")
            await pilot.pause()
            assert app.focused and app.focused.id in ("tag-table", "index-detail")
            if app.focused.id == "tag-table":
                await pilot.press("tab")
                await pilot.pause()
                assert app.focused and app.focused.id != "tag-table"

            # NewNoteModal VaultSelect escapes with Up/Down without opening overlay
            app.action_new_note()
            await pilot.pause()
            modal = app.screen
            assert isinstance(modal, NewNoteModal)
            sel = modal.query_one("#modal-type")
            sel.focus()
            await pilot.pause()
            await pilot.press("down")
            await pilot.pause()
            assert modal.focused is not sel
            await pilot.press("escape")
            await pilot.pause()
            assert len(app.screen_stack) == 1

            # HelpModal opens cleanly and closes on Escape
            app.query_one("#footer-btn-help").focus()
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, HelpModal)
            await pilot.press("escape")
            await pilot.pause()
            assert len(app.screen_stack) == 1

    @pytest.mark.asyncio
    async def test_zone_tab_pipeline_layout_settings_and_contrast(self, tmp_path: Path, monkeypatch):
        _isolate_profiles(tmp_path, monkeypatch)
        guide_dir = ensure_guide_vault()
        v = load_vault(guide_dir)
        app = VaultApp(v)

        async with app.run_test(size=(128, 38)) as pilot:
            await pilot.pause(0.1)

            # 1. Footer Settings rightmost, Theme removed from footer, bold #000000 contrast on focused chips
            assert len(app.query("#footer-btn-theme")) == 0
            right_ids = [c.id for c in app.query_one("#footer-right").children if c.id]
            assert right_ids[-1] == "footer-btn-settings"

            settings_btn = app.query_one("#footer-btn-settings", _ActionChip)
            settings_btn.focus()
            await pilot.pause()
            rt_btn = settings_btn.render()
            btn_styles = f"{getattr(rt_btn, 'style', '')} " + " ".join(str(sp.style) for sp in getattr(rt_btn, "spans", ()))
            assert "bold" in btn_styles and "7CE0C3" in btn_styles.upper()
            assert settings_btn.styles.background.hex.upper() == "#252A35"

            badge = app.query_one("#footer-ai-badge", AIProfileBadge)
            badge.focus()
            await pilot.pause()
            rt_badge = badge.render()
            badge_styles = f"{getattr(rt_badge, 'style', '')} " + " ".join(str(sp.style) for sp in getattr(rt_badge, "spans", ()))
            assert "bold" in badge_styles and "7CE0C3" in badge_styles.upper()
            assert badge.styles.background.hex.upper() == "#252A35"

            # 2. Zone-scoped Tab / Shift+Tab cycle on Home & intra-zone Pipeline + Attention
            app.query_one("#topbar-vault").focus()
            await pilot.pause()
            assert app._find_zone_entry(app.focused)[1] == "topbar"
            await pilot.press("tab")
            await pilot.pause()
            assert app._find_zone_entry(app.focused)[1] == "home"
            await pilot.press("tab")
            await pilot.pause()
            assert app._find_zone_entry(app.focused)[1] == "footer"
            await pilot.press("tab")
            await pilot.pause()
            assert app._find_zone_entry(app.focused)[1] == "topbar"
            await pilot.press("shift+tab")
            await pilot.pause()
            assert app._find_zone_entry(app.focused)[1] == "footer"

            pipe = app.query_one("#home-pipeline", PipelineBar)
            pipe.focus()
            await pilot.pause()
            assert pipe.selected_stage == "staging"
            await pilot.press("down")
            await pilot.pause()
            assert pipe.selected_stage == "candidate"
            await pilot.press("right")
            await pilot.pause()
            assert app.focused and app.focused.id == "home-attention"
            await pilot.press("down")
            await pilot.pause()
            assert app._find_zone_entry(app.focused)[1] == "home"

            pipe.focus()
            pipe.selected_stage = "staging"
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause(0.1)
            assert app.page == "notes"

            # 3. Notes layout: #note-meta, #note-links, #note-back inside #note-side, no LocalGraphView, stable #note-actions-bar
            note_side = app.query_one("#note-side")
            note_meta = app.query_one("#note-meta")
            assert note_meta.parent is note_side
            assert app.query_one("#note-links").parent is note_side
            assert app.query_one("#note-back").parent is note_side
            assert len(app.query(LocalGraphView)) == 0
            assert len(app.query("#note-main #note-meta")) == 0
            assert app.query_one("#btn-note-ext-edit").parent.id == "note-actions-bar"

            app.open_note("not_welcome_guide")
            await pilot.pause()
            bar_y1 = app.query_one("#note-actions-bar").region.y
            app.open_note("con_epistemic_claims")
            await pilot.pause()
            bar_y2 = app.query_one("#note-actions-bar").region.y
            assert bar_y1 == bar_y2

            # Zone cycle across Topbar -> Files -> Main -> Info -> Footer
            app.query_one("#tab-notes").focus()
            await pilot.pause()
            expected_zones = ["notes:left", "notes:main", "notes:right", "footer", "topbar"]
            for zname in expected_zones:
                await pilot.press("tab")
                await pilot.pause()
                entry = app._find_zone_entry(app.focused)
                assert entry is not None and entry[1] == zname

            # Arrow keys inside notes:right stay strictly inside notes:right
            app.query_one("#note-back").focus()
            await pilot.pause()
            for k in ("left", "right", "up", "down"):
                await pilot.press(k)
                await pilot.pause()
                entry = app._find_zone_entry(app.focused)
                assert entry is not None and entry[1] == "notes:right"

            # 4. Edit Note: #editor-actions-bar below #note-editor + Open External enabled in both modes
            assert app.check_action("external_edit", ()) is True
            app.action_edit()
            await pilot.pause(0.1)
            assert app.check_action("external_edit", ()) is True
            ed = app.query_one("#note-editor")
            ebar = app.query_one("#editor-actions-bar")
            assert ebar.display is True
            assert ebar.region.y >= ed.region.bottom
            assert app.query_one("#btn-editor-save").parent is ebar
            assert app.query_one("#btn-editor-cancel").parent is ebar
            assert app.query_one("#btn-editor-ext-edit").parent is ebar
            assert app.query_one("#sec-claims").display is False
            assert app.query_one("#note-claims").display is False
            assert app.query_one("#sec-links").display is True
            assert app.query_one("#note-links").display is True

            from rich.console import Console
            meta_buf = io.StringIO()
            Console(file=meta_buf, width=80, color_system=None).print(app.query_one("#note-meta").content)
            meta_plain = meta_buf.getvalue()
            assert "EDITING" not in meta_plain
            assert "File" not in meta_plain
            assert "Save / Cancel / External below editor" not in meta_plain
            assert app.current and app.current in meta_plain

            sec_body = app.query_one("#sec-body")
            ebadge = app.query_one("#note-editing-badge")
            assert sec_body.display is True
            assert app.vault.notes[app.current].file in str(sec_body.render())
            assert ebadge.display is True
            assert "EDITING" in str(ebadge.render())
            assert ebadge.region.x < sec_body.region.x

            ed.focus()
            last_row = max(0, ed.document.line_count - 1)
            ed.cursor_location = (last_row, 0)
            await pilot.pause()
            await pilot.press("down")
            await pilot.pause()
            assert app.focused is not ed
            assert app._find_zone_entry(app.focused)[1] == "notes:main"
            app.action_cancel_edit()
            await pilot.pause()

            # 5. Graph Filter Sidebar down-arrow confinement & Tab to GraphView
            app.action_page("graph")
            await pilot.pause(0.1)
            app.query_one("#graph-search").focus()
            await pilot.pause()
            for _ in range(6):
                await pilot.press("down")
                await pilot.pause()
                assert app._find_zone_entry(app.focused)[1] == "graph:left"
            await pilot.press("tab")
            await pilot.pause()
            assert app._find_zone_entry(app.focused)[1] == "graph:main"

            # 6. Index 5-step Tab cycle (Topbar -> Tabs -> Table -> Detail -> Footer) & Cross-Zone Arrows
            app.action_page("tags")
            await pilot.pause(0.1)
            app.query_one("#topbar-vault").focus()
            await pilot.pause()
            await pilot.press("tab")
            await pilot.pause()
            assert app._find_zone_entry(app.focused)[1] == "index:tabs"
            assert app.focused and app.focused.id == "idx-tab-tags"

            await pilot.press("down")
            await pilot.pause()
            assert app._find_zone_entry(app.focused)[1] == "index:table"
            assert app.focused and app.focused.id == "tag-table"

            await pilot.press("up")
            await pilot.pause()
            assert app._find_zone_entry(app.focused)[1] == "index:tabs"

            await pilot.press("tab")
            await pilot.pause()
            assert app._find_zone_entry(app.focused)[1] == "index:table"
            assert app.focused and app.focused.id == "tag-table"

            await pilot.press("tab")
            await pilot.pause()
            assert app._find_zone_entry(app.focused)[1] == "index:detail"
            detail = app.query_one("#index-detail")
            assert app.focused is detail

            await pilot.press("down")
            await pilot.pause()
            assert app._find_zone_entry(app.focused)[1] == "index:detail"

            await pilot.press("left")
            await pilot.pause()
            assert app._find_zone_entry(app.focused)[1] == "index:table"
            assert app.focused and app.focused.id == "tag-table"

            await pilot.press("right")
            await pilot.pause()
            assert app._find_zone_entry(app.focused)[1] == "index:detail"
            assert app.focused is detail

            await pilot.press("tab")
            await pilot.pause()
            assert app._find_zone_entry(app.focused)[1] == "footer"

            # 7. SettingsModal opened from Footer & Theme toggle inside SettingsModal
            app.query_one("#footer-btn-settings").focus()
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause(0.1)
            assert isinstance(app.screen, SettingsModal)
            start_theme = app.theme
            await pilot.press("enter")
            await pilot.pause(0.05)
            assert app.theme != start_theme
            await pilot.press("enter")
            await pilot.pause(0.05)
            assert app.theme == start_theme
            await pilot.press("escape")
            await pilot.pause()
            assert len(app.screen_stack) == 1

        # 8. Responsive PipelineBar fits single-line at 80x24
        narrow_app = VaultApp(load_vault(guide_dir))
        async with narrow_app.run_test(size=(80, 24)) as narrow_pilot:
            await narrow_pilot.pause(0.1)
            pb = narrow_app.query_one("#home-pipeline", PipelineBar)
            pipe_text = pb.render().plain.splitlines()
            assert len(pipe_text) == 1
            assert len(pipe_text[0]) <= 76
            assert pb.region.height == 1


class TestVaultProfilesAndTemplates:
    def test_guide_sandbox_templates_and_reset_protection(self, tmp_path: Path, monkeypatch):
        _, vaults_json, guide_dir = _isolate_profiles(tmp_path, monkeypatch)

        resolved_dir = ensure_guide_vault(guide_dir=guide_dir, vaults_path=vaults_json)
        guide_v = load_vault(resolved_dir)
        assert len(guide_v.notes) == 15
        for expected_id in ("not_welcome_guide", "con_epistemic_claims", "ent_schemarin_ai", "clm_staging_hypothesis", "prc_daily_triage"):
            assert expected_id in guide_v.notes

        # Guide profile cannot be deleted
        assert delete_vault_profile("guide", vaults_path=vaults_json) is False
        _, vaults_map = load_vault_profiles_store(vaults_path=vaults_json)
        assert "guide" in vaults_map

        # Corrupt and delete one guide note on disk -> Reset Guide Sandbox restores cleanly
        welcome_path = resolved_dir / "note" / "not_welcome_guide.md"
        welcome_path.write_text("# corrupted", encoding="utf-8")
        (resolved_dir / "entity" / "ent_schemarin_ai.md").unlink()

        restored_v = reset_guide_vault(guide_dir=guide_dir, vaults_path=vaults_json)
        assert len(restored_v.notes) == 15
        assert "Schemarin" in welcome_path.read_text(encoding="utf-8")
        assert (resolved_dir / "entity" / "ent_schemarin_ai.md").exists()

        # Templates: guide (15), diary (15), starter (3) & empty (0)
        assert set(VAULT_TEMPLATES.keys()) == {"guide", "diary", "starter", "empty"}
        starter_v = create_vault_from_template(tmp_path / "starter_v", "starter")
        assert len(starter_v.notes) == 3
        empty_v = create_vault_from_template(tmp_path / "empty_v", "empty")
        assert len(empty_v.notes) == 0

    @pytest.mark.asyncio
    async def test_vault_profile_modal_create_and_live_switch(self, tmp_path: Path, monkeypatch):
        _, vaults_json, guide_dir = _isolate_profiles(tmp_path, monkeypatch)
        ensure_guide_vault(guide_dir=guide_dir, vaults_path=vaults_json)
        app = VaultApp(load_vault(guide_dir))

        async with app.run_test(size=(120, 32)) as pilot:
            await pilot.pause()
            assert "Guide" in str(app.query_one("#topbar-vault").render())

            await pilot.click("#topbar-vault")
            await pilot.pause()
            modal = app.screen
            assert isinstance(modal, VaultProfileModal)

            # Create new Starter vault profile and switch live
            await pilot.click("#btn-vault-new")
            await pilot.pause()
            custom_dir = tmp_path / "alpha_vault"
            modal.query_one("#vault-name").value = "Project Alpha"
            modal.query_one("#vault-dir").value = str(custom_dir)
            modal.query_one("#vault-template").value = "starter"
            await pilot.click("#btn-vault-save")
            await pilot.pause(0.15)

            assert len(app.screen_stack) == 1
            assert app.vault.root and app.vault.root.resolve() == custom_dir.resolve()
            assert len(app.vault.notes) == 3
            assert "Project Alpha" in str(app.query_one("#topbar-vault").render())
            assert app.query_one(GraphView).stats["total"] == 3


class TestStagingQueueAndGovernance:
    @pytest.mark.asyncio
    async def test_staging_queue_cycle_approve_auto_advance_reject_and_undo(self, tmp_path: Path, monkeypatch):
        _isolate_profiles(tmp_path, monkeypatch)
        vdir = tmp_path / "staging_vault"
        _write_note(
            vdir / "staging" / "clm_stage_a.md",
            "clm_stage_a",
            "Stage A",
            ntype="claim",
            gov="staging",
            body="First queued claim.\n\n- [c1] First staging assertion (pending, conf: 0.65, src: ep_01)",
        )
        _write_note(
            vdir / "staging" / "con_stage_b.md",
            "con_stage_b",
            "Stage B",
            ntype="concept",
            gov="candidate",
            body=(
                "Second queued concept.\n\n"
                "- [c1] Provisional concept assertion (pending, conf: 0.72, src: ep_02)\n"
                "- [c2] Already verified assertion (active, conf: 0.90, src: ep_01)"
            ),
        )
        _write_note(vdir / "concepts" / "con_ok.md", "con_ok", "Confirmed Note", ntype="concept", gov="confirmed", body="Confirmed.")
        v = load_vault(vdir)
        app = VaultApp(v)

        async with app.run_test(size=(144, 40)) as pilot:
            sbar = app.query_one("#staging-queue-bar")

            # Non-staging note hides staging queue bar even when staging queue is non-empty
            app.open_note("con_ok")
            await pilot.pause()
            assert sbar.display is False

            app.open_note("clm_stage_a")
            await pilot.pause()

            assert sbar.display is True
            assert "Queue (1/2)" in str(app.query_one("#staging-queue-status").render())
            assert app.query_one("#btn-stage-undo").disabled is True

            # Next cycles to con_stage_b (2/2)
            await pilot.click("#btn-stage-next")
            await pilot.pause()
            assert app.current == "con_stage_b"
            assert "Queue (2/2)" in str(app.query_one("#staging-queue-status").render())

            # Approve promotes con_stage_b (group == "concept"), promotes pending->active, and auto-advances to clm_stage_a
            await pilot.click("#btn-stage-approve")
            await pilot.pause(0.1)
            approved = app.vault.notes["con_stage_b"]
            assert approved.governance == "approved"
            assert approved.group == "concept"
            assert approved.claims[0].status == "active"
            assert approved.claims[1].status == "active"
            assert "(active, conf: 0.72, src: ep_02)" in approved.body
            disk_approved = (vdir / "concept" / "con_stage_b.md").read_text(encoding="utf-8")
            assert "governance: approved" in disk_approved
            assert "(active, conf: 0.72, src: ep_02)" in disk_approved
            assert app.current == "clm_stage_a"
            assert sbar.display is True
            assert "Queue (1/1)" in str(app.query_one("#staging-queue-status").render())
            assert app.query_one("#btn-stage-undo").disabled is False

            # Viewing promoted con_stage_b hides staging bar; returning to clm_stage_a shows it again
            app.open_note("con_stage_b")
            await pilot.pause()
            assert sbar.display is False
            app.open_note("clm_stage_a")
            await pilot.pause()
            assert sbar.display is True

            # Undo approve while on clm_stage_a reverts con_stage_b AND restores c1 back to pending (keeping c2 active)
            await pilot.click("#btn-stage-undo")
            await pilot.pause(0.1)
            reverted = app.vault.notes["con_stage_b"]
            assert reverted.governance == "candidate"
            assert reverted.group == STAGING
            assert app.current == "con_stage_b"
            assert reverted.claims[0].status == "pending"
            assert reverted.claims[1].status == "active"
            assert "(pending, conf: 0.72, src: ep_02)" in reverted.body
            disk_reverted = (vdir / "staging" / "con_stage_b.md").read_text(encoding="utf-8")
            assert "governance: candidate" in disk_reverted
            assert "(pending, conf: 0.72, src: ep_02)" in disk_reverted
            assert "(active, conf: 0.90, src: ep_01)" in disk_reverted

            # Re-approve con_stage_b -> auto-advance to final staging note clm_stage_a
            await pilot.click("#btn-stage-approve")
            await pilot.pause(0.1)
            assert app.current == "clm_stage_a"

            # Reject last staging note -> Staging bar hides cleanly and moves focus safely
            await pilot.click("#btn-stage-reject")
            await pilot.pause(0.1)
            assert app.vault.notes["clm_stage_a"].governance == "rejected"
            assert app.vault.notes["clm_stage_a"].group != STAGING
            assert sbar.display is False
            assert app.focused is not None
            assert sbar not in getattr(app.focused, "ancestors", ())

            # Undo Governance via action -> restores clm_stage_a back into staging & shows bar again
            app.action_undo_governance()
            await pilot.pause(0.1)
            assert app.vault.notes["clm_stage_a"].governance == "staging"
            assert app.vault.notes["clm_stage_a"].group == STAGING
            assert app.current == "clm_stage_a"
            assert sbar.display is True

            # Approve final staging note -> bar hides cleanly, claim widget renders 'active' instead of 'pending'
            await pilot.click("#btn-stage-approve")
            await pilot.pause(0.1)
            final_note = app.vault.notes["clm_stage_a"]
            assert final_note.governance == "approved"
            assert final_note.claims[0].status == "active"
            assert sbar.display is False
            assert app.focused is not None and sbar not in getattr(app.focused, "ancestors", ())
            claims_rendered = str(app.query_one("#note-claims").render())
            assert "active" in claims_rendered
            assert "pending" not in claims_rendered


class TestAIConnectionSettings:
    def test_fetch_provider_models_variants(self, monkeypatch):
        class _FakeResp:
            def __init__(self, payload: dict):
                self._buf = json.dumps(payload).encode("utf-8")

            def read(self) -> bytes:
                return self._buf

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        # 1. OpenAI-compatible /v1/models
        with unittest.mock.patch("urllib.request.urlopen", return_value=_FakeResp({"data": [{"id": "gpt-4o"}, {"id": "gpt-4o-mini"}]})):
            ok, models, _ = ai.fetch_provider_models(ai.AIConfig(base_url="https://api.openai.com/v1", api_key="sk-test", model="gpt-4o-mini"))
        assert ok is True and models == ["gpt-4o", "gpt-4o-mini"]

        # 2. Gemini strips models/ prefix
        with unittest.mock.patch("urllib.request.urlopen", return_value=_FakeResp({"data": [{"id": "models/gemini-2.5-flash"}]})):
            ok, models, _ = ai.fetch_provider_models(ai.AIConfig(base_url="https://generativelanguage.googleapis.com/v1beta/openai", api_key="AIza-test", model=""))
        assert ok is True and models == ["gemini-2.5-flash"]

        # 3. Ollama falls back to /api/tags when /v1/models 404s
        def _fake_ollama(req, timeout=None):
            if req.full_url.endswith("/models"):
                raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, io.BytesIO(b""))
            assert req.full_url.endswith("/api/tags")
            return _FakeResp({"models": [{"name": "qwen2.5:14b"}, {"name": "llama3.2:latest"}]})

        with unittest.mock.patch("urllib.request.urlopen", side_effect=_fake_ollama):
            ok, models, _ = ai.fetch_provider_models(ai.AIConfig(base_url="http://localhost:11434/v1", api_key="", model=""))
        assert ok is True and models == ["llama3.2:latest", "qwen2.5:14b"]

        # 4. Anthropic without API key fails loudly without stale fallback models
        ok, models, msg = ai.fetch_provider_models(ai.AIConfig(base_url="https://api.anthropic.com/v1", api_key="", model=""))
        assert ok is False and models == [] and "No API key" in msg

        # 5. Live Anthropic /v1/models succeeds when API key and endpoint respond
        with unittest.mock.patch("urllib.request.urlopen", return_value=_FakeResp({"data": [{"id": "claude-sonnet-4-20250514"}]})):
            ok_live, live_models, _ = ai.fetch_provider_models(ai.AIConfig(base_url="https://api.anthropic.com/v1", api_key="sk-ant-test", model=""))
        assert ok_live is True and live_models == ["claude-sonnet-4-20250514"]

        # 6. Rich HTTP JSON error extraction (OpenAI / Ollama) in fetch_provider_models & test_ai_connection
        err_openai = urllib.error.HTTPError(
            "https://api.openai.com/v1/chat/completions",
            404,
            "Not Found",
            {},
            io.BytesIO(json.dumps({"error": {"message": "The model `old-retired-model` does not exist"}}).encode("utf-8")),
        )
        with unittest.mock.patch("urllib.request.urlopen", side_effect=err_openai):
            ok_conn, msg_conn = ai.test_ai_connection(ai.AIConfig(base_url="https://api.openai.com/v1", api_key="sk-test", model="old-retired-model"))
        assert ok_conn is False
        assert "HTTP 404:" in msg_conn and "old-retired-model" in msg_conn

        err_ollama = urllib.error.HTTPError(
            "http://localhost:11434/v1/chat/completions",
            400,
            "Bad Request",
            {},
            io.BytesIO(json.dumps({"detail": "model 'missing' not found"}).encode("utf-8")),
        )
        assert "HTTP 400: model 'missing' not found" == ai._extract_http_error_detail(err_ollama)

        # Gemini array-wrapped HTTP 503 payload unwraps cleanly
        err_gemini_503 = urllib.error.HTTPError(
            "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
            503,
            "Service Unavailable",
            {},
            io.BytesIO(
                json.dumps(
                    [{"error": {"code": 503, "message": "This model is experiencing high demand.", "status": "UNAVAILABLE"}}]
                ).encode("utf-8")
            ),
        )
        with unittest.mock.patch("urllib.request.urlopen", side_effect=err_gemini_503):
            ok_g, msg_g = ai.test_ai_connection(
                ai.AIConfig(
                    base_url="https://generativelanguage.googleapis.com/v1beta/openai",
                    api_key="AIzaTest",
                    model="gemini-3.8-flash",
                    max_retries=0,
                )
            )
        assert ok_g is False
        assert msg_g == "HTTP 503: This model is experiencing high demand."

    def test_provider_env_keys_and_json_object_retry(self, monkeypatch):
        for var in ("OPENAI_API_KEY", "SCHEMARIN_AI_KEY", "OPENROUTER_API_KEY", "DEEPSEEK_API_KEY", "GROQ_API_KEY"):
            monkeypatch.delenv(var, raising=False)
        monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
        monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-ds-test")
        monkeypatch.setenv("GROQ_API_KEY", "gsk-groq-test")

        assert ai.resolve_ai_config(base_url="https://openrouter.ai/api/v1").api_key == "sk-or-test"
        assert ai.resolve_ai_config(base_url="https://api.deepseek.com/v1").api_key == "sk-ds-test"
        assert ai.resolve_ai_config(base_url="https://api.groq.com/openai/v1").api_key == "gsk-groq-test"

        # response_format unsupported HTTP 400 retries cleanly once on same model without consuming retry budget
        seen_bodies: list[dict] = []

        class _OkResp:
            def __init__(self, payload: dict):
                self._buf = json.dumps(payload).encode("utf-8")

            def read(self) -> bytes:
                return self._buf

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def _retry_handler(req, timeout=None):
            body = json.loads(req.data.decode("utf-8"))
            seen_bodies.append(body)
            if "response_format" in body:
                raise urllib.error.HTTPError(
                    req.full_url,
                    400,
                    "Bad Request",
                    {},
                    io.BytesIO(b'{"error":{"message":"response_format json_object not supported"}}'),
                )
            return _OkResp({"choices": [{"message": {"content": '{"ok": true}'}}]})

        cfg = ai.AIConfig(api_key="sk-test", base_url="https://openrouter.ai/api/v1", model="same-model", max_retries=0)
        with unittest.mock.patch("urllib.request.urlopen", side_effect=_retry_handler):
            res = ai.OpenAICompatibleClient(cfg).chat_completion([{"role": "user", "content": "hi"}], json_mode=True)
        assert len(seen_bodies) == 2
        assert seen_bodies[0]["model"] == "same-model" and "response_format" in seen_bodies[0]
        assert seen_bodies[1]["model"] == "same-model" and "response_format" not in seen_bodies[1]
        assert res["choices"][0]["message"]["content"] == '{"ok": true}'

    @pytest.mark.asyncio
    async def test_ai_profile_modal_fetch_models_and_advanced_settings(self, tmp_path: Path, monkeypatch):
        ai_json, _, _ = _isolate_profiles(tmp_path, monkeypatch)
        app = VaultApp(demo_vault())

        async with app.run_test(size=(120, 32)) as pilot:
            await pilot.pause()
            app.action_open_ai_profiles()
            await pilot.pause()
            modal = app.screen
            assert isinstance(modal, AIProfileModal)

            # Advanced box initially collapsed, #prof-model-select hidden, #prof-fallback removed
            adv_box = modal.query_one("#ai-prof-advanced-box")
            model_sel = modal.query_one("#prof-model-select")
            assert adv_box.display is False
            assert model_sel.display is False
            assert len(modal.query("#prof-fallback")) == 0

            # Click + New so the form is editable, test Show/Hide API key toggle & Fetch Models
            await pilot.click("#btn-prof-new")
            await pilot.pause()
            assert modal.query_one("#prof-model").value == ""
            key_inp = modal.query_one("#prof-api-key")
            tog_btn = modal.query_one("#btn-prof-toggle-key")
            assert key_inp.password is True and str(tog_btn.label) == "Show"
            await pilot.click("#btn-prof-toggle-key")
            await pilot.pause()
            assert key_inp.password is False and str(tog_btn.label) == "Hide"

            modal.query_one("#prof-name").value = "OpenAI Work"
            modal.query_one("#prof-base-url").value = "https://api.openai.com/v1"
            key_inp.value = "sk-demo-key"
            with unittest.mock.patch.object(app_mod, "fetch_provider_models", return_value=(True, ["gpt-4.1-mini", "gpt-4o"], "Fetched 2 live model(s).")):
                await pilot.click("#btn-prof-fetch-models")
                await pilot.pause(0.1)

            assert model_sel.display is True
            model_sel.value = "gpt-4.1-mini"
            await pilot.pause()
            assert modal.query_one("#prof-model").value == "gpt-4.1-mini"

            # Toggle Advanced Settings -> edit timeout, retries, temperature, max_tokens -> Save without closing
            await pilot.click("#btn-prof-advanced")
            await pilot.pause(0.1)
            assert adv_box.display is True
            modal.query_one("#prof-timeout").value = "45.0"
            modal.query_one("#prof-retries").value = "4"
            modal.query_one("#prof-temperature").value = "0.5"
            modal.query_one("#prof-max-tokens").value = "4096"
            modal.query_one("#prof-reasoning").value = "none"
            assert modal._build_test_config().reasoning_effort == "none"
            await pilot.click("#btn-prof-save-only")
            await pilot.pause(0.1)

            # Still inside AIProfileModal, API key visibility resets to masked upon reload
            assert app.screen is modal
            assert key_inp.password is True and str(tog_btn.label) == "Show"
            active_id, profiles = ai.load_profiles_store(ai_json)
            assert active_id == "auto"
            saved = next(p for p in profiles.values() if p.name == "OpenAI Work")
            assert saved.model == "gpt-4.1-mini"
            assert saved.timeout == 45.0
            assert saved.max_retries == 4
            assert saved.temperature == 0.5
            assert saved.max_tokens == 4096
            assert saved.reasoning_effort == "none"
            assert saved.fallback_to_heuristic is False

            # Activate & Save dismisses modal and activates profile
            await pilot.click("#btn-prof-save")
            await pilot.pause(0.1)
            assert len(app.screen_stack) == 1
            active_id2, _ = ai.load_profiles_store(ai_json)
            assert active_id2 == saved.id


class TestPhase19UIRefinements:
    @pytest.mark.asyncio
    async def test_phase19_home_notes_graph_tooltips_and_trash(self, tmp_path: Path):
        from textual import events
        from schemarin.history import move_note_to_trash

        long_tgt = "con_extremely_long_target_identifier_that_truncates"
        vdir = tmp_path / "p19_vault"
        (vdir / "concepts").mkdir(parents=True, exist_ok=True)
        (vdir / "concepts" / "con_hub_note.md").write_text(
            "---\n"
            "id: con_hub_note\n"
            "title: Central Research Hub With Extended Descriptive Name\n"
            "type: concept\n"
            "governance: confirmed\n"
            "confidence: 0.92\n"
            "pinned: true\n"
            "tags: [alpha_tag_one, beta_tag_two, gamma_tag_three, delta_tag_four, epsilon_tag_five]\n"
            "---\n\n"
            f"Links to [[{long_tgt}]] (supports, 0.85) and [[con_short]] (related, 0.50).\n",
            encoding="utf-8",
        )
        (vdir / "concepts" / "con_short.md").write_text(
            "---\n"
            "id: con_short\n"
            "title: Short\n"
            "type: concept\n"
            "governance: confirmed\n"
            "confidence: 0.70\n"
            "---\n\nShort target.\n",
            encoding="utf-8",
        )
        (vdir / "concepts" / f"{long_tgt}.md").write_text(
            "---\n"
            f"id: {long_tgt}\n"
            "title: Very Long Target Concept Name Exceeding Column Width\n"
            "type: concept\n"
            "governance: confirmed\n"
            "confidence: 0.80\n"
            "tags: [gamma_tag_three]\n"
            "---\n\n"
            "Target body.\n",
            encoding="utf-8",
        )
        (vdir / "concepts" / "con_disposable.md").write_text(
            "---\n"
            "id: con_disposable\n"
            "title: Disposable Note For Trash Check\n"
            "type: concept\n"
            "---\n\nTemporary.\n",
            encoding="utf-8",
        )

        vault = load_vault(vdir)
        move_note_to_trash(vault, vault.notes["con_disposable"])
        vault = load_vault(vdir)
        app = VaultApp(vault)

        async with app.run_test(size=(120, 36), tooltips=True) as pilot:
            await pilot.pause(0.15)

            # 1. Main chrome & tooltip delay
            assert app.TOOLTIP_DELAY == 0.25
            assert len(app.query("#topbar-vault")) == 1
            assert len(app.query("#footer-btn-vaults")) == 0

            # 2. Home layout: Main #home-cols Recent (col 0) | Pinned (col 1) + Activity inside #home-rail
            home_cols = list(app.query_one("#home-cols").children)
            assert len(home_cols) == 2
            assert len(home_cols[0].query("#recent")) == 1
            assert len(home_cols[1].query("#home-pinned")) == 1
            home_rail = app.query_one("#home-rail")
            assert len(home_rail.query("#home-activity")) == 1

            recent_w = app.query_one("#recent")
            pinned_w = app.query_one("#home-pinned")
            assert pinned_w.region.x < app.query_one("#home-activity").region.x
            recent_w.focus()
            await pilot.pause()
            await pilot.press("right")
            await pilot.pause()
            assert app.focused is pinned_w
            await pilot.press("left")
            await pilot.pause()
            assert app.focused is recent_w

            # 3. Notes sidebar split, border removal, Edit vs View Note ID click, & wrapped tag click
            app.open_note("con_hub_note")
            await pilot.pause(0.15)
            meta_w = app.query_one("#note-meta")
            assert meta_w.styles.border_bottom[0] in ("", "none", None)
            assert len(app.query("#sec-stats")) == 1
            assert len(app.query("#sec-tags")) == 1

            # Wrapped #note-tags click on line >= 1
            tags_w = app.query_one("#note-tags")
            wrapped_tag = None
            click_xy = None
            for line_idx in range(1, max(2, tags_w.region.height)):
                txt = tags_w.render_line(line_idx).text
                for candidate in ("alpha_tag_one", "beta_tag_two", "delta_tag_four", "epsilon_tag_five", "gamma_tag_three"):
                    col = txt.find(f"#{candidate}")
                    if col >= 0:
                        wrapped_tag = candidate
                        click_xy = (col + 2, line_idx)
                        break
                if wrapped_tag:
                    break
            assert wrapped_tag is not None and click_xy is not None
            tags_w.scroll_visible(animate=False)
            await pilot.pause(0.05)
            await pilot.click("#note-tags", offset=click_xy)
            await pilot.pause(0.1)
            assert app.page == "graph"
            assert wrapped_tag in app.query_one(GraphView).tag_filter

            # Note ID click in Edit mode must NOT toggle pin; View mode DOES toggle pin
            app.open_note("con_hub_note")
            await pilot.pause(0.1)
            was_pinned = app.vault.notes["con_hub_note"].pinned
            app.action_edit()
            await pilot.pause(0.1)
            meta_w.scroll_visible(animate=False)
            await pilot.pause(0.05)
            await pilot.click("#note-meta", offset=(14, 0))
            await pilot.pause(0.05)
            assert app.vault.notes["con_hub_note"].pinned == was_pinned
            app.action_cancel_edit()
            await pilot.pause(0.1)
            meta_w.scroll_visible(animate=False)
            await pilot.pause(0.05)
            await pilot.click("#note-meta", offset=(14, 0))
            await pilot.pause(0.05)
            assert app.vault.notes["con_hub_note"].pinned == (not was_pinned)
            app.action_toggle_pinned()

            # 4. Hover tooltip bubbles on truncated rows & NO tooltips on floating/footer widgets
            links_ol = app.query_one("#note-links")
            links_ol.scroll_visible(animate=False)
            await pilot.pause(0.05)
            assert links_ol.option_count >= 2
            links_ol.set_row_tooltip(long_tgt, f"FULL TIP: {long_tgt}")
            await pilot._post_mouse_events([events.MouseMove], widget=links_ol, offset=(2, 0))
            await pilot.pause(0.05)
            assert links_ol.tooltip == f"FULL TIP: {long_tgt}"
            await pilot._post_mouse_events([events.MouseMove], widget=links_ol, offset=(2, 1))
            await pilot.pause(0.05)
            assert links_ol.tooltip is None

            tree = app.query_one("#file-tree")
            assert hasattr(tree, "_hover_tooltips") and long_tgt in tree._hover_tooltips
            y_base = tree.gutter.top
            await pilot._post_mouse_events([events.MouseMove], widget=tree, offset=(4, y_base + 1))
            await pilot.pause(0.05)
            assert tree.tooltip and long_tgt in tree.tooltip
            await pilot._post_mouse_events([events.MouseMove], widget=tree, offset=(4, y_base))
            await pilot.pause(0.05)
            assert tree.tooltip is None
            for btn in app.query("FloatingPaneToggle"):
                assert btn.tooltip is None

            # 5. Graph Min weight 0.1 stepping & Weight visibility decoupled from Labels
            app.action_page("graph")
            app.action_clear_tags()
            await pilot.pause(0.25)
            gv = app.query_one("#graph-view", GraphView)
            gv.tag_filter = frozenset()
            assert str(app.query_one("#graph-weight-val").render()) == "0.0"
            await pilot.click("#btn-graph-weight-inc")
            await pilot.pause(0.05)
            assert gv.min_weight == 0.1
            assert str(app.query_one("#graph-weight-val").render()) == "0.1"
            await pilot.click("#btn-graph-weight-dec")
            await pilot.pause(0.05)
            assert gv.min_weight == 0.0
            assert str(app.query_one("#graph-weight-val").render()) == "0.0"

            gv.show_labels = False
            gv.show_weights = True
            gv.selected = "con_hub_note"
            gv._auto_fit = False
            gv.zoom = 2.0
            gv.action_center()
            await pilot.pause(0.25)
            rendered_lines = [l.plain for l in gv.render().split()]
            assert not any("Central Research Hub" in line for line in rendered_lines)
            assert any("0.85" in line and "supports" in line for line in rendered_lines)

            # 6. RecycleBinModal concise status without duplicate keybind instructions
            await pilot.click("#topbar-trash")
            await pilot.pause(0.1)
            status_text = str(app.screen.query_one("#trash-modal-status").render())
            assert status_text == "1 item(s)"
            assert "Restore" not in status_text and "Purge" not in status_text
            await pilot.press("escape")
            await pilot.pause()


class TestPhase20UIRefinements:
    @pytest.mark.asyncio
    async def test_phase20_footer_toggle_header_and_trash_danger_buttons(self, tmp_path: Path):
        from schemarin.history import move_note_to_trash

        vdir = tmp_path / "p20_vault"
        (vdir / "note").mkdir(parents=True, exist_ok=True)
        (vdir / "note" / "not_sample.md").write_text(
            "---\n"
            "id: not_sample\n"
            "title: Phase 20 Sample Note\n"
            "type: note\n"
            "governance: confirmed\n"
            "---\n\nBody text.\n",
            encoding="utf-8",
        )
        (vdir / "note" / "not_trashed.md").write_text(
            "---\n"
            "id: not_trashed\n"
            "title: Trashed Note\n"
            "type: note\n"
            "---\n\nDeleted body.\n",
            encoding="utf-8",
        )

        vault = load_vault(vdir)
        move_note_to_trash(vault, vault.notes["not_trashed"])
        app = VaultApp(load_vault(vdir))

        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause(0.15)

            # 1. Footer button says "AI Workbench"
            ai_btn = app.query_one("#footer-btn-ai")
            assert str(ai_btn.render()) == "AI Workbench"

            # 2. FloatingPaneToggle toned-down surface/panel pill with NO underline
            app.action_page("graph")
            await pilot.pause(0.15)
            btn_flt = app.query_one("#btn-flow-graph-side")
            assert btn_flt.styles.background.hex.upper() == "#161921"
            btn_flt.focus()
            await pilot.pause(0.05)
            assert btn_flt.has_focus is True
            assert btn_flt.styles.background.hex.upper() == "#252A35"
            assert btn_flt.styles.color.hex.upper() in ("#7CE0C3", "#7BE0C3")
            assert not bool(btn_flt.styles.text_style.underline)

            # 3. Notes View/Edit #note-body-header: Left Tag Pill ([File] / [EDITING] without dot) + Top/Bottom Dividers
            app.open_note("not_sample")
            await pilot.pause(0.15)
            hdr = app.query_one("#note-body-header")
            sec_body = app.query_one("#sec-body")
            ebadge = app.query_one("#note-editing-badge")
            assert sec_body.display is True
            assert "note/not_sample.md" in str(sec_body.render())
            assert ebadge.display is True
            assert str(ebadge.render()).strip() == "File"
            assert "●" not in str(ebadge.render())
            assert ebadge.has_class("-file") and not ebadge.has_class("-editing")
            assert ebadge.styles.background.hex.upper() in ("#7CE0C3", "#7BE0C3")
            assert ebadge.region.x < sec_body.region.x
            assert hdr.styles.border_top[0] == "solid"
            assert hdr.styles.border_bottom[0] == "solid"

            app.action_edit()
            await pilot.pause(0.1)
            assert sec_body.display is True
            assert "note/not_sample.md" in str(sec_body.render())
            assert ebadge.display is True
            assert str(ebadge.render()).strip() == "EDITING"
            assert "●" not in str(ebadge.render())
            assert ebadge.has_class("-editing") and not ebadge.has_class("-file")
            assert ebadge.styles.background.hex.upper() in ("#E5C07B", "#E4C07B")
            assert ebadge.region.x < sec_body.region.x
            assert hdr.styles.border_top[0] in ("", "none", None)
            assert hdr.styles.border_bottom[0] == "solid"

            # Collapse Info sidebar -> File path and EDITING tag pill remain visible
            app.action_toggle_right_sidebar()
            await pilot.pause(0.1)
            assert app.query_one("#note-side").display is False
            assert sec_body.display is True
            assert ebadge.display is True
            assert str(ebadge.render()).strip() == "EDITING"
            app.action_cancel_edit()
            await pilot.pause(0.05)

            # 4. RecycleBinModal: Clean header & 4-state transparent bordered buttons
            await pilot.click("#topbar-trash")
            await pilot.pause(0.15)
            trash_title = str(app.screen.query_one("#trash-modal-title").render())
            assert ".schemarin/trash" not in trash_title
            assert "Recycle Bin" in trash_title
            btn_empty = app.screen.query_one("#btn-trash-empty")
            btn_restore = app.screen.query_one("#btn-trash-restore")
            btn_purge = app.screen.query_one("#btn-trash-purge")
            btn_close = app.screen.query_one("#btn-trash-close")

            assert btn_restore.region.x < btn_purge.region.x < btn_close.region.x
            assert btn_empty.has_class("-error") and btn_purge.has_class("-error")
            assert btn_empty.disabled is False and btn_purge.disabled is False

            # State 1: Idle -> transparent bg, gray ($panel) border, semantic label color
            for b in (btn_empty, btn_restore, btn_purge, btn_close):
                assert b.styles.background.a == 0
                assert b.styles.border_top[1].hex.upper() == "#252A35"
            assert btn_close.styles.color.hex.upper() in ("#E6E8EE", "#E5E7ED")
            assert btn_restore.styles.color.hex.upper() in ("#7CE0C3", "#7BE0C3")
            assert btn_purge.styles.color.hex.upper() in ("#F07178", "#EF7178")
            assert btn_empty.styles.color.hex.upper() in ("#F07178", "#EF7178")

            # State 2: Focus -> transparent bg, colored border (red for error, mint for success/primary)
            btn_purge.focus()
            await pilot.pause(0.05)
            assert btn_purge.styles.background.a == 0
            assert btn_purge.styles.border_top[1].hex.upper() in ("#F07178", "#EF7178")
            assert btn_purge.styles.color.hex.upper() in ("#F07178", "#EF7178")

            btn_restore.focus()
            await pilot.pause(0.05)
            assert btn_restore.styles.background.a == 0
            assert btn_restore.styles.border_top[1].hex.upper() in ("#7CE0C3", "#7BE0C3")
            assert btn_restore.styles.color.hex.upper() in ("#7CE0C3", "#7BE0C3")

            btn_close.focus()
            await pilot.pause(0.05)
            assert btn_close.styles.background.a == 0
            assert btn_close.styles.border_top[1].hex.upper() in ("#7CE0C3", "#7BE0C3")
            assert btn_close.styles.color.hex.upper() in ("#E6E8EE", "#E5E7ED")

            # State 3: Active press -> transparent bg, white ($foreground) border & text
            btn_purge.focus()
            btn_purge.add_class("-active")
            await pilot.pause(0.05)
            assert btn_purge.styles.background.a == 0
            assert btn_purge.styles.border_top[1].hex.upper() in ("#E6E8EE", "#E5E7ED")
            assert btn_purge.styles.color.hex.upper() in ("#E6E8EE", "#E5E7ED")
            btn_purge.remove_class("-active")

            await pilot.press("escape")
            await pilot.pause()

            # 5. AIAssistantModal: Transparent .ai-mode-pill & primary/disabled buttons (State 4 Disabled)
            app.action_ai_assistant()
            await pilot.pause(0.15)
            btn_apply = app.screen.query_one("#btn-ai-apply-all")
            assert btn_apply.styles.background.a == 0
            assert btn_apply.styles.border_top[1].hex.upper() == "#252A35"
            await pilot.click("#ai-tab-2")
            await pilot.pause(0.1)
            pill_edit = app.screen.query_one("#pill-mode-edit")
            pill_qa = app.screen.query_one("#pill-mode-qa")
            btn_draft = app.screen.query_one("#btn-ai-draft")
            btn_discard = app.screen.query_one("#btn-ai-discard")
            assert pill_edit.styles.background.a == 0
            assert pill_qa.styles.background.a == 0
            assert btn_draft.styles.background.a == 0
            assert btn_draft.styles.border_top[1].hex.upper() == "#252A35"
            assert btn_discard.disabled is True
            assert btn_discard.styles.background.a == 0
            assert btn_discard.styles.border_top[1].hex.upper() == "#252A35"
            assert btn_discard.styles.opacity == pytest.approx(0.4)
            assert btn_discard.styles.color.hex.upper() not in ("#E6E8EE", "#F07178", "#7CE0C3")
            btn_draft.focus()
            await pilot.pause(0.05)
            assert btn_draft.styles.background.a == 0
            assert btn_draft.styles.border_top[1].hex.upper() in ("#7CE0C3", "#7BE0C3")
            assert btn_draft.styles.color.hex.upper() in ("#E6E8EE", "#E5E7ED")

            await pilot.press("escape")
            await pilot.pause()

    @pytest.mark.asyncio
    async def test_phase20_3_style1_chips_pipeline_and_empty_trash(self, tmp_path):
        """Style 1 transparent idle / $panel focus chips, pipeline focus, and empty trash header."""
        from schemarin.app import VaultApp
        from schemarin.model import load_vault

        vdir = tmp_path / "vault"
        (vdir / "note").mkdir(parents=True)
        (vdir / "note" / "not_only.md").write_text(
            "---\nid: not_only\ntitle: Only Note\ntype: note\n---\n\nBody.\n",
            encoding="utf-8",
        )
        app = VaultApp(load_vault(vdir))

        async with app.run_test(size=(128, 38)) as pilot:
            await pilot.pause(0.15)

            # Home pipeline focus has transparent widget bg and per-stage $panel highlight
            pb = app.query_one("#home-pipeline")
            pb.focus()
            await pilot.pause(0.05)
            assert pb.styles.background.a == 0
            rt_pipe = pb.render()
            assert any(
                getattr(getattr(sp.style, "background", None), "hex", "").upper() == "#252A35"
                for sp in getattr(rt_pipe, "spans", ())
            )

            # Topbar chips use transparent idle and #252A35 focus
            vbtn = app.query_one("#topbar-vault")
            assert vbtn.styles.background.a == 0
            vbtn.focus()
            await pilot.pause(0.05)
            assert vbtn.styles.background.hex.upper() == "#252A35"

            # Action chips on Notes toolbar use transparent idle and #252A35 focus
            app.open_note("not_only")
            await pilot.pause(0.15)
            btn_new = app.query_one("#btn-note-new")
            btn_edit = app.query_one("#btn-note-edit")
            btn_del = app.query_one("#btn-note-delete")
            assert btn_new.styles.background.a == 0
            assert btn_del.styles.background.a == 0
            btn_del.focus()
            await pilot.pause(0.05)
            assert btn_edit.styles.background.a == 0
            assert btn_del.styles.background.hex.upper() == "#252A35"
            assert "F07178" in str(getattr(btn_del.render(), "style", "")).upper()

            # Graph side-chip + HUD toolbar + Index tab use Style 1 (transparent idle, #252A35 focus)
            app.action_page("graph")
            await pilot.pause(0.15)
            btn_color = app.query_one("#btn-graph-color")
            btn_fit = app.query_one("#btn-gv-fit")
            assert btn_color.styles.background.a == 0
            assert btn_fit.styles.background.a == 0
            btn_color.focus()
            await pilot.pause(0.05)
            assert btn_color.styles.background.hex.upper() == "#252A35"
            btn_fit.focus()
            await pilot.pause(0.05)
            assert btn_fit.styles.background.hex.upper() == "#252A35"

            app.action_page("tags")
            await pilot.pause(0.15)
            tab_tags = app.query_one("#idx-tab-tags")
            tab_types = app.query_one("#idx-tab-types")
            assert tab_tags.styles.background.a == 0
            assert tab_types.styles.background.a == 0
            tab_types.focus()
            await pilot.pause(0.05)
            assert tab_types.styles.background.hex.upper() == "#252A35"

            # AI Workbench tabs use Style 1 (transparent idle/active, #252A35 focus)
            app.action_page("notes")
            app.open_note("not_only")
            await pilot.pause(0.1)
            app.action_ai_assistant()
            await pilot.pause(0.15)
            ai_tab1 = app.screen.query_one("#ai-tab-1")
            ai_tab2 = app.screen.query_one("#ai-tab-2")
            assert ai_tab1.styles.background.a == 0
            assert ai_tab2.styles.background.a == 0
            ai_tab2.focus()
            await pilot.pause(0.05)
            assert ai_tab2.styles.background.hex.upper() == "#252A35"
            await pilot.press("escape")
            await pilot.pause(0.05)

            # Empty RecycleBinModal header omits ".schemarin/trash" and "Ready"
            await pilot.click("#topbar-trash")
            await pilot.pause(0.15)
            t_title = str(app.screen.query_one("#trash-modal-title").render())
            t_status = str(app.screen.query_one("#trash-modal-status").render())
            assert ".schemarin/trash" not in t_title
            assert "Ready" not in t_status
            assert t_status.strip() == "0 items"
            await pilot.press("escape")
            await pilot.pause()

