"""Regression tests for Phase 28 — Modal isolation, detached external launcher, layout & typography polish."""

from __future__ import annotations

import contextlib
from datetime import date
import os
from pathlib import Path
import subprocess
import sys
from unittest import mock

import pytest
from textual.widgets import Button, Checkbox, DataTable, Input, OptionList, Static, TextArea

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from schemarin.ai import LocalHeuristicAssistant
from schemarin.app import (
    AIProfileModal,
    ActivityCalendar,
    DayActivityItem,
    DayActivityModal,
    GraphView,
    HelpModal,
    InsertClaimModal,
    InsertLinkModal,
    SemanticSearchModal,
    VaultApp,
    VaultProfile,
    VaultProfileModal,
    _is_gui_editor_cmd,
    _launch_detached_external,
    save_vault_profiles_store,
)
from schemarin.modals import _ActionChip
from schemarin.model import Note, Vault, load_vault


PROHIBITED_EMOJIS = "↻⚙✓✎💬✖🗑⚡✔✗↩⚠"
THAI_DEPENDENT_FOLLOWERS = set("\u0e31\u0e34\u0e35\u0e36\u0e37\u0e38\u0e39\u0e47\u0e48\u0e49\u0e4a\u0e4b\u0e4c\u0e30\u0e32\u0e33\u0e45")
THAI_LEADING_VOWELS = set("\u0e40\u0e41\u0e42\u0e43\u0e44")


def _make_phase28_vault(tmp_path: Path) -> Path:
    vdir = tmp_path / "p28_vault"
    for sub in ("concept", "staging", "note", "procedure"):
        (vdir / sub).mkdir(parents=True, exist_ok=True)
    (vdir / ".schemarin" / "history").mkdir(parents=True, exist_ok=True)

    (vdir / "concept" / "con_epistemic_claims.md").write_text(
        "---\n"
        "id: con_epistemic_claims\n"
        "title: จัดระเบียบความรู้และการแสดงผลภาษาไทยแบบครบถ้วนและชัดเจน\n"
        "type: concept\n"
        "governance: confirmed\n"
        "confidence: 0.92\n"
        "pinned: true\n"
        "tags: [epistemology, claims, thai]\n"
        "---\n\n"
        "บทความทดสอบการแบ่งคำภาษาไทยและการแสดงผลลัพธ์จากคำค้นหา\n\n"
        "## Semantic Claims\n"
        "- [c1] ข้อความทดสอบการค้นหาภาษาไทยในระบบจัดเก็บโน้ต (active, conf: 0.90, src: ep_01)\n",
        encoding="utf-8",
    )
    (vdir / "staging" / "clm_staging_hypothesis.md").write_text(
        "---\n"
        "id: clm_staging_hypothesis\n"
        "title: โน้ตคัดกรองสมมติฐานและแบบจำลองที่ยังรอการตรวจสอบ\n"
        "type: claim\n"
        "governance: staging\n"
        "confidence: 0.65\n"
        "tags: [staging, review]\n"
        "links:\n"
        "  - target: con_epistemic_claims\n"
        "    relation: evaluates\n"
        "    weight: 0.80\n"
        "---\n\n"
        "รอตรวจสอบโดยผู้เชี่ยวชาญ\n",
        encoding="utf-8",
    )
    (vdir / "note" / "not_welcome_guide.md").write_text(
        "---\n"
        "id: not_welcome_guide\n"
        "title: ยินดีต้อนรับสู่ Schemarin Guide (TH)\n"
        "type: note\n"
        "governance: confirmed\n"
        "confidence: 0.95\n"
        "pinned: true\n"
        "tags: [guide, onboarding]\n"
        "links:\n"
        "  - target: con_epistemic_claims\n"
        "    relation: explains\n"
        "    weight: 0.90\n"
        "  - target: non_existent_target\n"
        "    relation: related\n"
        "    weight: 0.40\n"
        "---\n\n"
        "Welcome note body.\n",
        encoding="utf-8",
    )
    (vdir / "procedure" / "prc_daily_triage.md").write_text(
        "---\n"
        "id: prc_daily_triage\n"
        "title: ขั้นตอนทบทวนและจัดระเบียบโน้ตประจำวันอย่างต่อเนื่อง\n"
        "type: procedure\n"
        "governance: confirmed\n"
        "confidence: 0.88\n"
        "tags: [workflow, guide]\n"
        "---\n\n"
        "| Mode | Shortcut | Purpose |\n"
        "| --- | --- | --- |\n"
        "| **Edit** | `e` | **Edit** markdown directly |\n",
        encoding="utf-8",
    )
    return vdir


