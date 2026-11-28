"""Tests for Phase 27 — Monthly Activity Calendar, DayActivityModal & Editor Safety."""

from __future__ import annotations

from datetime import date, datetime, timedelta
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
from textual.widgets import Button, Checkbox, Input, OptionList, Select, Static, TextArea
from textual.widgets.text_area import Selection as TextSelection

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from schemarin.app import (
    ActivityCalendar,
    ConfirmActionModal,
    DayActivityItem,
    DayActivityModal,
    InsertLinkModal,
    VaultApp,
    collect_vault_daily_activity,
    compute_activity_streak,
    find_text_matches,
    list_vault_assets,
)
from schemarin.history import _collect_git_daily_activity
from schemarin.modals import _ActionChip
from schemarin.model import Note, Vault, load_vault


def _make_sample_vault(tmp_path: Path) -> Path:
    vdir = tmp_path / "vault"
    (vdir / "note").mkdir(parents=True)
    (vdir / "concept").mkdir(parents=True)
    (vdir / "assets").mkdir(parents=True)
    (vdir / ".schemarin" / "history" / "not_alpha").mkdir(parents=True)
    (vdir / ".git").mkdir(parents=True)
    (vdir / ".obsidian").mkdir(parents=True)
    (vdir / "assets" / "diagram.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (vdir / "assets" / "data.csv").write_text("k,v\na,1\n", encoding="utf-8")
    (vdir / ".git" / "secret.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (vdir / ".obsidian" / "workspace.json").write_text("{}", encoding="utf-8")

    (vdir / "note" / "not_alpha.md").write_text(
        "---\n"
        "id: not_alpha\n"
        "title: Alpha Draft Note\n"
        "type: note\n"
        "tags: [testing]\n"
        "confidence: 0.85\n"
        "governance: active\n"
        "---\n\n"
        "# Alpha Draft Note\n\n"
        "Alpha needle line one.\n"
        "Second needle ALPHA line two.\n"
        "Third needle line three.\n",
        encoding="utf-8",
    )
    (vdir / "concept" / "con_beta.md").write_text(
        "---\n"
        "id: con_beta\n"
        "title: Beta Concept\n"
        "type: concept\n"
        "tags: [testing]\n"
        "confidence: 0.80\n"
        "governance: active\n"
        "---\n\n"
        "# Beta Concept\n\n"
        "Concept target for navigation.\n",
        encoding="utf-8",
    )
    return vdir


def _widget_plain_text(widget: Static) -> str:
    content = widget.render()
    return getattr(content, "plain", str(content))


class TestPhase27ActivityAggregationAndStreak:
    def test_collect_activity_merges_history_mtime_skips_baseline_and_dedups(self, tmp_path: Path):
        vdir = _make_sample_vault(tmp_path)
        today = date.today()
        yesterday = today - timedelta(days=1)

        idx_path = vdir / ".schemarin" / "history" / "not_alpha" / "index.json"
        idx_path.write_text(
            json.dumps(
                [
                    {
                        "note_id": "not_alpha",
                        "timestamp": f"{yesterday.isoformat()} 08:00:00",
                        "reason": "baseline",
                    },
                    {
                        "note_id": "not_alpha",
                        "timestamp": f"{today.isoformat()} 09:15:00",
                        "reason": "save",
                    },
                    {
                        "note_id": "not_deleted_old",
                        "timestamp": f"{today.isoformat()} 07:30:00",
                        "reason": "delete",
                    },
                ]
            ),
            encoding="utf-8",
        )

        vault = load_vault(vdir)
        vault.notes["not_alpha"].mtime = datetime.combine(today, datetime.min.time()).replace(hour=14, minute=20).timestamp()
        vault.notes["con_beta"].mtime = datetime.combine(today, datetime.min.time()).replace(hour=16, minute=45).timestamp()

        activity = collect_vault_daily_activity(vault, include_git=False)

        assert yesterday not in activity, "baseline-only day must be ignored"
        today_items = activity[today]
        ids = [it.note_id for it in today_items]
        assert ids == ["con_beta", "not_alpha", "not_deleted_old"]
        alpha_item = next(it for it in today_items if it.note_id == "not_alpha")
        assert alpha_item.reason == "save"
        assert alpha_item.time_hhmm == "14:20"
        assert alpha_item.exists_in_vault is True
        deleted_item = next(it for it in today_items if it.note_id == "not_deleted_old")
        assert deleted_item.exists_in_vault is False

    def test_compute_activity_streak_variants(self):
        today = date(2026, 6, 15)
        item = [DayActivityItem("n1", "N1", "2026-06-15 10:00:00", "10:00", "save", True)]
        assert compute_activity_streak({}, today=today) == 0
        # Today + yesterday + day before = 3
        assert (
            compute_activity_streak(
                {today: item, today - timedelta(days=1): item, today - timedelta(days=2): item},
                today=today,
            )
            == 3
        )
        # Grace: today empty, yesterday + day before = 2
        assert (
            compute_activity_streak(
                {today - timedelta(days=1): item, today - timedelta(days=2): item},
                today=today,
            )
            == 2
        )
        # Gap: neither today nor yesterday -> 0
        assert (
            compute_activity_streak(
                {today - timedelta(days=2): item, today - timedelta(days=3): item},
                today=today,
            )
            == 0
        )

    def test_git_daily_activity_uses_mtime_cache(self, tmp_path: Path, monkeypatch):
        git_bin = shutil.which("git")
        if git_bin is None:
            pytest.skip("git CLI required for _collect_git_daily_activity test")
        repo = tmp_path / "git_vault"
        (repo / "note").mkdir(parents=True)
        note_file = repo / "note" / "not_git.md"
        note_file.write_text(
            "---\nid: not_git\ntitle: Git Note\ntype: note\ngovernance: active\n---\n\n# Git Note\n",
            encoding="utf-8",
        )
        subprocess.run([git_bin, "init"], cwd=repo, check=True, capture_output=True)
        subprocess.run(
            [
                git_bin,
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.com",
                "add",
                ".",
            ],
            cwd=repo,
            check=True,
            capture_output=True,
        )
        subprocess.run(
            [
                git_bin,
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.com",
                "commit",
                "-m",
                "initial note commit",
            ],
            cwd=repo,
            check=True,
            capture_output=True,
        )

        vault = load_vault(repo)
        calls = 0
        real_run = subprocess.run

        def _counting_run(*args, **kwargs):
            nonlocal calls
            calls += 1
            return real_run(*args, **kwargs)

        monkeypatch.setattr("schemarin.history.subprocess.run", _counting_run)

        first = _collect_git_daily_activity(vault)
        second = _collect_git_daily_activity(vault)
        assert calls == 1, "Second call with unchanged .git HEAD mtimes must hit cache"
        assert first == second
        assert any(nid == "not_git" for (_, nid) in first)


class TestPhase27HomeCalendarAndModal:
    @pytest.mark.asyncio
    async def test_home_calendar_replaces_commit_navigates_and_opens_day_modal(self, tmp_path: Path):
        vdir = _make_sample_vault(tmp_path)
        vault = load_vault(vdir)
        today = date.today()
        base_ts = datetime.combine(today, datetime.min.time()).replace(hour=11, minute=30).timestamp()
        vault.notes["not_alpha"].mtime = base_ts
        vault.notes["con_beta"].mtime = base_ts + 1200

        app = VaultApp(vault=vault)
        async with app.run_test(size=(128, 38)) as pilot:
            await pilot.pause(0.15)

            assert len(app.query("#home-commit")) == 0
            home_cols = list(app.query_one("#home-cols").children)
            assert len(home_cols) == 2
            home_rail = app.query_one("#home-rail")
            cal = app.query_one("#home-activity", ActivityCalendar)
            assert cal in home_rail.query("#home-activity")

            month_lbl = app.query_one("#home-activity-month", Static)
            btn_prev = app.query_one("#btn-cal-prev", _ActionChip)
            btn_next = app.query_one("#btn-cal-next", _ActionChip)
            cur_month_text = cal.month_label()
            assert _widget_plain_text(month_lbl) == cur_month_text
            assert btn_next.disabled is True

            await pilot.click("#btn-cal-prev")
            await pilot.pause(0.1)
            assert cal.month_label() != cur_month_text
            assert btn_next.disabled is False

            await pilot.click("#btn-cal-next")
            await pilot.pause(0.1)
            assert cal.month_label() == cur_month_text
            assert btn_next.disabled is True

            # Date-independent arrow key navigation within active month
            cur_y, cur_m = cal.view_year, cal.view_month
            month_days = [
                d
                for week in ActivityCalendar._CAL_OBJ.monthdatescalendar(cur_y, cur_m)
                for d in week
                if d.month == cur_m
            ]
            # Pick a Wednesday not in first/last week when possible
            mid_wed = next(d for d in month_days if d.weekday() == 2 and 8 <= d.day <= 21)
            cal.selected_day = mid_wed
            cal.focus()
            await pilot.pause(0.05)

            await pilot.press("left")
            assert cal.selected_day == mid_wed - timedelta(days=1)
            await pilot.press("right")
            assert cal.selected_day == mid_wed
            await pilot.press("up")
            assert cal.selected_day == mid_wed - timedelta(days=7)
            await pilot.press("down")
            assert cal.selected_day == mid_wed

            # Left from a Monday escapes to #home-pinned
            first_mon = next(d for d in month_days if d.weekday() == 0)
            cal.selected_day = first_mon
            await pilot.press("left")
            assert app.focused is app.query_one("#home-pinned")

            # Up from top week escapes upward out of calendar
            top_day = month_days[0]
            cal.selected_day = top_day
            cal.focus()
            await pilot.pause(0.05)
            await pilot.press("up")
            assert app.focused is not cal

            # Empty day activation does not open DayActivityModal
            empty_day = next((d for d in month_days if not cal.activity.get(d)), None)
            if empty_day is not None:
                cal.selected_day = empty_day
                cal.focus()
                await pilot.press("enter")
                await pilot.pause(0.1)
                assert not isinstance(app.screen, DayActivityModal)

            # Click actual cell hitbox for `today` -> opens DayActivityModal & opens note
            cal.selected_day = month_days[0]
            cal.focus()
            await pilot.pause(0.05)
            _ = cal.render()
            today_rc = next(rc for rc, d in cal._cell_hitboxes.items() if d == today)
            ry, col = today_rc
            await pilot.click("#home-activity", offset=(col * 3 + 1, ry))
            await pilot.pause(0.15)
            assert isinstance(app.screen, DayActivityModal)

            ol = app.screen.query_one("#day-activity-list", OptionList)
            assert ol.option_count >= 2
            # Second click/open opens highlighted note (con_beta was newer mtime)
            await pilot.click("#btn-day-open")
            await pilot.pause(0.15)
            assert app.page == "notes"
            assert app.current == "con_beta"

    @pytest.mark.asyncio
    async def test_calendar_and_day_modal_fit_narrow_80x24(self, tmp_path: Path):
        vdir = _make_sample_vault(tmp_path)
        vault = load_vault(vdir)
        today = date.today()
        now_ts = datetime.combine(today, datetime.min.time()).replace(hour=12, minute=0).timestamp()
        vault.notes["not_alpha"].mtime = now_ts
        vault.notes["con_beta"].mtime = now_ts + 60

        app = VaultApp(vault=vault)
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause(0.15)
            cal = app.query_one("#home-activity", ActivityCalendar)
            assert cal.region.width >= 20
            assert cal.region.right <= 80
            assert cal.region.height <= 10
            cal.scroll_visible(animate=False)
            await pilot.pause(0.05)

            cal.selected_day = today
            cal.focus()
            await pilot.press("enter")
            await pilot.pause(0.15)
            assert isinstance(app.screen, DayActivityModal)
            dlg = app.screen.query_one("#day-activity-dialog")
            btn_open = app.screen.query_one("#btn-day-open", Button)
            assert dlg.region.right <= 80
            assert dlg.region.bottom <= 24
            assert btn_open.region.bottom <= 24


class TestPhase27UnsavedGuardAndEditorControls:
    @pytest.mark.asyncio
    async def test_unsaved_draft_guard_dirty_indicator_and_modal_actions(self, tmp_path: Path):
        vdir = _make_sample_vault(tmp_path)
        vault = load_vault(vdir)
        app = VaultApp(vault=vault)

        async with app.run_test(size=(128, 38)) as pilot:
            await pilot.pause(0.15)
            app.open_note("not_alpha")
            await pilot.pause(0.1)

            # 1. Clean edit -> Cancel exits immediately without ConfirmActionModal
            app.action_edit()
            await pilot.pause(0.1)
            assert app.editing_note is True
            assert app._has_unsaved_editor_changes() is False

            # Undo right after entering edit must NOT wipe loaded note text
            await pilot.click("#btn-editor-undo")
            await pilot.pause(0.05)
            ed = app.query_one("#note-editor", TextArea)
            assert "Alpha Draft Note" in ed.text

            await pilot.click("#btn-editor-cancel")
            await pilot.pause(0.1)
            assert app.editing_note is False
            assert len(app.screen_stack) == 1

            # 2. Dirty edit -> '*' indicator while badge stays EDITING
            app.action_edit()
            await pilot.pause(0.1)
            ed = app.query_one("#note-editor", TextArea)
            ed.focus()
            ed.insert("\nUnsaved paragraph.\n")
            await pilot.pause(0.1)
            assert app._has_unsaved_editor_changes() is True
            sec_body = app.query_one("#sec-body", Static)
            badge = app.query_one("#note-editing-badge", Static)
            assert "*" in _widget_plain_text(sec_body)
            assert _widget_plain_text(badge).strip() == "EDITING"

            # Guard blocks New Note and Vault Profiles while dirty
            app.action_new_note()
            await pilot.pause(0.05)
            assert len(app.screen_stack) == 1
            app.action_open_vault_profiles()
            await pilot.pause(0.05)
            assert len(app.screen_stack) == 1

            # 3. Esc pushes ConfirmActionModal; cancelling modal keeps draft & focus
            await pilot.press("escape")
            await pilot.pause(0.1)
            assert isinstance(app.screen, ConfirmActionModal)
            await pilot.click("#btn-confirm-cancel")
            await pilot.pause(0.1)
            assert app.editing_note is True
            assert "Unsaved paragraph." in ed.text
            assert app.focused is ed

            # 4. open_note while dirty pushes ConfirmActionModal; confirming switches cleanly
            app.open_note("con_beta")
            await pilot.pause(0.1)
            assert isinstance(app.screen, ConfirmActionModal)
            await pilot.click("#btn-confirm-ok")
            await pilot.pause(0.15)
            assert app.current == "con_beta"
            assert app.editing_note is False
            assert len(app.screen_stack) == 1

            # 5. AI draft helper marks draft dirty immediately
            alpha = app.vault.notes["not_alpha"]
            app.open_note("not_alpha")
            await pilot.pause(0.1)
            app.open_note_editor_with_draft(alpha, "# Alpha Draft Note\n\nAI rewritten body.\n", label="AI Draft")
            await pilot.pause(0.1)
            assert app.editing_note is True
            assert app._has_unsaved_editor_changes() is True
            assert "*" in _widget_plain_text(app.query_one("#sec-body", Static))

            # Clean discard via confirm on Cancel
            await pilot.click("#btn-editor-cancel")
            await pilot.pause(0.1)
            assert isinstance(app.screen, ConfirmActionModal)
            await pilot.click("#btn-confirm-ok")
            await pilot.pause(0.1)
            assert app.editing_note is False

    @pytest.mark.asyncio
    async def test_pure_markdown_bar_header_undo_redo_and_find_replace(self, tmp_path: Path):
        vdir = _make_sample_vault(tmp_path)
        vault = load_vault(vdir)
        app = VaultApp(vault=vault)

        async with app.run_test(size=(128, 38)) as pilot:
            await pilot.pause(0.15)
            app.open_note("not_alpha")
            await pilot.pause(0.1)
            app.action_edit()
            await pilot.pause(0.1)

            # Verify #editor-format-bar is 100% pure Markdown/OKF (no undo/redo/find inside it)
            fbar = app.query_one("#editor-format-bar")
            fmt_ids = [w.id for w in fbar.query(_ActionChip)]
            expected_md_ids = [
                "btn-fmt-bold",
                "btn-fmt-italic",
                "btn-fmt-heading",
                "btn-fmt-h1",
                "btn-fmt-h2",
                "btn-fmt-h3",
                "btn-fmt-h4",
                "btn-fmt-h5",
                "btn-fmt-h6",
                "btn-fmt-h-close",
                "btn-fmt-link",
                "btn-fmt-list",
                "btn-fmt-code",
                "btn-fmt-quote",
                "btn-fmt-hr",
                "btn-fmt-table",
                "btn-fmt-claim",
            ]
            assert fmt_ids == expected_md_ids

            hdr = app.query_one("#note-body-header")
            for hid in ("btn-editor-undo", "btn-editor-redo", "btn-editor-find", "btn-editor-preview-top"):
                w = hdr.query_one(f"#{hid}")
                assert w.display is True

            # Selecting word -> click ⌕ pre-fills Find & opens 2-row Find bar
            ed = app.query_one("#note-editor", TextArea)
            lines = ed.text.split("\n")
            row_idx = next(i for i, ln in enumerate(lines) if "Alpha needle line one." in ln)
            col0 = lines[row_idx].index("needle")
            ed.selection = TextSelection((row_idx, col0), (row_idx, col0 + 6))
            await pilot.click("#btn-editor-find")
            await pilot.pause(0.1)

            find_bar = app.query_one("#editor-find-bar")
            assert find_bar.display is True
            find_inp = app.query_one("#editor-find-input", Input)
            assert find_inp.value == "needle"
            assert app.focused is find_inp
            count_lbl = app.query_one("#editor-find-count", Static)
            assert _widget_plain_text(count_lbl) == "1/3"

            # Step Next / Prev
            await pilot.click("#btn-find-next")
            await pilot.pause(0.05)
            assert _widget_plain_text(count_lbl) == "2/3"
            await pilot.click("#btn-find-prev")
            await pilot.pause(0.05)
            assert _widget_plain_text(count_lbl) == "1/3"

            # Case-sensitive search ("ALPHA" vs "alpha")
            find_inp.value = "ALPHA"
            await pilot.pause(0.05)
            assert _widget_plain_text(count_lbl).endswith("/5")
            await pilot.click("#btn-find-case")
            await pilot.pause(0.05)
            assert app.query_one("#btn-find-case").has_class("-active")
            assert _widget_plain_text(count_lbl) == "1/1"
            await pilot.click("#btn-find-case")
            await pilot.pause(0.05)

            # Single Replace then atomic Replace All + 1-click Undo + Redo
            find_inp.value = "needle"
            await pilot.pause(0.05)
            assert _widget_plain_text(count_lbl) == "1/3"
            repl_inp = app.query_one("#editor-replace-input", Input)
            repl_inp.value = "beacon"
            await pilot.click("#btn-find-replace")
            await pilot.pause(0.05)
            assert ed.text.count("beacon") == 1
            assert ed.text.count("needle") == 2

            await pilot.click("#btn-find-replace-all")
            await pilot.pause(0.05)
            assert ed.text.count("beacon") == 3
            assert ed.text.count("needle") == 0

            # 1 click Undo reverts entire Replace All batch back to 2 needles / 1 beacon
            await pilot.click("#btn-editor-undo")
            await pilot.pause(0.05)
            assert ed.text.count("needle") == 2
            assert ed.text.count("beacon") == 1

            # 1 click Redo restores Replace All batch
            await pilot.click("#btn-editor-redo")
            await pilot.pause(0.05)
            assert ed.text.count("beacon") == 3

            # Live Preview hides Undo/Redo/Find chips
            app.previewing_note = True
            await pilot.pause(0.05)
            assert app.query_one("#btn-editor-undo").display is False
            assert app.query_one("#btn-editor-redo").display is False
            assert app.query_one("#btn-editor-find").display is False
            assert app.query_one("#editor-find-bar").display is False
            app.previewing_note = False
            await pilot.pause(0.05)
            assert app.query_one("#btn-editor-find").display is True

            # Esc precedence: re-open Find, then Esc closes Find bar & refocuses editor WITHOUT discard modal
            await pilot.click("#btn-editor-find")
            await pilot.pause(0.05)
            assert find_bar.display is True
            find_inp.focus()
            await pilot.pause(0.05)
            await pilot.press("escape")
            await pilot.pause(0.1)
            assert find_bar.display is False
            assert app.editing_note is True
            assert len(app.screen_stack) == 1
            assert app.focused is ed


class TestPhase27AssetPickerAndGuardrails:
    def test_list_vault_assets_prioritizes_assets_and_ignores_hidden_and_md(self, tmp_path: Path):
        vdir = _make_sample_vault(tmp_path)
        (vdir / "docs").mkdir()
        (vdir / "docs" / "extra.pdf").write_bytes(b"%PDF-1.4")
        vault = load_vault(vdir)

        assets = list_vault_assets(vault)
        assert assets == ["assets/data.csv", "assets/diagram.png", "docs/extra.pdf"]
        assert all(not p.endswith(".md") for p in assets)
        assert all(".git" not in p and ".obsidian" not in p and ".schemarin" not in p for p in assets)

    @pytest.mark.asyncio
    async def test_insert_link_modal_mode2_asset_picker_within_80x24(self, tmp_path: Path):
        vdir = _make_sample_vault(tmp_path)
        vault = load_vault(vdir)
        app = VaultApp(vault=vault)

        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause(0.15)
            captured: list[str | None] = []
            app.push_screen(InsertLinkModal(vault=vault), captured.append)
            await pilot.pause(0.1)

            modal = app.screen
            assert isinstance(modal, InsertLinkModal)
            await pilot.click("#btn-link-mode-url")
            await pilot.pause(0.1)

            sel = modal.query_one("#link-url-select", Select)
            assert sel.display is True
            sel.value = "assets/diagram.png"
            await pilot.pause(0.1)

            assert modal.query_one("#link-url-href", Input).value == "assets/diagram.png"
            assert modal.query_one("#link-url-text", Input).value == "diagram"
            assert modal.query_one("#link-url-image", Checkbox).value is True
            assert "![diagram](assets/diagram.png)" in _widget_plain_text(modal.query_one("#link-preview", Static))

            btn_insert = modal.query_one("#btn-link-insert", Button)
            assert btn_insert.region.bottom <= 24
            await pilot.click("#btn-link-insert")
            await pilot.pause(0.1)
            assert captured == ["![diagram](assets/diagram.png)"]

    def test_find_text_matches_case_and_multiline_and_no_forbidden_emojis(self):
        matches = find_text_matches("Foo bar foo\nFOO baz", "foo", case_sensitive=False)
        assert matches == [((0, 0), (0, 3)), ((0, 8), (0, 11)), ((1, 0), (1, 3))]
        cs_matches = find_text_matches("Foo bar foo\nFOO baz", "foo", case_sensitive=True)
        assert cs_matches == [((0, 8), (0, 11))]

        forbidden = set("↻⚙✓✎💬✖🗑⚡✔✗↩⚠")
        for py_file in (REPO_ROOT / "schemarin").glob("*.py"):
            txt = py_file.read_text(encoding="utf-8")
            bad = forbidden.intersection(txt)
            assert not bad, f"{py_file.name} contains forbidden emojis: {bad}"

        allowed_basic = {"enter", "space", "escape", "up", "down", "left", "right", "tab", "shift+tab"}
        for b in ActivityCalendar.BINDINGS:
            assert b.key in allowed_basic
        for b in DayActivityModal.BINDINGS:
            assert b.key in allowed_basic
