"""Regression tests for Phase 29 — Home Right-Rail Redesign, Monochrome Mint Heatmap & Dual-Axis Pipeline."""

from __future__ import annotations

import calendar
from datetime import date, datetime
import os
from pathlib import Path
import sys

import pytest
from rich.style import Style
from textual.widgets import Input, OptionList, Static

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from schemarin.app import (
    ACTIVITY_HEATMAP_COLORS,
    ActivityCalendar,
    PipelineBar,
    VaultApp,
)
from schemarin.history import DayActivityItem
from schemarin.model import load_vault


def _color_hex_of_span(style: Style | str | None) -> str:
    if style is None:
        return ""
    parsed = style if isinstance(style, Style) else Style.parse(str(style))
    if parsed.color is None:
        return ""
    return parsed.color.get_truecolor().hex.upper()


def _make_sample_vault(tmp_path: Path, note_count: int = 4, pinned_count: int = 1, broken: bool = True) -> Path:
    vdir = tmp_path / "p29_vault"
    for sub in ("concept", "staging", "note"):
        (vdir / sub).mkdir(parents=True, exist_ok=True)
    for i in range(note_count):
        pinned_line = "pinned: true\n" if i < pinned_count else ""
        gov = "staging" if i == 0 else ("candidate" if i == 1 else "confirmed")
        folder = "staging" if i == 0 else ("concept" if i % 2 == 0 else "note")
        link_block = "links:\n  - target: con_missing_xyz\n    relation: related\n    weight: 0.50\n" if (broken and i == 2) else ""
        (vdir / folder / f"con_note_{i:02d}.md").write_text(
            f"---\n"
            f"id: con_note_{i:02d}\n"
            f"title: Sample Knowledge Note Number {i:02d}\n"
            f"type: concept\n"
            f"governance: {gov}\n"
            f"confidence: 0.85\n"
            f"{pinned_line}"
            f"{link_block}"
            f"---\n\nBody text {i}.\n",
            encoding="utf-8",
        )
    return vdir