class TestPhase28ModalIsolationAndExternal:
    @pytest.mark.asyncio
    async def test_modal_event_isolation_prevents_prof_toast_and_bubbles(self, tmp_path: Path, monkeypatch):
        cfg_dir = tmp_path / "cfg"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr("schemarin.app._APP_CONFIG_DIR", cfg_dir, raising=False)

        vdir = _make_phase28_vault(tmp_path)
        app = VaultApp(load_vault(vdir))
        notices: list[tuple[str, str]] = []
        orig_notify = app.notify

        def _cap_notify(message: str, **kwargs) -> None:
            notices.append((str(message), str(kwargs.get("severity", "information"))))
            orig_notify(message, **kwargs)

        async with app.run_test(size=(128, 38)) as pilot:
            await pilot.pause(0.1)
            app.notify = _cap_notify
            start_page = app.page

            # 1) AIProfileModal: click profile item -> must NOT bubble to VaultApp.on_option_list_option_selected
            app.action_open_ai_profiles()
            await pilot.pause(0.1)
            assert isinstance(app.screen, AIProfileModal)
            prof_list = app.screen.query_one("#ai-prof-list", OptionList)
            if prof_list.option_count >= 1:
                prof_list.highlighted = 0
                opt = prof_list.get_option_at_index(0)
                prof_list.post_message(OptionList.OptionSelected(prof_list, opt, 0))
                await pilot.pause(0.1)
            assert not any("ยังไม่มีโน้ต" in msg for msg, _ in notices)
            assert app.page == start_page and app.current is None
            await pilot.press("escape")
            await pilot.pause(0.05)

            # 2) VaultProfileModal / SemanticSearchModal / DayActivityModal: foreign OptionSelected/Input.Submitted must not fire main handlers
            app.action_open_vault_profiles()
            await pilot.pause(0.1)
            assert isinstance(app.screen, VaultProfileModal)
            v_list = app.screen.query_one("#vault-prof-list", OptionList)
            if v_list.option_count > 0:
                v_list.post_message(OptionList.OptionSelected(v_list, v_list.get_option_at_index(0), 0))
                await pilot.pause(0.05)
            inp = app.screen.query_one("#vault-name", Input)
            inp.value = "prof_fake"
            inp.post_message(Input.Submitted(inp, "prof_fake"))
            await pilot.pause(0.05)
            assert not any("ไม่พบ" in msg or "ยังไม่มีโน้ต" in msg for msg, _ in notices)
            await pilot.press("escape")
            await pilot.pause(0.05)

            # 3) DayActivityModal
            modal = DayActivityModal(
                date(2026, 11, 21),
                [DayActivityItem("con_epistemic_claims", "Test", "2026-11-21T10:00:00", "10:00", "save")],
            )
            app.push_screen(modal)
            await pilot.pause(0.1)
            assert isinstance(app.screen, DayActivityModal)
            d_list = app.screen.query_one("#day-activity-list", OptionList)
            d_list.post_message(OptionList.OptionSelected(d_list, d_list.get_option_at_index(0), 0))
            await pilot.pause(0.05)
            assert not any("ยังไม่มีโน้ต" in msg for msg, _ in notices)

    @pytest.mark.asyncio
    async def test_updated_toast_messages_and_detached_external_launcher(self, tmp_path: Path, monkeypatch):
        vdir = _make_phase28_vault(tmp_path)
        app = VaultApp(load_vault(vdir))
        notices: list[tuple[str, str]] = []
        orig_notify = app.notify

        def _cap_notify(message: str, **kwargs) -> None:
            notices.append((str(message), str(kwargs.get("severity", "information"))))
            orig_notify(message, **kwargs)

        # Unit checks for GUI editor classifier & detached subprocess launcher
        assert _is_gui_editor_cmd(["code", "x.md"]) is True
        assert _is_gui_editor_cmd(["Code.exe", "x.md"]) is True
        assert _is_gui_editor_cmd(["code", "--wait", "x.md"]) is False
        assert _is_gui_editor_cmd(["nvim", "x.md"]) is False

        with mock.patch("schemarin.app.subprocess.Popen") as popen_mock:
            _launch_detached_external(Path("example.md"))
            popen_mock.assert_called_once()
            _, kw = popen_mock.call_args
            assert kw["stdin"] is subprocess.DEVNULL
            assert kw["stdout"] is subprocess.DEVNULL
            assert kw["stderr"] is subprocess.DEVNULL
            assert kw["close_fds"] is True
            if os.name == "nt":
                assert popen_mock.call_args[0][0][0] == "explorer.exe"
                assert kw["creationflags"] != 0
            else:
                assert kw["start_new_session"] is True

        async with app.run_test(size=(128, 38)) as pilot:
            await pilot.pause(0.1)
            app.notify = _cap_notify

            # Toast #1: action_validate_vault lists concrete issues directly
            notices.clear()
            app.action_validate_vault()
            await pilot.pause(0.05)
            assert any("vault issue(s):" in msg and "Check console/logs." not in msg for msg, _ in notices)

            # Toast #2: action_reject describes governance + .schemarin/trash backup
            notices.clear()
            app.open_note("clm_staging_hypothesis")
            await pilot.pause(0.1)
            app.action_reject_staging()
            await pilot.pause(0.1)
            assert any(
                "marked rejected & backed up in .schemarin/trash" in msg and "trash/rejected" not in msg
                for msg, _ in notices
            )

            # Toast #3: external mtime overwrite warning
            notices.clear()
            app.open_note("con_epistemic_claims")
            await pilot.pause(0.1)
            app.action_edit()
            await pilot.pause(0.1)
            note_path = vdir / "concept" / "con_epistemic_claims.md"
            cur_m = note_path.stat().st_mtime
            os.utime(note_path, (cur_m + 5, cur_m + 5))
            app._edit_start_mtime = cur_m
            app.action_save_note()
            await pilot.pause(0.1)
            assert any("File changed on disk" in msg and "backup saved in History" in msg for msg, _ in notices)
            assert not any("Saving overwritten version" in msg for msg, _ in notices)

            # Toast #4 + External Editor paths: unset EDITOR -> detached + helpful reload toast
            notices.clear()
            monkeypatch.delenv("EDITOR", raising=False)
            with mock.patch("schemarin.app._launch_detached_external") as det_mock:
                app.action_external_edit()
                det_mock.assert_called_once()
                assert det_mock.call_args[0][0] == note_path
            assert any("auto-reloads on save, or click Reload" in msg for msg, _ in notices)

            # GUI EDITOR -> detached without suspend()
            monkeypatch.setenv("EDITOR", "code")
            with mock.patch("schemarin.app._launch_detached_external") as det_mock, mock.patch.object(
                app, "suspend"
            ) as susp_mock:
                app.action_external_edit()
                det_mock.assert_called_once()
                susp_mock.assert_not_called()

            # Terminal EDITOR -> suspend() + subprocess.call + action_reload
            monkeypatch.setenv("EDITOR", "nvim")
            with mock.patch("schemarin.app.subprocess.call") as call_mock, mock.patch.object(
                app, "suspend", return_value=contextlib.nullcontext()
            ) as susp_mock, mock.patch.object(app, "action_reload") as rel_mock:
                app.action_external_edit()
                susp_mock.assert_called_once()
                call_mock.assert_called_once()
                rel_mock.assert_called_once()


