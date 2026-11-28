import asyncio
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import HelpModal, LocalGraphView, NewNoteModal, VaultApp, VaultFooter
from model import demo_vault
from textual.widgets import DataTable, Input, OptionList
from textual.widgets._footer import FooterKey


@pytest.mark.asyncio
async def test_ui_and_help_features():
    vault = demo_vault()
    app = VaultApp(vault)

    async with app.run_test() as pilot:
        await pilot.pause()

        # 1. Verify Topbar has "● Schemarin" with smooth breathing pulse and NO "demo vault" or trailing "● live"
        brand_rendered = app.query_one("#brand").render()
        plain_brand = str(brand_rendered)
        assert "demo vault" not in plain_brand, f"demo vault should not appear in topbar, got: {plain_brand}"
        assert "● Schemarin" in plain_brand
        assert "● live" not in plain_brand
        from app import PULSE_PALETTES
        assert len(PULSE_PALETTES[True]) == 16
        step0 = app._pulse_step
        app._tick_brand_pulse()
        assert app._pulse_step == (step0 + 1) % 16
        print("Test 1 passed: Topbar is clean without 'demo vault'")

        # 2. Verify Footer focusable chips, AI badge, & Command Palette cleanup
        await pilot.pause()
        footer = app.query_one(VaultFooter)
        assert len(footer.query(FooterKey)) == 0
        left_chips = [c.id for c in footer.query_one("#footer-left").children if c.id]
        assert left_chips == [
            "footer-btn-new",
            "footer-btn-reload",
            "footer-btn-quit",
        ]

        # Verify right-docked footer cluster has [○ no model] AI Assistant | Help | Settings
        right_box = footer.query_one("#footer-right")
        badge = right_box.query_one("#footer-ai-badge")
        badge_str = str(badge.render())
        assert "○" in badge_str and "no model" in badge_str
        assert badge.styles.border_left[0] in ("", "none", None)
        right_chip_ids = [c.id for c in right_box.children if c.id]
        assert right_chip_ids == ["footer-ai-badge", "footer-btn-ai", "footer-btn-help", "footer-btn-settings"]

        # Verify Screen 3 (Graph) removed #graph-actions-bar and hosts Display chips & steppers in #graph-side
        app.action_page("graph")
        await pilot.pause(0.05)
        assert len(app.query("#graph-actions-bar")) == 0
        graph_side_ids = [w.id for w in app.query_one("#graph-side").query("*") if w.id]
        for expected_id in (
            "btn-graph-focus",
            "btn-graph-color",
            "btn-graph-depth-dec",
            "btn-graph-depth-inc",
            "btn-graph-weight-dec",
            "btn-graph-weight-inc",
            "btn-graph-minimap",
        ):
            assert expected_id in graph_side_ids

        # Verify Command Palette cleanup
        from app import VaultCommands
        assert app.COMMANDS == {VaultCommands}
        prov = VaultCommands(app)
        disc = [h.prompt async for h in prov.discover()]
        assert disc[-1] == "Action: Quit Application"
        for unwanted in ["Screenshot", "Maximize", "Keys"]:
            assert not any(unwanted in h for h in disc)
        print("Test 2 passed: Global [n, e, q] first, Graph divider verified, Palette clean & Quit pinned bottom")

        # 3. Verify HelpModal toggle
        assert len(app.screen_stack) == 1
        app.action_help()
        await pilot.pause()
        assert len(app.screen_stack) == 2
        assert isinstance(app.screen, HelpModal)

        # Close HelpModal with Esc
        await pilot.press("escape")
        await pilot.pause()
        assert len(app.screen_stack) == 1
        print("Test 3 passed: HelpModal opens with '?' and closes with 'escape'")

        # 4. Verify Screen 2 Shortcuts section is removed from sidebar and placed in toolbar / toggles
        app.open_note(list(vault.notes.keys())[0])
        await pilot.pause(0.05)
        side_rendered = app.query_one("#note-side-info").render()
        side_plain = str(side_rendered)
        assert "Shortcuts" not in side_plain
        note_chip_ids = [c.id for c in app.query_one("#note-actions-bar").children if c.id]
        assert "btn-note-pin" in note_chip_ids
        assert "btn-note-ai" in note_chip_ids
        assert len(app.query("#btn-flow-notes-left")) == 1
        assert len(app.query("#btn-flow-notes-right")) == 1
        print("Test 4 passed: Screen 2 sidebar shortcuts moved to action bar & floating toggles")

        # 5. Verify Screen 3 graph side has no 'space toggle · x clear'
        app.action_page("graph")
        await pilot.pause()
        hints = [str(s.render()) for s in app.query("#graph-side Static")]
        assert not any("space toggle · x clear" in ht for ht in hints)
        print("Test 5 passed: Screen 3 graph side has no 'space toggle · x clear'")

        # 6. Verify Dynamic Greeting at different hours
        from datetime import datetime

        class MockDateTime(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2026, 10, 25, 1, 30, 0)

        with patch("app.datetime", MockDateTime):
            t1, t2 = app._greeting_text()
            assert any(opt in t1 for opt in ["Night Owl", "Quiet hours", "Burning the midnight oil"])
            print(f"Test 6 passed: Night greeting confirmed -> '{t1}' | '{t2}'")

        class MockMorning(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2026, 10, 25, 10, 0, 0)

        with patch("app.datetime", MockMorning):
            m1, m2 = app._greeting_text()
            assert "Good morning" in m1
            print(f"Test 6 passed: Morning greeting confirmed -> '{m1}' | '{m2}'")

        # 7. Verify Thai and Emoji Grapheme & Cell Width Placement
        from graph import _split_graphemes
        thai_clusters = _split_graphemes("บันทึก")
        assert len(thai_clusters) == 4, f"Expected 4 clusters for 'บันทึก', got {len(thai_clusters)}"
        assert sum(w for _, w in thai_clusters) == 4
        assert thai_clusters[0][0] == "บั" and thai_clusters[2][0] == "ทึ"

        mixed = _split_graphemes("🧠 AI โน้ต")
        # 🧠 (2) + ' ' (1) + 'A' (1) + 'I' (1) + ' ' (1) + 'โ' (1) + 'น้' (1) + 'ต' (1) = 9
        total_mixed_w = sum(w for _, w in mixed)
        assert total_mixed_w == 9
        print("Test 7 passed: Thai grapheme clusters & emoji cell widths verified")

        # 8. Verify Home Governance Pipeline, Needs Attention & Pinned Notes
        app.action_page("home")
        await pilot.pause()
        pipe_str = str(app.query_one("#home-pipeline").render())
        assert "staging" in pipe_str and "candidate" in pipe_str and "confirmed" in pipe_str

        attn_list = app.query_one("#home-attention")
        assert attn_list.option_count >= 1
        attn_prompts = [str(attn_list.get_option_at_index(i).prompt) for i in range(attn_list.option_count)]
        assert any("↓ " in p for p in attn_prompts)
        assert any("× " in p for p in attn_prompts)
        assert all("✖" not in p for p in attn_prompts)
        # Test clicking decaying note in attention list
        opt = attn_list.get_option_at_index(0)
        app.on_option_list_option_selected(OptionList.OptionSelected(attn_list, opt, 0))
        await pilot.pause()
        assert app.page == "notes"
        assert app.current == "con_unreviewed_hint"

        # Test Pinned notes
        app.action_page("home")
        await pilot.pause()
        pinned_list = app.query_one("#home-pinned")
        assert pinned_list.option_count >= 1

        # Test toggling pin status
        app.open_note("ent_lab_agent")
        await pilot.pause()
        prev_pinned = app.vault.notes["ent_lab_agent"].pinned
        app.action_toggle_pinned()
        assert app.vault.notes["ent_lab_agent"].pinned == (not prev_pinned)
        app.action_toggle_pinned()
        assert app.vault.notes["ent_lab_agent"].pinned == prev_pinned
        print("Test 8 passed: Home Pipeline, Needs Attention & Pinned Notes verified")

        # 9. Verify Screen 4 Multi-Tab Index
        app.action_page("tags")
        await pilot.pause()
        assert app.index_tab == "tags"
        table = app.query_one("#tag-table", DataTable)
        assert table.row_count > 0

        # Cycle to 'types' tab
        app.action_next_index_tab()
        await pilot.pause()
        assert app.index_tab == "types"
        assert "claim" in [str(table.get_row_at(i)[0]) for i in range(table.row_count)]

        # Cycle to 'relations' tab
        app.action_next_index_tab()
        await pilot.pause()
        assert app.index_tab == "relations"

        # Cycle to 'sources' tab
        app.action_next_index_tab()
        await pilot.pause()
        assert app.index_tab == "sources"

        # Cycle back to 'tags' tab
        app.action_next_index_tab()
        await pilot.pause()
        assert app.index_tab == "tags"
        print("Test 9 passed: Multi-Tab Index (Tags, Types, Relations, Sources) verified")

        # 10. Verify Breadcrumb History & Subgraph Export
        app.open_note("ent_lab_agent")
        await pilot.pause()
        app.open_note("con_novel_anomaly")
        await pilot.pause()
        app.open_note("plc_chamber_404")
        await pilot.pause()

        assert app.current == "plc_chamber_404"
        app.action_nav_back()
        await pilot.pause()
        assert app.current == "con_novel_anomaly"
        app.action_nav_back()
        await pilot.pause()
        assert app.current == "ent_lab_agent"
        app.action_nav_forward()
        await pilot.pause()
        assert app.current == "con_novel_anomaly"

        # Export subgraph
        app.action_export_subgraph()
        export_file = Path("export_subgraph.md")
        assert export_file.exists()
        export_text = export_file.read_text(encoding="utf-8")
        assert "```mermaid" in export_text and "graph LR" in export_text
        export_file.unlink()  # cleanup
        print("Test 10 passed: Breadcrumb history navigation & Subgraph Export verified")

        # 11. Verify Governance Undo
        # Push a dummy reject snapshot to undo stack
        app._gov_undo_stack.append({
            "action": "reject",
            "note_id": "con_neural_adaptation",
            "old_gov": "candidate",
            "old_folder": "staging",
            "old_file": "staging/con_neural_adaptation.md",
            "new_gov": "rejected",
        })
        app.vault.notes["con_neural_adaptation"].governance = "rejected"
        app.action_undo_governance()
        assert app.vault.notes["con_neural_adaptation"].governance == "candidate"
        print("Test 11 passed: Governance Undo (u) verified")

        # 12. Verify Keymap Safety (check_action)
        app.action_page("home")
        await pilot.pause()
        assert app.check_action("approve_staging", ()) is False
        assert app.check_action("reject_staging", ()) is False
        assert app.check_action("prev_index_tab", ()) is False
        assert app.check_action("clear_tags", ()) is False

        app.action_page("notes")
        await pilot.pause()
        assert app.check_action("approve_staging", ()) is True
        assert app.check_action("prev_index_tab", ()) is False

        app.action_edit()
        await pilot.pause()
        assert app.editing_note is True
        assert app.check_action("approve_staging", ()) is False
        assert app.check_action("edit", ()) is True

        # 13. Verify Safe Quit while editing
        app.action_quit()
        await pilot.pause()
        assert app.is_running is True, "App should not quit immediately while editing"
        app.action_cancel_edit()
        await pilot.pause()
        assert app.editing_note is False
        print("Test 12 & 13 passed: Keymap safety & Safe quit in editor verified")

        # 14. Verify Focus Search (slash key)
        app.action_page("home")
        await pilot.pause()
        app.action_focus_search()
        await pilot.pause()
        assert app.query_one("#home-search").has_focus

        app.action_page("graph")
        await pilot.pause()
        app.action_focus_search()
        await pilot.pause()
        assert app.query_one("#graph-search").has_focus
        print("Test 14 passed: Focus Search (/) shortcut verified")

        # 15. Verify Note Detail Hierarchy (Body first, Claims below; Meta + Links + Stats + Tags paired in #note-side)
        note_main = app.query_one("#note-main")
        child_ids = [c.id for c in note_main.children if c.id]
        body_idx = child_ids.index("note-body")
        claims_idx = child_ids.index("sec-claims")
        assert body_idx < claims_idx, f"Expected body before claims, got {child_ids}"
        side_ids = [c.id for c in app.query_one("#note-side").children if c.id]
        assert (
            side_ids.index("sec-note-meta")
            < side_ids.index("sec-links")
            < side_ids.index("sec-stats")
            < side_ids.index("note-side-info")
            < side_ids.index("sec-tags")
            < side_ids.index("note-tags")
        )
        assert app.query_one("#note-meta").styles.border_bottom[0] in ("", "none", None)
        print("Test 15 passed: Note body-first & right sidebar links/stats/tags pairing verified")

        # 16. Verify NewNoteModal Auto-slug Prefix Mapping
        from app import NewNoteModal
        modal = NewNoteModal()
        assert modal._compute_slug("Quantum Field", "concept") == "con_quantum_field"
        assert modal._compute_slug("Secret Base", "place") == "plc_secret_base"
        assert modal._compute_slug("Calibration Routine", "procedure") == "prc_calibration_routine"
        assert modal._compute_slug("New Hypothesis", "claim") == "clm_new_hypothesis"
        assert modal._compute_slug("Agent Smith", "entity") == "ent_agent_smith"
        assert modal._compute_slug("General Note", "note") == "not_general_note"
        print("Test 16 passed: NewNoteModal auto-slug mapping verified")

        # 17. Verify GraphView Debug Toggle (D) & Visible Node Count
        gv = app.query_one("#graph-view")
        await pilot.pause(0.1)
        assert gv.stats["visible"] == 14
        graph_info_str = str(app.query_one("#graph-info").render())
        assert "14 / 14 nodes" in graph_info_str, f"Expected '14 / 14 nodes' in #graph-info, got: {graph_info_str}"
        assert gv.show_debug is False
        gv.action_toggle_debug()
        assert gv.show_debug is True
        gv.action_toggle_debug()
        assert gv.show_debug is False

        # 18. Verify VaultCheckbox custom widget clean glyph & HelpModal 2-column layout
        from monkey_patches import VaultCheckbox
        cb_orphans = app.query_one("#opt-orphans", VaultCheckbox)
        assert cb_orphans.BUTTON_INNER == "■"
        assert cb_orphans.BUTTON_LEFT == "" and cb_orphans.BUTTON_RIGHT == ""
        print("Test 17 & 18 passed: GraphView 14/14 nodes & VaultCheckbox glyph verified")

        # 19. Verify Screen 4 Index clean focusable tab chips & clickable actions
        app.action_page("tags")
        await pilot.pause()
        await pilot.pause()
        idx_chips = app.query("#index-tabs .index-tab-chip")
        assert [c.id for c in idx_chips] == ["idx-tab-tags", "idx-tab-types", "idx-tab-relations", "idx-tab-sources"]
        idx_tabs_text = " ".join(str(c.render()) for c in idx_chips)
        assert "Cycle sub-tabs" not in idx_tabs_text
        assert "INDEX" not in idx_tabs_text
        assert app.query_one("#index-tabs").region.y == app.query_one("#sec-index-detail").region.y

        app.action_select_index_tab("sources")
        await pilot.pause()
        assert app.index_tab == "sources"
        app.action_select_index_tab("relations")
        await pilot.pause()
        assert app.index_tab == "relations"
        dt = app.query_one("#tag-table")
        dt_lines = "\n".join(dt.render_line(y).text for y in range(dt.size.height))
        assert "located_at" in dt_lines, f"Expected full 'located_at' without truncation in Relations table:\n{dt_lines}"
        assert "maybe_related" in dt_lines, f"Expected full 'maybe_related' without truncation in Relations table:\n{dt_lines}"
        app.action_select_index_tab("tags")
        await pilot.pause()
        assert app.index_tab == "tags"

        # 20. Verify synthetic_vault populates ep_ claims and pipeline/graph click actions work
        from model import synthetic_vault
        syn_v = synthetic_vault(50)
        assert any(n.claims for n in syn_v.notes.values()), "synthetic_vault should populate claims with ep_ sources"

        app.action_open_pipeline_stage("staging")
        await pilot.pause()
        assert app.page == "notes"
        app.action_filter_graph_tag("concept")
        await pilot.pause()
        assert app.page == "graph"
        app.action_select_graph_node("ent_lab_agent")
        assert gv.selected == "ent_lab_agent"
        app.action_open_selected_graph_note()
        await pilot.pause()
        assert app.page == "notes" and app.current == "ent_lab_agent"
        print("Test 19 & 20 passed: Index header/footer, synthetic claims, and clickable actions verified")

        # 21. Verify Text Selection is disabled across all widgets
        from textual.events import MouseMove
        from graph import GraphView
        assert app.ALLOW_SELECT is False
        assert GraphView.ALLOW_SELECT is False
        assert LocalGraphView.ALLOW_SELECT is False
        assert NewNoteModal.ALLOW_SELECT is False
        assert HelpModal.ALLOW_SELECT is False

        # Simulate mouse drag over #brand and verify no selection is created
        brand_w = app.query_one("#brand")
        await pilot.mouse_down(widget=brand_w, offset=(1, 0))
        await pilot._post_mouse_events([MouseMove], widget=brand_w, offset=(6, 0), button=1)
        await pilot.pause()
        assert app.screen._select_state is None
        assert app.screen.selections == {}
        await pilot.mouse_up(widget=brand_w, offset=(6, 0))

        # Switch to Graph and simulate mouse drag over GraphView canvas
        app.action_page("graph")
        await pilot.pause()
        gv_w = app.query_one("#graph-view", GraphView)
        await pilot.mouse_down(widget=gv_w, offset=(10, 10))
        await pilot._post_mouse_events([MouseMove], widget=gv_w, offset=(25, 20), button=1)
        await pilot.pause()
        assert app.screen._select_state is None
        assert app.screen.selections == {}
        await pilot.mouse_up(widget=gv_w, offset=(25, 20))
        print("Test 21 passed: Text Selection is disabled across VaultApp and GraphView")

        # 22. Verify Notes left sidebar background-tint is transparent & right sidebar border highlights on focus
        app.action_page("notes")
        await pilot.pause()
        tree_w = app.query_one("#file-tree")
        tree_w.focus()
        await pilot.pause()
        assert tree_w.styles.background_tint.a == 0.0
        assert tree_w.styles.border_right[0] == "solid"

        side_w = app.query_one("#note-side")
        back_w = app.query_one("#note-back")
        back_w.focus()
        await pilot.pause()
        assert side_w.styles.border_left[0] == "solid"
        assert side_w.styles.border_left[1].hex.upper() in ("#7CE0C3", "#0E9F7E")
        print("Test 22 passed: Notes sidebar background-tint transparent and right border-left accent verified")

        # 23. Verify Home Search Floating Dropdown Overlay
        app.action_page("home")
        await pilot.pause(0.2)
        search_inp = app.query_one("#home-search", Input)
        search_ol = app.query_one("#home-search-results", OptionList)
        sec_pipe = app.query_one("#sec-pipeline")
        y_before = sec_pipe.region.y

        assert search_ol.display is False
        assert search_ol.styles.overlay == "screen"

        search_inp.focus()
        await pilot.pause(0.1)
        search_inp.value = "con"
        await pilot.pause(0.1)

        assert search_ol.display is True
        assert search_ol.option_count > 0
        assert sec_pipe.region.y == y_before  # overlay: screen does not push down content!
        assert search_ol.highlighted == 0

        # Test down / up keys
        await pilot.press("down")
        await pilot.pause()
        assert search_ol.highlighted == 1
        await pilot.press("up")
        await pilot.pause()
        assert search_ol.highlighted == 0

        # Test escape clears search and hides dropdown
        await pilot.press("escape")
        await pilot.pause()
        assert search_ol.display is False
        assert search_inp.value == ""

        # Test Enter opens note and navigates to notes screen
        search_inp.value = "con"
        await pilot.pause()
        assert search_ol.display is True
        await pilot.press("enter")
        await pilot.pause()
        assert app.page == "notes"
        assert "con" in app.current
        assert search_ol.display is False
        assert search_inp.value == ""
        print("Test 23 passed: Home Search floating dropdown overlay & keyboard navigation verified")

        # 24. Verify Mint Scrollbar Colors & Search Dropdown No-Wrap Bug Fix (o -> oo -> o)
        # 24.1 Scrollbar colors
        assert app.screen.styles.scrollbar_color.hex.upper() == "#7CE0C3"
        assert app.screen.styles.scrollbar_color_hover.hex.upper() == "#BAF7E4"
        assert app.screen.styles.scrollbar_color_active.hex.upper() == "#E0FCF5"

        # 24.2 Search sequence reproduction: 'o' -> 'oo' -> 'o'
        app.action_page("home")
        await pilot.pause()
        search_inp = app.query_one("#home-search", Input)
        search_ol = app.query_one("#home-search-results", OptionList)
        search_inp.focus()
        await pilot.pause()

        # Step 1: type 'o' -> displays all 12 matching notes with border-integrated scrollbar
        search_inp.value = "o"
        await pilot.pause(0.1)
        assert search_ol.display is True
        assert search_ol.option_count == 12
        assert search_ol.show_vertical_scrollbar is True

        # Step 2: type 'oo' -> English 'No matching notes found'
        search_inp.value = "oo"
        await pilot.pause(0.1)
        assert search_ol.display is True
        assert search_ol.option_count == 1
        rendered_oo = search_ol.render_line(0).text
        assert "No matching notes found" in rendered_oo
        assert search_ol.show_vertical_scrollbar is False

        # Step 3: backspace to 'o' -> restores all 12 notes without wrapping tags
        search_inp.value = "o"
        await pilot.pause(0.1)
        assert search_ol.display is True
        assert search_ol.option_count == 12
        assert search_ol.show_vertical_scrollbar is True

        # Verify all 6 visible options are exactly 1 line each (height == 6)
        assert search_ol.size.height == 6
        lines = [search_ol.render_line(y).text for y in range(search_ol.size.height)]
        # Line 4 should contain both quarantine barrier and tags on the same line
        assert "con_quarantine_barri" in lines[4]
        assert "#concept" in lines[4] and "#pla" in lines[4]
        # Line 5 should be synthetic memory (not wrapped tag)
        assert "con_synthetic_memory" in lines[5]

        # Verify scrollbar sits directly on the right border line
        sbs = list(search_ol._arrange_scrollbars(search_ol.region))
        assert len(sbs) == 1
        sb_widget, sb_reg = sbs[0]
        assert sb_reg.x == search_ol.region.x + search_ol.region.width - 1
        assert sb_reg.y == search_ol.region.y + 1
        assert sb_reg.height == search_ol.region.height - 2

        # Step 4: Arrow navigation scrolls through notes > 6
        for _ in range(6):
            await pilot.press("down")
            await pilot.pause(0.02)
        assert search_ol.highlighted == 6
        assert search_ol.scroll_offset.y >= 1
        print("Test 24 passed: Mint scrollbar colors & Search dropdown no-wrap bug fix verified")

        # 25. Verify Graph View Mouse Drag-to-Pan & Focusable Top-Right HUD Toolbar (#graph-toolbar)
        from textual import events
        from app import GraphToolbarChip
        app.action_page("graph")
        await pilot.pause(0.3)
        gv = app.query_one("#graph-view", GraphView)
        tb = app.query_one("#graph-toolbar")

        # 25.1 HUD Toolbar widgets existence, vertical alignment & tooltips
        assert tb.display is True
        btn_fit = app.query_one("#btn-gv-fit", GraphToolbarChip)
        btn_dive = app.query_one("#btn-gv-dive", GraphToolbarChip)
        btn_layout = app.query_one("#btn-gv-layout", GraphToolbarChip)
        btn_zin = app.query_one("#btn-gv-zoom-in", GraphToolbarChip)
        btn_zout = app.query_one("#btn-gv-zoom-out", GraphToolbarChip)

        assert btn_fit.region.x == btn_dive.region.x == btn_layout.region.x == btn_zin.region.x == btn_zout.region.x
        assert btn_fit.region.y < btn_dive.region.y < btn_layout.region.y < btn_zin.region.y < btn_zout.region.y
        assert tb.region.x > gv.region.x + gv.region.width // 2

        # 25.2 Toolbar button tooltips set
        assert btn_fit.tooltip == "Fit graph"
        assert btn_dive.tooltip and "Dive" in btn_dive.tooltip
        assert btn_layout.tooltip == "Re-layout graph"
        assert btn_zin.tooltip == "Zoom in"
        assert btn_zout.tooltip == "Zoom out"

        # 25.3 Mouse Drag-to-Pan on Canvas
        cam_start = list(gv.cam)
        gv._auto_fit = True
        await pilot.mouse_down(widget=gv, offset=(40, 15))
        await pilot._post_mouse_events([events.MouseMove], widget=gv, offset=(25, 10), button=1)
        await pilot.pause(0.1)
        assert gv._is_dragging is True
        assert gv._auto_fit is False
        expected_cam_x = cam_start[0] - (-15) * (2.0 / gv.zoom)
        expected_cam_y = cam_start[1] - (-5) * (4.0 / gv.zoom)
        assert abs(gv.cam[0] - expected_cam_x) < 0.01
        assert abs(gv.cam[1] - expected_cam_y) < 0.01

        await pilot.mouse_up(widget=gv, offset=(25, 10))
        await pilot.pause(0.1)
        assert gv._is_dragging is False

        # 25.4 Toolbar Clicks: Fit button
        await pilot.click("#btn-gv-fit")
        await pilot.pause(0.2)
        assert gv._auto_fit is True

        # 25.5 Toolbar Clicks: Dive button
        first_node = next(iter(gv.vault.notes))
        gv.selected = first_node
        node_pos = gv._pos[first_node]
        await pilot.click("#btn-gv-dive")
        await pilot.pause(0.2)
        assert gv.anchor == first_node
        assert abs(gv.cam[0] - node_pos[0]) < 0.01
        assert abs(gv.cam[1] - node_pos[1]) < 0.01

        # 25.6 Toolbar Clicks: Re-layout button
        gen_before = gv._gen
        await pilot.click("#btn-gv-layout")
        await pilot.pause(0.2)
        assert gv._gen > gen_before

        # 25.6b Toolbar Clicks: Zoom In (+) & Zoom Out (−)
        z0 = gv.zoom
        await pilot.click("#btn-gv-zoom-in")
        await pilot.pause(0.1)
        assert gv.zoom > z0
        z1 = gv.zoom
        await pilot.click("#btn-gv-zoom-out")
        await pilot.pause(0.1)
        assert gv.zoom < z1

        # 25.7 Focus synchronization between Sidebar (#graph-side), GraphView, Minimap, and #graph-toolbar
        side = app.query_one("#graph-side")
        search = app.query_one("#graph-search", Input)

        # 1. When sidebar is focused:
        search.focus()
        await pilot.pause(0.2)
        assert gv.has_focus is False
        assert side.styles.border_right[0] == "solid"
        assert side.styles.border_right[1].hex.upper() in ("#7CE0C3", "#0E9F7E")
        assert tb.has_class("-canvas-focused") is False
        assert tb.styles.border_top[1].hex.upper() not in ("#7CE0C3", "#0E9F7E")

        lines_u = gv.render().split()
        map_lines_u = [line for line in lines_u if "╭─ map" in line.plain]
        if map_lines_u:
            map_span_u = [s for s in map_lines_u[0].spans if "╭─ map" in map_lines_u[0].plain[s.start:s.end]][0]
            assert map_span_u.style.color.name.lower() in ("#5a6480", "#959aa6")

        # 2. When GraphView is focused:
        gv.focus()
        await pilot.pause(0.2)
        assert gv.has_focus is True
        assert side.styles.border_right[1].hex.upper() not in ("#7CE0C3", "#0E9F7E")
        assert tb.has_class("-canvas-focused") is True
        assert tb.styles.border_top[1].hex.upper() in ("#7CE0C3", "#0E9F7E")

        lines_f = gv.render().split()
        map_lines_f = [line for line in lines_f if "╭─ map" in line.plain]
        if map_lines_f:
            map_span_f = [s for s in map_lines_f[0].spans if "╭─ map" in map_lines_f[0].plain[s.start:s.end]][0]
            assert map_span_f.style.color.name.lower() in ("#7ce0c3", "#0e9f7e")

        # 25.8 Keyboard Tab + Up/Down/Enter navigation on #graph-toolbar
        gv.focus()
        await pilot.pause(0.05)
        await pilot.press("tab")
        await pilot.pause(0.05)
        assert app.focused is btn_fit
        assert tb.styles.border_top[1].hex.upper() in ("#7CE0C3", "#0E9F7E")
        await pilot.press("down")
        await pilot.pause(0.05)
        assert app.focused is btn_dive
        await pilot.press("down")
        await pilot.pause(0.05)
        assert app.focused is btn_layout
        await pilot.press("down")
        await pilot.pause(0.05)
        assert app.focused is btn_zin
        z_kb0 = gv.zoom
        await pilot.press("enter")
        await pilot.pause(0.05)
        assert gv.zoom > z_kb0
        await pilot.press("down")
        await pilot.pause(0.05)
        assert app.focused is btn_zout
        z_kb1 = gv.zoom
        await pilot.press("enter")
        await pilot.pause(0.05)
        assert gv.zoom < z_kb1

        # 25.9 Edge Weight & Relation Badge [ relation weight ]
        # Verify brackets and relation use dim disabled style, and weight uses bold primary purple
        gv.tag_filter = frozenset()
        gv.selected = "plc_chamber_404"
        gv._auto_fit = False
        gv.zoom = 2.0
        gv.action_center()
        await pilot.pause(0.2)
        lines_badges = gv.render().split()
        badge_lines = [l for l in lines_badges if "[" in l.plain and "]" in l.plain and ("0." in l.plain or "1.00" in l.plain)]
        assert len(badge_lines) > 0, "Expected edge weight badges on canvas"
        for bl in badge_lines:
            for sp in bl.spans:
                txt = bl.plain[sp.start:sp.end]
                if "[" in txt or "]" in txt:
                    assert sp.style.color.name.lower() in ("#3a4050", "#c8c9cc")
                elif any(r in txt for r in ("located_at", "occurs_at", "targets", "related")):
                    assert sp.style.color.name.lower() in ("#3a4050", "#c8c9cc")
                    assert sp.style.italic is True
                elif any(c in txt for c in ("0.", "1.00")):
                    assert sp.style.color.name.lower() in ("#8b9cff", "#4f5bd5")
                    assert sp.style.bold is True

        print("Test 25 passed: Graph View Mouse Drag-to-Pan & Top-Right Symbol Toolbar & Focus HUD & Edge Badges verified")

        # 26. Verify Open-Source Readiness Enhancements (Gemini Review):
        #     - Custom Widgets without global monkeypatching
        #     - Tolerant Ingestion (plain Obsidian notes, H1 fallback, folder wikilinks, migrate)
        #     - Valence extension decoupling & conditional UI hiding
        #     - SQLite FTS5 Full-Text Search (claims & body BM25 + snippet)
        #     - Static Graph Exports (Mermaid, SVG, Standalone HTML)
        #     - Git-Native Governance Bridge (git_autocommit)
        import subprocess
        import tempfile
        from monkey_patches import BorderScrollMixin, VaultOptionList, VaultSelectionList, VaultTree, VaultVerticalScroll
        from model import export_html, export_mermaid, export_svg, load_vault, migrate_vault_frontmatter, parse_note_content

        # 26.1 Verify Custom Widgets inherit BorderScrollMixin and base Widget is NOT globally patched
        assert isinstance(app.query_one("#home-search-results"), VaultOptionList)
        assert isinstance(app.query_one("#file-tree"), VaultTree)
        assert isinstance(app.query_one("#note-main"), VaultVerticalScroll)
        assert isinstance(app.query_one("#tag-filter"), VaultSelectionList)
        assert BorderScrollMixin in type(app.query_one("#home-search-results")).__mro__

        # 26.2 Verify Valence extension decoupling & conditional UI display
        note_ext_val = parse_note_content(
            "---\ntitle: Cognitive Note\nextensions:\n  valence: -0.45\n---\nBody text",
            "con_ext_val",
        )
        assert note_ext_val.valence == -0.45
        note_no_val = parse_note_content(
            "---\ntitle: Academic Paper\nconfidence: 0.90\ntags: [paper, ml]\n---\nBody text",
            "academic_paper",
        )
        assert note_no_val.valence is None
        app.vault.update_note(note_no_val)
        from io import StringIO
        from rich.console import Console
        buf_no_val = StringIO()
        Console(file=buf_no_val, width=80).print(app._meta_text(note_no_val))
        meta_plain_no_val = buf_no_val.getvalue()
        assert "Valence" not in meta_plain_no_val
        assert "Tags" in meta_plain_no_val

        buf_with_val = StringIO()
        Console(file=buf_with_val, width=80).print(app._meta_text(app.vault.notes["ent_lab_agent"]))
        meta_plain_with_val = buf_with_val.getvalue()
        assert "Valence" in meta_plain_with_val

        # 26.3 Verify SQLite FTS5 Full-Text Search on note body & claims
        note_fts_target = parse_note_content(
            "---\ntitle: Plain Title\n---\nThis paragraph discusses magnetohydrodynamic plasma confinement in detail.\n"
            "- [c1] Tokamak poloidal field coils stabilize plasma (active, conf: 0.92)\n",
            "note_mhd_plasma",
        )
        app.vault.update_note(note_fts_target)
        fts_hits_body = app.vault.search("magnetohydrodynamic")
        assert any(h.note.id == "note_mhd_plasma" and h.match_field == "body" for h in fts_hits_body)
        fts_hits_claim = app.vault.search("poloidal")
        assert any(h.note.id == "note_mhd_plasma" and h.match_field == "claim" for h in fts_hits_claim)

        # Verify Home Search UI shows FTS5 body/claim match with snippet
        app.action_page("home")
        await pilot.pause()
        search_inp = app.query_one("#home-search", Input)
        search_ol = app.query_one("#home-search-results", OptionList)
        search_inp.value = "magnetohydrodynamic"
        await pilot.pause(0.1)
        assert search_ol.display is True
        assert search_ol.option_count >= 1
        assert "note_mhd_plasma" in search_ol.render_line(0).text
        search_inp.value = ""
        await pilot.pause(0.05)

        # 26.4 Verify Static Graph Exports (Mermaid, SVG, Standalone HTML)
        mmd_out = export_mermaid(app.vault, center_id="plc_chamber_404", depth=1)
        assert "```mermaid" in mmd_out and "graph LR" in mmd_out
        svg_out = export_svg(app.vault, center_id="plc_chamber_404", depth=1)
        assert "<svg" in svg_out and 'id="edge-badges"' in svg_out
        html_out = export_html(app.vault, center_id="plc_chamber_404", depth=1)
        assert "<!DOCTYPE html>" in html_out and "Schemarin 2D Graph" in html_out

        # 26.5 Verify Tolerant Ingestion, Migration & Git-Native Governance Bridge
        orig_vault = app.vault
        orig_git_autocommit = app.git_autocommit
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            try:
                root = Path(tmpdir)
                (root / "subfolder").mkdir()
                (root / "staging").mkdir()
                # Plain Obsidian-style markdown without YAML frontmatter or prefix
                (root / "subfolder" / "quantum_computing.md").write_text(
                    "# Quantum Computing Overview\nConnected to [[plain_qubits]] #physics\n",
                    encoding="utf-8",
                )
                (root / "plain_qubits.md").write_text(
                    "# Superconducting Qubits\nBacklink to [[subfolder/quantum_computing]]\n",
                    encoding="utf-8",
                )
                (root / "staging" / "cand_hypothesis.md").write_text(
                    "---\nid: cand_hypothesis\ntitle: Candidate Hypothesis\ntype: claim\ngovernance: staging\n---\nCandidate body\n",
                    encoding="utf-8",
                )

                ext_vault = load_vault(root)
                assert "quantum_computing" in ext_vault.notes
                assert ext_vault.notes["quantum_computing"].title == "Quantum Computing Overview"
                assert ext_vault.notes["quantum_computing"].type == "note"
                assert ("plain_qubits", "quantum_computing") in ext_vault.edges

                # Migrate plain files to OKF frontmatter
                migrated_count = migrate_vault_frontmatter(ext_vault)
                assert migrated_count == 2
                assert (root / "plain_qubits.md").read_text(encoding="utf-8").startswith("---\n")

                # Initialize Git repo and verify Git-Native Governance Bridge
                subprocess.run(["git", "-C", str(root), "init"], check=True, capture_output=True)
                subprocess.run(["git", "-C", str(root), "config", "user.email", "test@schemarin.local"], check=True, capture_output=True)
                subprocess.run(["git", "-C", str(root), "config", "user.name", "Schemarin Test"], check=True, capture_output=True)
                subprocess.run(["git", "-C", str(root), "add", "."], check=True, capture_output=True)
                subprocess.run(["git", "-C", str(root), "commit", "-m", "initial"], check=True, capture_output=True)

                app.vault = load_vault(root)
                app.git_autocommit = True
                app.open_note("cand_hypothesis")
                await pilot.pause()
                app.action_approve_staging()
                await pilot.pause()

                approved_note = app.vault.notes["cand_hypothesis"]
                assert approved_note.governance == "approved"
                assert approved_note.commit != ""
                git_log = subprocess.run(
                    ["git", "-C", str(root), "log", "-1", "--pretty=%s"],
                    check=True, capture_output=True, text=True,
                ).stdout.strip()
                assert git_log == "chore(vault): confirm cand_hypothesis"
            finally:
                # Detach temp vault before TemporaryDirectory cleanup so GraphView._tick doesn't recreate .schemarin/layout.json
                app.git_autocommit = orig_git_autocommit
                app.vault = orig_vault
                app.query_one(GraphView).set_vault(orig_vault)
                app._rebuild_all()
                await pilot.pause()

        print("Test 26 passed: Custom Widgets, Tolerant Ingestion, Valence Extension, SQLite FTS5, Static Exports & Git Bridge verified")

        # 27. Verify SelectionList square glyph & Screen 1 and 4 flush scrollbar geometry
        assert isinstance(app.query_one("#home"), VaultVerticalScroll)
        sbs_h = list(app.query_one("#home")._arrange_scrollbars(app.query_one("#home").region))
        for sb, reg in sbs_h:
            if getattr(sb, "vertical", False):
                assert reg.x == app.query_one("#home").region.x + app.query_one("#home").region.width - 1

        app.action_page("graph")
        await pilot.pause()
        tf = app.query_one("#tag-filter", VaultSelectionList)
        assert tf.option_count > 0
        tf_line0 = "".join(seg.text for seg in tf.render_line(0))
        assert "■" in tf_line0 and "X" not in tf_line0 and "▐" not in tf_line0

        app.action_page("tags")
        await pilot.pause(0.05)
        tt = app.query_one("#tag-table")
        itb = app.query_one("#index-table-box")
        assert tt.region.right == itb.region.right - 1  # exactly adjacent to border-right
        idx_det = app.query_one("#index-detail", VaultOptionList)
        assert idx_det.region.right == app.query_one("#index-detail-box").region.right
        print("Test 27 passed: SelectionList square glyph and Screen 1 & 4 flush scrollbars verified")

        # 28. Verify Graph h/j/k/l removal, 'a'/'A' keybinds, AIProfileModal, & Floating HUD Toggles
        from app import AIProfileModal, FloatingPaneToggle
        from textual.widgets import Select

        # 28.1 Graph h/j/k/l do nothing while arrow keys select spatially via action_nav_direction
        app.action_page("graph")
        await pilot.pause()
        gv = app.query_one("#graph-view")
        gv.focus()
        for _ in range(40):
            if gv.stats.get("settled") and gv._version == gv._drawn:
                break
            await pilot.pause(0.05)
        await pilot.pause(0.05)
        cam0 = list(gv.cam)
        await pilot.press("h", "j", "k", "l")
        await pilot.pause()
        assert list(gv.cam) == cam0, f"h/j/k/l must not pan graph camera, moved from {cam0} to {gv.cam}"
        seen_sel = {gv.selected}
        for key in ("right", "left", "up", "down"):
            await pilot.press(key)
            await pilot.pause()
            if gv.selected:
                seen_sel.add(gv.selected)
        assert len(seen_sel) >= 2, f"Arrow keys should navigate between graph nodes, saw only {seen_sel}"

        # 28.2 Floating HUD toggle on Screen 3 (Graph)
        gside = app.query_one("#graph-side")
        btn_g = app.query_one("#btn-flow-graph-side", FloatingPaneToggle)
        assert gside.display is True
        await pilot.click("#btn-flow-graph-side")
        await pilot.pause()
        assert gside.display is False
        assert "▸" in str(btn_g.render())
        await pilot.click("#btn-flow-graph-side")
        await pilot.pause()
        assert gside.display is True
        assert "◂" in str(btn_g.render())

        # 28.3 Floating HUD toggles on Screen 2 (Notes)
        app.action_page("notes")
        await pilot.pause()
        tree_w = app.query_one("#file-tree")
        side_w = app.query_one("#note-side")
        # At narrow 80x24 viewport, #note-side auto-collapses until manually toggled via FloatingPaneToggle
        assert tree_w.display is True and side_w.display is False
        await pilot.click("#btn-flow-notes-right")
        await pilot.pause()
        assert side_w.display is True
        await pilot.click("#btn-flow-notes-left")
        await pilot.pause()
        assert tree_w.display is False
        await pilot.click("#btn-flow-notes-left")
        await pilot.pause()
        assert tree_w.display is True
        await pilot.click("#btn-flow-notes-right")
        await pilot.pause()
        assert side_w.display is False
        await pilot.click("#btn-flow-notes-right")
        await pilot.pause()
        assert side_w.display is True
        await pilot.click("#btn-flow-notes-right")
        await pilot.pause()
        assert side_w.display is False

        # 28.4 Floating HUD toggle & full-width expansion on Screen 4 (Index)
        app.action_page("tags")
        await pilot.pause()
        assert len(app.query("#btn-flow-index-table")) == 0
        tbox = app.query_one("#index-table-box")
        dbox = app.query_one("#index-detail-box")
        table = app.query_one("#tag-table")
        tags_w = app.query_one("#tags").region.width
        split_col_sum = sum(col.get_render_width(table) for col in table.columns.values())

        await pilot.click("#btn-flow-index-detail")
        await pilot.pause()
        assert dbox.display is False and tbox.display is True
        assert tbox.has_class("pane-expanded")
        assert tbox.region.width == tags_w
        expanded_col_sum = sum(col.get_render_width(table) for col in table.columns.values())
        assert expanded_col_sum > split_col_sum
        assert expanded_col_sum >= tbox.region.width - 8

        await pilot.click("#btn-flow-index-detail")
        await pilot.pause()
        assert dbox.display is True and tbox.display is True
        assert not tbox.has_class("pane-expanded")

        # 28.5 Responsive Footer width compacting
        footer = app.query_one(VaultFooter)
        footer.refresh_ai_badge(width=82)
        await pilot.pause()
        new_chip = footer.query_one("#footer-btn-new")
        ai_chip = footer.query_one("#footer-btn-ai")
        help_chip = footer.query_one("#footer-btn-help")
        assert str(new_chip.render()) == "+ New"
        assert str(ai_chip.render()) == "AI"
        assert str(help_chip.render()) == "Help"
        footer.refresh_ai_badge(width=125)
        await pilot.pause()
        assert str(new_chip.render()) == "+ New Note"
        assert str(ai_chip.render()) == "AI Workbench"
        assert str(help_chip.render()) == "Help"

        # 28.6 Action bar AI Workbench opens AIAssistantModal; Staging Queue Approve approves without letter-key collisions
        from model import Note, STAGING
        staging_nid = "cand_ai_staging_check"
        app.vault.update_note(Note(
            id=staging_nid,
            title="Staging Collision Check",
            body="Provisional hypothesis to verify AI Workbench & Staging Queue toolbar actions.",
            type="claim",
            folder=STAGING,
            governance="candidate",
        ))
        app.open_note(staging_nid)
        await pilot.pause(0.05)
        await pilot.click("#btn-note-ai")
        await pilot.pause(0.1)
        from app import AIAssistantModal
        assert isinstance(app.screen, AIAssistantModal)
        await pilot.press("escape")
        await pilot.pause()
        assert len(app.screen_stack) == 1

        # Editing suppresses AI action bar so typing in #note-editor stays safe
        app.action_edit()
        await pilot.pause(0.05)
        assert app.editing_note is True
        assert app.check_action("ai_assistant", ()) is False
        app.action_cancel_edit()
        await pilot.pause(0.05)

        # Approve staging via Staging Queue bar chip
        assert app.vault.notes[staging_nid].governance in ("staging", "candidate")
        await pilot.click("#btn-stage-approve")
        await pilot.pause(0.05)
        assert app.vault.notes[staging_nid].governance == "approved"

        # 28.7 Clicking footer AI badge opens AIProfileModal, prevents Input horizontal scrollbar, and formats model names
        await pilot.click("#footer-ai-badge")
        await pilot.pause()
        assert isinstance(app.screen, AIProfileModal)
        api_inp = app.screen.query_one("#prof-api-key", Input)
        assert api_inp.styles.scrollbar_size_horizontal == 0
        await pilot.click("#btn-prof-new")
        await pilot.pause()
        save_btn = app.screen.query_one("#btn-prof-save")
        assert str(save_btn.label) == "Activate & Save"
        assert save_btn.region.width >= 19
        api_inp.value = "sk-very-long-test-key-0123456789abcdefghijklmnopqrstuvwxyz"
        assert api_inp.show_horizontal_scrollbar is False
        app.screen.query_one("#prof-name", Input).value = "Test Ollama"
        app.screen.query_one("#prof-preset", Select).value = "ollama"
        await pilot.pause()
        app.screen.query_one("#prof-model", Input).value = "llama3.2"
        await pilot.click("#btn-prof-save")
        await pilot.pause()
        assert len(app.screen_stack) == 1
        badge_after = app.query_one("#footer-ai-badge")
        assert "● Llama 3.2" in str(badge_after.render())
        assert badge_after.has_class("-mode-local")

        # Also verify Gemini preset & human-readable model display name ('Gemini 4 Hydrogen')
        app.action_page("home")
        await pilot.pause(0.2)
        await pilot.click("#footer-ai-badge")
        await pilot.pause(0.1)
        assert isinstance(app.screen, AIProfileModal)
        await pilot.click("#btn-prof-new")
        await pilot.pause(0.1)
        app.screen.query_one("#prof-name", Input).value = "Gemini Hydrogen"
        app.screen.query_one("#prof-preset", Select).value = "gemini"
        await pilot.pause(0.1)
        app.screen.query_one("#prof-model", Input).value = "gemini-4-hydrogen"
        app.screen.query_one("#prof-api-key", Input).value = "AIza-test-key"
        await pilot.click("#btn-prof-save")
        await pilot.pause(0.15)
        footer.refresh_ai_badge(width=125)
        await pilot.pause()
        assert "● Gemini 4 Hydrogen" in str(app.query_one("#footer-ai-badge").render())
        assert app.query_one("#footer-ai-badge").has_class("-mode-cloud")
        print("Test 28 passed: Graph h/j/k/l removal, Floating HUD toggles, Footer & AIProfileModal verified")

    print("=== ALL UI AND HELP TESTS PASSED! ===")


if __name__ == "__main__":
    import os
    import tempfile
    import schemarin.ai as _ai_mod

    with tempfile.TemporaryDirectory() as _tmp_dir:
        _home = Path(_tmp_dir) / ".schemarin"
        _prof = _home / "profiles.json"
        _vaults = _home / "vaults.json"
        _guide = _home / "guide_vault"
        _diary = _home / "diary_vault"
        os.environ["SCHEMARIN_PROFILES_PATH"] = str(_prof)
        os.environ["SCHEMARIN_VAULTS_PATH"] = str(_vaults)
        os.environ["SCHEMARIN_GUIDE_VAULT_PATH"] = str(_guide)
        os.environ["SCHEMARIN_DIARY_VAULT_PATH"] = str(_diary)
        _ai_mod.DEFAULT_PROFILES_PATH = _prof
        asyncio.run(test_ui_and_help_features())