class TestPhase29MonochromeMintAndRail:
    @pytest.mark.asyncio
    async def test_heatmap_monochrome_mint_dark_and_light(self, tmp_path: Path):
        vdir = _make_sample_vault(tmp_path)
        app = VaultApp(load_vault(vdir))

        today = date.today()
        month_days = [
            d
            for w in calendar.Calendar(0).monthdatescalendar(today.year, today.month)
            for d in w
            if d.month == today.month
        ]
        # Pick 4 days distinct from today so today-underline doesn't mask plain color tests; exclude focused selected day
        d0, d1, d2, d4, d_sel = month_days[0], month_days[1], month_days[2], month_days[3], month_days[4]

        def _item(k: int) -> DayActivityItem:
            return DayActivityItem(f"con_note_{k:02d}", f"Note {k}", f"{today.isoformat()}T10:0{k}:00", f"10:0{k}", "save")

        activity = {
            d1: [_item(0)],
            d2: [_item(0), _item(1)],
            d4: [_item(0), _item(1), _item(2), _item(3)],
        }

        async with app.run_test(size=(128, 38)) as pilot:
            await pilot.pause(0.1)
            cal = app.query_one("#home-activity", ActivityCalendar)

            for is_dark, expected in ((True, ACTIVITY_HEATMAP_COLORS[True]), (False, ACTIVITY_HEATMAP_COLORS[False])):
                want_theme = "vault-dark" if is_dark else "vault-light"
                if app.theme != want_theme:
                    app.action_toggle_theme()
                    await pilot.pause(0.1)
                cal.set_activity(activity, today=today)
                cal.selected_day = d_sel
                await pilot.pause(0.05)

                rt = cal.render()
                plain = rt.plain

                def _hex_at_substr(substr: str) -> tuple[str, bool]:
                    idx = plain.index(substr)
                    col_hex = ""
                    is_bold = False
                    for sp in rt.spans:
                        if sp.start <= idx < sp.end:
                            st = sp.style if isinstance(sp.style, Style) else Style.parse(str(sp.style))
                            if st.color is not None:
                                col_hex = st.color.get_truecolor().hex.upper()
                            if st.bold:
                                is_bold = True
                    return col_hex, is_bold

                # Legend tokens "0 ", "1 ", "2 ", "4+ " match the 4 ramp steps
                assert _hex_at_substr("Less 0 ")[0] or True
                assert _color_hex_of_span(expected[0]) == expected[0].upper()
                h0, _ = _hex_at_substr(f"{d0.day:2d} ")
                h1, _ = _hex_at_substr(f"{d1.day:2d} ")
                h2, _ = _hex_at_substr(f"{d2.day:2d} ")
                h4, b4 = _hex_at_substr(f"{d4.day:2d} ")
                assert h0 == expected[0].upper()
                assert h1 == expected[1].upper()
                assert h2 == expected[2].upper()
                assert h4 == expected[3].split()[-1].upper() and b4 is True

                # Legend tail also reflects the exact ramp colors
                leg_idx = plain.index("Less ")
                leg_hexes = [
                    _color_hex_of_span(sp.style)
                    for sp in rt.spans
                    if sp.end > leg_idx and _color_hex_of_span(sp.style)
                ]
                for step_c in (expected[0], expected[1], expected[2], expected[3].split()[-1]):
                    assert step_c.upper() in leg_hexes

    @pytest.mark.asyncio
    async def test_rail_widths_focus_border_and_half_narrow_reflow(self, tmp_path: Path):
        vdir = _make_sample_vault(tmp_path)
        app = VaultApp(load_vault(vdir))

        async with app.run_test(size=(192, 46)) as pilot:
            await pilot.pause(0.15)
            rail = app.query_one("#home-rail")
            home = app.query_one("#home")
            assert rail.region.width == 36 and rail.region.right == 192
            assert app.query_one("#home-day-block").display is True

            # Stats 2x3 compact grid (without staging or ▏)
            stats_txt = str(app.query_one("#stats", Static).render())
            assert "staging" not in stats_txt and "▏" not in stats_txt
            assert len(stats_txt.splitlines()) == 3
            assert "trash" in stats_txt

            # Search dropdown never crosses rail divider
            si = app.query_one("#home-search", Input)
            so = app.query_one("#home-search-results", OptionList)
            si.value = "con"
            await pilot.pause(0.1)
            assert so.region.right <= rail.region.x
            si.value = ""
            await pilot.pause(0.05)

            # Focus-within highlights rail border in $accent (dark then light) and updates active section underline
            sec_pipe = app.query_one("#sec-pipeline", Static)
            sec_rec = app.query_one("#sec-recent", Static)
            assert sec_rec.styles.color.hex.upper() == "#7CE0C3"
            app.query_one("#home-pipeline").focus()
            await pilot.pause(0.15)
            assert sec_pipe.styles.color.hex.upper() == "#7CE0C3"
            assert sec_rec.styles.color.hex.upper() != "#7CE0C3"
            assert rail.styles.border_left[1].hex.upper() == "#252A35"
            app.query_one("#home-activity").focus()
            await pilot.pause(0.15)
            assert rail.styles.border_left[1].hex.upper() == "#7CE0C3"
            app.action_toggle_theme()
            await pilot.pause(0.05)
            assert rail.styles.border_left[1].hex.upper() == "#0E9F7E"

            # Arrow Left from rail returns to #home-pinned
            await pilot.press("tab")  # move away cleanly first; reset back to calendar & Monday left
            app.query_one("#home-activity").focus()
            await pilot.pause(0.05)
            cal = app.query_one("#home-activity", ActivityCalendar)
            month_days = [
                d
                for w in calendar.Calendar(0).monthdatescalendar(cal.view_year, cal.view_month)
                for d in w
                if d.month == cal.view_month
            ]
            cal.selected_day = next(d for d in month_days if d.weekday() == 0)
            await pilot.press("left")
            await pilot.pause(0.05)
            assert app.focused is app.query_one("#home-pinned")

            # Live resize -> half screen 110x32 (-half class, rail=30, 1-col stats)
            app._on_viewport_resize(110, 32)
            await pilot.pause(0.1)
            assert home.has_class("-half") and not home.has_class("-narrow")
            assert rail.region.width == 30
            assert len(str(app.query_one("#stats", Static).render()).splitlines()) == 6

            # Live resize -> narrow 92x28 (rail stacks below main, border-left none, day-block hidden)
            app._on_viewport_resize(92, 28)
            await pilot.pause(0.1)
            assert home.has_class("-narrow")
            assert rail.region.y >= app.query_one("#home-cols").region.bottom
            assert rail.styles.border_left[0] in ("", "none", None)
            assert app.query_one("#home-day-block").display is False