class TestPhase28LayoutAndTypography:
    @pytest.mark.asyncio
    async def test_ultrawide_fullwidth_home_topbar_and_live_resize_compact(self, tmp_path: Path, monkeypatch):
        cfg_dir = tmp_path / "cfg"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr("schemarin.app._APP_CONFIG_DIR", cfg_dir, raising=False)

        vdir = _make_phase28_vault(tmp_path)
        save_vault_profiles_store(
            "th_guide",
            {"th_guide": VaultProfile(id="th_guide", name="Schemarin Guide (Sandbox)", path=str(vdir), template="guide")},
        )

        app = VaultApp(load_vault(vdir))
        app._active_vault_profile_id = "th_guide"
        async with app.run_test(size=(192, 46)) as pilot:
            await pilot.pause(0.15)
            # Topbar renders full profile name (25 chars <= max_len 28 and CSS max-width 34)
            tb_vault = str(app.query_one("#topbar-vault", _ActionChip).render())
            assert "Schemarin Guide (Sandbox)" in tb_vault

            # Main shell & full-height Right Rail proportions at 192x46
            shell = app.query_one("#home-shell")
            rail = app.query_one("#home-rail")
            assert shell.region.width >= 148
            assert shell.region.x == 2
            assert rail.region.width == 36 and rail.region.right == 192
            assert rail.styles.border_left[0] == "solid"

            # Compact Activity header: button-label-button clustered cleanly on right
            cal_hdr = app.query_one("#home-activity-header")
            cal_col = cal_hdr.parent
            assert cal_col is not None and cal_col.region.width <= 36
            prev_b = app.query_one("#btn-cal-prev")
            next_b = app.query_one("#btn-cal-next")
            assert next_b.region.x - prev_b.region.right <= 16

            # Home Search dropdown matches fluid input width (capped at 96 on ultrawide)
            search_inp = app.query_one("#home-search", Input)
            search_ol = app.query_one("#home-search-results", OptionList)
            search_inp.value = "con"
            await pilot.pause(0.1)
            assert search_ol.display is True
            assert search_inp.region.width == 96 and search_ol.region.width == 96

            # Recent column width exceeds old 36-cell cap on wide desktop
            recent = app.query_one("#recent", OptionList)
            r0 = str(recent.get_option_at_index(0).prompt)
            assert len(r0) > 36

            # Live resize transition: 110 cols activates -half on Home (rail=30) & collapses #note-side on Notes
            search_inp.value = ""
            await pilot.pause(0.05)
            app._on_viewport_resize(110)
            await pilot.pause(0.1)
            assert app.query_one("#home").has_class("-half")
            assert not app.query_one("#home").has_class("-narrow")
            assert rail.region.width == 30
            assert app.query_one("#note-side").display is False

            # Live resize down to compact 92 cols
            app._on_viewport_resize(92)
            await pilot.pause(0.1)
            assert app.query_one("#home").has_class("-narrow")
            assert app.query_one("#notes").has_class("-narrow")
            assert app.query_one("#note-side").display is False

        # Dedicated half-screen 110x32 vs standard 120x36 Notes check
        app_half = VaultApp(load_vault(vdir))
        async with app_half.run_test(size=(110, 32)) as pilot:
            app_half.open_note("con_epistemic_claims")
            await pilot.pause(0.15)
            assert app_half.query_one("#note-side").display is False
        app_120 = VaultApp(load_vault(vdir))
        async with app_120.run_test(size=(120, 36)) as pilot:
            app_120.open_note("con_epistemic_claims")
            await pilot.pause(0.15)
            assert app_120.query_one("#note-side").display is True

        # Dedicated compact mount at 92x28 verifies single-line Recent/Pinned (no 2-line wrap)
        app_narrow = VaultApp(load_vault(vdir))
        async with app_narrow.run_test(size=(92, 28)) as pilot:
            await pilot.pause(0.15)
            assert app_narrow.query_one("#home").has_class("-narrow")
            recent_n = app_narrow.query_one("#recent", OptionList)
            for idx in range(recent_n.option_count):
                prompt_str = str(recent_n.get_option_at_index(idx).prompt)
                assert "\n" not in prompt_str

            # Search at 92x28 scales down cleanly without overflow
            si = app_narrow.query_one("#home-search", Input)
            so = app_narrow.query_one("#home-search-results", OptionList)
            si.value = "การค้นหา"
            await pilot.pause(0.1)
            assert so.display is True
            assert so.region.width == si.region.width < 96
            assert so.region.right <= 92

    @pytest.mark.asyncio
    async def test_preview_bar_position_checkbox_literal_help_and_tight_modals(self, tmp_path: Path):
        vdir = _make_phase28_vault(tmp_path)
        app = VaultApp(load_vault(vdir))
        async with app.run_test(size=(128, 38)) as pilot:
            app.open_note("con_epistemic_claims")
            await pilot.pause(0.1)
            app.action_edit()
            await pilot.pause(0.1)

            # Preview keeps Save/Cancel bar pinned at bottom below claims
            await pilot.click("#btn-editor-preview-top")
            await pilot.pause(0.1)
            assert app.previewing_note is True
            ebar = app.query_one("#editor-actions-bar")
            claims_w = app.query_one("#note-claims")
            assert ebar.display is True
            assert ebar.region.y >= claims_w.region.bottom

            # Exit preview to open editor modals
            await pilot.click("#btn-editor-preview-top")
            await pilot.pause(0.1)

            # InsertLinkModal: literal ![alt](path) + tight max-height <= 22
            await pilot.click("#btn-fmt-link")
            await pilot.pause(0.1)
            assert isinstance(app.screen, InsertLinkModal)
            link_dlg = app.screen.query_one("#insert-link-dialog")
            assert link_dlg.region.height <= 22
            await pilot.click("#btn-link-mode-url")
            await pilot.pause(0.05)
            cb = app.screen.query_one("#link-url-image", Checkbox)
            assert "![alt](path)" in str(cb.label)
            await pilot.press("escape")
            await pilot.pause(0.05)

            # InsertClaimModal: tight max-height <= 19
            await pilot.click("#btn-fmt-claim")
            await pilot.pause(0.1)
            assert isinstance(app.screen, InsertClaimModal)
            assert app.screen.query_one("#insert-claim-dialog").region.height <= 19
            await pilot.press("escape")
            await pilot.pause(0.05)

            # DayActivityModal shrinks for 1 item
            app.push_screen(
                DayActivityModal(
                    date(2026, 11, 21),
                    [DayActivityItem("con_epistemic_claims", "One note", "2026-11-21T10:00:00", "10:00", "save")],
                )
            )
            await pilot.pause(0.1)
            assert isinstance(app.screen, DayActivityModal)
            assert app.screen.query_one("#day-activity-dialog").region.height < 20
            await pilot.press("escape")
            await pilot.pause(0.05)

            # HelpModal updated shortcuts & wrapping
            app.action_help()
            await pilot.pause(0.1)
            assert isinstance(app.screen, HelpModal)
            row_texts = [str(w.render()) for w in app.screen.query(".help-row")]
            assert any("Arrows ↑↓←→" in t for t in row_texts)
            assert any("Header Undo/Redo/Find/Preview + Save, Cancel & Ext" in t for t in row_texts)

        # Narrow 80x24 safety check for modals
        app80 = VaultApp(load_vault(vdir))
        async with app80.run_test(size=(80, 24)) as pilot:
            app80.open_note("con_epistemic_claims")
            await pilot.pause(0.1)
            app80.action_edit()
            await pilot.pause(0.1)
            for opener, dlg_id, btn_id in (
                ("#btn-fmt-link", "#insert-link-dialog", "#btn-link-insert"),
                ("#btn-fmt-claim", "#insert-claim-dialog", "#btn-claim-insert"),
            ):
                await pilot.click(opener)
                await pilot.pause(0.1)
                dlg = app80.screen.query_one(dlg_id)
                btn = app80.screen.query_one(btn_id, Button)
                assert dlg.region.bottom <= 24 and btn.region.bottom <= 24
                await pilot.press("escape")
                await pilot.pause(0.05)

    @pytest.mark.asyncio
    async def test_thai_meta_wrap_and_search_snippets_no_broken_vowels(self, tmp_path: Path):
        vdir = _make_phase28_vault(tmp_path)
        vault = load_vault(vdir)

        # Thai FTS5 search snippets must not break before leading vowels
        hits = vault.search("ระบบจัดเก็บโน้ต", limit=5)
        assert hits and hits[0].snippet
        assert hits[0].snippet[0] not in THAI_DEPENDENT_FOLLOWERS

        app = VaultApp(vault)
        async with app.run_test(size=(128, 38)) as pilot:
            app.open_note("con_epistemic_claims")
            await pilot.pause(0.15)
            meta_w = app.query_one("#note-meta", Static)
            lines = [meta_w.render_line(y).text for y in range(meta_w.region.height)]
            right_col_vals = [ln[12:].strip() for ln in lines if ln[12:].strip()]
            for val in right_col_vals:
                # Star never alone on its own line; no line starts with Thai following dependent vowel
                assert val != "★", f"Orphan star on its own line: {lines!r}"
                assert val[0] not in THAI_DEPENDENT_FOLLOWERS, f"Broken Thai vowel start: {val!r}"
                assert val[-1] not in THAI_LEADING_VOWELS, f"Orphan Thai leading vowel at line end: {val!r}"

    @pytest.mark.asyncio
    async def test_graph_minimap_index_elastic_heuristic_and_clean_symbols(self, tmp_path: Path):
        vdir = _make_phase28_vault(tmp_path)
        # Add 22-char note IDs for Index Relations width test
        (vdir / "concept" / "con_long_source_node_x.md").write_text(
            "---\n"
            "id: con_long_source_node_x\n"
            "title: Long Source\n"
            "type: concept\n"
            "governance: confirmed\n"
            "confidence: 0.9\n"
            "links:\n"
            "  - target: con_long_target_node_y\n"
            "    relation: supports\n"
            "    weight: 0.91\n"
            "---\n\nBody.\n",
            encoding="utf-8",
        )
        (vdir / "concept" / "con_long_target_node_y.md").write_text(
            "---\n"
            "id: con_long_target_node_y\n"
            "title: Long Target\n"
            "type: concept\n"
            "governance: confirmed\n"
            "confidence: 0.8\n"
            "---\n\nBody.\n",
            encoding="utf-8",
        )
        vault = load_vault(vdir)

        # Heuristic summary cleans GFM separator lines and pipes
        assistant = LocalHeuristicAssistant()
        res = assistant.summarize_note(vault.notes["prc_daily_triage"])
        assert "---" not in res.summary
        assert "**" not in res.summary
        assert "|" not in res.summary

        # Prohibited emojis check across all schemarin/*.py files
        for pyf in sorted((REPO_ROOT / "schemarin").glob("*.py")):
            src = pyf.read_text(encoding="utf-8")
            bad = [ch for ch in PROHIBITED_EMOJIS if ch in src]
            assert not bad, f"{pyf.name} contains prohibited emoji(s): {bad!r}"

        app = VaultApp(vault)
        async with app.run_test(size=(164, 40)) as pilot:
            # Index split view elastic column expansion + wide Relations IDs
            app.action_page("tags")
            await pilot.pause(0.15)
            tbl = app.query_one("#tag-table", DataTable)
            cols = list(tbl.columns.values())
            assert any(not c.auto_width and c.width > 12 for c in cols)
            split_sum = sum(c.get_render_width(tbl) for c in tbl.columns.values())
            await pilot.click("#btn-flow-index-detail")
            await pilot.pause(0.15)
            expanded_sum = sum(c.get_render_width(tbl) for c in tbl.columns.values())
            assert expanded_sum > split_sum
            await pilot.click("#btn-flow-index-detail")
            await pilot.pause(0.1)

            app.action_select_index_tab("relations")
            await pilot.pause(0.15)
            app._update_index_detail("supports")
            await pilot.pause(0.05)
            detail = app.query_one("#index-detail", OptionList)
            rel_texts = [str(detail.get_option_at_index(i).prompt) for i in range(detail.option_count)]
            assert any("con_long_source_node_x" in t and "con_long_target_node_y" in t for t in rel_texts)

            # Graph minimap border integrity when node sits near bottom-right corner
            app.action_page("graph")
            await pilot.pause(0.15)
            gv = app.query_one("#graph-view", GraphView)
            gv.selected = "con_long_source_node_x"
            gv._pos["con_long_source_node_x"] = (gv.cam[0] + (gv.size.width / 2 - 22) / max(0.1, gv.zoom), gv.cam[1] + (gv.size.height / 2 - 4) / max(0.1, gv.zoom))
            gv._version += 1
            gv.refresh()
            await pilot.pause(0.1)
            bottom_lines = [gv.render_line(y).text for y in range(max(0, gv.region.height - 9), gv.region.height)]
            assert any("╭" in ln and "╮" in ln and "map" in ln for ln in bottom_lines)
            assert any("╰" in ln and "╯" in ln for ln in bottom_lines)