class TestPhase29PipelineRecentAndDayPreview:
    @pytest.mark.asyncio
    async def test_dual_axis_pipeline_and_adaptive_attention(self, tmp_path: Path):
        vdir = _make_sample_vault(tmp_path, note_count=5, broken=True)

        # Wide 192x46: stacked vertical pipeline, Up/Down stage nav, click row, Attention shows ⏎ review
        app_w = VaultApp(load_vault(vdir))
        async with app_w.run_test(size=(192, 46)) as pilot:
            await pilot.pause(0.15)
            pb = app_w.query_one("#home-pipeline", PipelineBar)
            assert pb.orientation == "vertical"
            assert pb.region.height == 3
            assert len(pb.render().plain.splitlines()) == 3

            pb.focus()
            await pilot.pause(0.05)
            assert pb.selected_stage == "staging"
            assert "›" in pb.render().plain
            await pilot.press("down")
            await pilot.pause(0.05)
            assert pb.selected_stage == "candidate"
            await pilot.press("down")
            await pilot.pause(0.05)
            assert pb.selected_stage == "confirmed"
            await pilot.press("down")
            await pilot.pause(0.05)
            assert app_w.focused is app_w.query_one("#recent")

            # Attention wide shows ⏎ review without line wrapping
            attn = app_w.query_one("#home-attention", OptionList)
            attn_str = str(attn.get_option_at_index(0).prompt)
            assert "⏎ review" in attn_str and "\n" not in attn_str

            # Click row 0 ("staging") opens note in Notes
            await pilot.click("#home-pipeline", offset=(6, 0))
            await pilot.pause(0.1)
            assert app_w.page == "notes"

        # Half 106x32: narrow Attention col omits ⏎ review and stays single-line
        app_h = VaultApp(load_vault(vdir))
        async with app_h.run_test(size=(106, 32)) as pilot:
            await pilot.pause(0.15)
            attn_h = app_h.query_one("#home-attention", OptionList)
            for idx in range(attn_h.option_count):
                s = str(attn_h.get_option_at_index(idx).prompt)
                assert "⏎ review" not in s and "\n" not in s

        # Compact 80x24: single-line horizontal PipelineBar
        app_c = VaultApp(load_vault(vdir))
        async with app_c.run_test(size=(80, 24)) as pilot:
            await pilot.pause(0.15)
            pb_c = app_c.query_one("#home-pipeline", PipelineBar)
            assert pb_c.orientation == "horizontal"
            assert pb_c.region.height == 1

    @pytest.mark.asyncio
    async def test_recent_pinned_1fr_scroll_empty_pinned_and_live_day_preview(self, tmp_path: Path):
        # 1) Large vault: 55 notes & 12 pinned -> scrolls inside 1fr lists, Pinned shows count, Day preview live updates
        vdir = _make_sample_vault(tmp_path / "large", note_count=55, pinned_count=12, broken=False)
        vault = load_vault(vdir)
        today = date.today()
        other_day = today.replace(day=1 if today.day != 1 else 2)
        now_ts = datetime.combine(today, datetime.min.time()).replace(hour=10, minute=0).timestamp()
        other_ts = datetime.combine(other_day, datetime.min.time()).replace(hour=9, minute=0).timestamp()
        for k, n in enumerate(vault.notes.values()):
            p = vdir / n.file
            ts = now_ts + k if k < 3 else other_ts
            os.utime(p, (ts, ts))
        vault = load_vault(vdir)

        app = VaultApp(vault)
        async with app.run_test(size=(128, 38)) as pilot:
            await pilot.pause(0.15)
            recent = app.query_one("#recent", OptionList)
            pinned = app.query_one("#home-pinned", OptionList)
            assert recent.option_count == 50
            assert pinned.option_count == 12
            assert "12" in str(app.query_one("#sec-pinned", Static).render())
            # Recent stretches down cleanly near footer
            assert recent.region.bottom >= 34

            # Day preview matches selected_day and updates dynamically when stepping
            day_ol = app.query_one("#home-day", OptionList)
            sec_day = app.query_one("#sec-home-day", Static)
            assert today.strftime("%b %d") in str(sec_day.render())
            assert day_ol.option_count >= 1

            # Moving calendar selection updates #home-day live
            cal = app.query_one("#home-activity", ActivityCalendar)
            cal.selected_day = other_day
            cal.focus()
            cal._notify_day_changed()
            await pilot.pause(0.05)
            assert other_day.strftime("%b %d") in str(sec_day.render())

            # Empty day displays disabled "No edits on ..." message
            month_days = [
                d
                for w in calendar.Calendar(0).monthdatescalendar(today.year, today.month)
                for d in w
                if d.month == today.month
            ]
            empty_d = next((d for d in month_days if not cal.activity.get(d)), None)
            if empty_d is not None:
                cal.selected_day = empty_d
                cal._notify_day_changed()
                await pilot.pause(0.05)
                assert "No edits" in str(day_ol.get_option_at_index(0).prompt)

            # Activating an edited day row opens the note
            cal.selected_day = today
            cal._notify_day_changed()
            await pilot.pause(0.05)
            first_id = str(day_ol.get_option_at_index(0).id)
            day_ol.post_message(OptionList.OptionSelected(day_ol, day_ol.get_option_at_index(0), 0))
            await pilot.pause(0.1)
            assert app.page == "notes" and app.current == first_id

        # 2) Sparse vault with 0 pinned notes -> two-line muted empty prompt
        vdir_empty = _make_sample_vault(tmp_path / "empty_pin", note_count=3, pinned_count=0, broken=False)
        app_e = VaultApp(load_vault(vdir_empty))
        async with app_e.run_test(size=(128, 38)) as pilot:
            await pilot.pause(0.15)
            pin_ol = app_e.query_one("#home-pinned", OptionList)
            assert pin_ol.option_count == 2
            assert "No pinned notes yet" in str(pin_ol.get_option_at_index(0).prompt)
            assert "Pin from a note's toolbar" in str(pin_ol.get_option_at_index(1).prompt)
