"""Tests for Phase 26 — Markdown / OKF Editor Toolbar, Insert Popups & Adaptive Preview."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest.mock

import pytest
from textual.widgets import Button, Checkbox, Input, Static, TextArea, Markdown
from textual.widgets.text_area import Selection as TextSelection

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import schemarin.app as app_mod
from schemarin.app import (
    InsertClaimModal,
    InsertLinkModal,
    InsertTableModal,
    VaultApp,
    apply_heading_prefix,
    build_markdown_table,
    format_markdown_link,
    format_okf_claim_line,
    format_okf_wikilink,
    next_claim_id_from_text,
    toggle_inline_wrap,
)
from schemarin.model import demo_vault, load_vault, parse_note_content
from schemarin.refactor import plan_redirect_broken_link, plan_rename_note_id


def _make_sample_vault(tmp_path: Path) -> Path:
    vdir = tmp_path / "vault"
    (vdir / "note").mkdir(parents=True)
    (vdir / "concept").mkdir(parents=True)
    (vdir / "assets").mkdir(parents=True)
    (vdir / "assets" / "diagram.png").write_bytes(b"\x89PNG\r\n\x1a\n")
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
        "First paragraph for testing formatting.\n\n"
        "- [c1] Existing claim one (active, conf: 0.90)\n"
        "See [[con_beta]] and ![Diagram](assets/diagram.png).\n",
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
        "Concept target for wikilink tests.\n",
        encoding="utf-8",
    )
    return vdir


class TestPhase26HelpersAndEmbedImmunity:
    def test_embed_wikilinks_immune_to_parsing_and_refactor(self, tmp_path: Path):
        vdir = tmp_path / "v"
        (vdir / "note").mkdir(parents=True)
        (vdir / "concept").mkdir(parents=True)
        note_path = vdir / "note" / "not_img.md"
        note_path.write_text(
            "---\n"
            "id: not_img\n"
            "title: Embed Test\n"
            "type: note\n"
            "governance: active\n"
            "---\n\n"
            "![[diagram.png]]\n"
            "![[assets/chart.png|300]]\n"
            "Real link: [[con_target]] (supports, w: 0.80)\n",
            encoding="utf-8",
        )
        (vdir / "concept" / "con_target.md").write_text(
            "---\nid: con_target\ntitle: Target\ntype: concept\ngovernance: active\n---\nBody\n",
            encoding="utf-8",
        )
        vault = load_vault(vdir)
        note = vault.notes["not_img"]
        assert "con_target" in note.links
        assert "diagram.png" not in note.links
        assert "assets/chart.png" not in note.links
        assert vault.all_broken_links() == []

        plan_rename = plan_rename_note_id(vault, "con_target", "con_new")
        assert plan_rename.is_valid
        body_after = next(fc.after_text for fc in plan_rename.changes if fc.note_id == "not_img")
        assert "![[diagram.png]]" in body_after
        assert "![[assets/chart.png|300]]" in body_after
        assert "[[con_new]]" in body_after

        plan_redir = plan_redirect_broken_link(vault, "diagram.png", "con_new")
        assert plan_redir.total_replacements == 0

    def test_table_claim_and_formatting_helpers(self):
        tbl = build_markdown_table(3, 3)
        assert tbl == (
            "| Header 1 | Header 2 | Header 3 |\n"
            "| --- | --- | --- |\n"
            "| Cell 2:1 | Cell 2:2 | Cell 2:3 |\n"
            "| Cell 3:1 | Cell 3:2 | Cell 3:3 |"
        )
        assert build_markdown_table(1, 0).splitlines()[0] == "| Header 1 |"
        assert len(build_markdown_table(1, 1).splitlines()) == 3  # min 2 rows + separator

        assert next_claim_id_from_text("plain text") == "c1"
        assert next_claim_id_from_text("id: c2\n- [c4] Foo (active, conf: 0.8)") == "c5"

        line = format_okf_claim_line("c2", "Tables work in preview", status="pending", confidence=0.77, source="ep_1")
        assert line == "- [c2] Tables work in preview (pending, conf: 0.77, src: ep_1)"
        parsed = parse_note_content(f"---\nid: not_p\ntitle: P\ntype: note\n---\n{line}\n", "not_p")
        assert len(parsed.claims) == 1
        c = parsed.claims[0]
        assert (c.id, c.text, c.status, c.confidence, c.source) == ("c2", "Tables work in preview", "pending", 0.77, "ep_1")

        assert toggle_inline_wrap("", "**", "**", "bold text") == ("**bold text**", 2, 11)
        assert toggle_inline_wrap("word", "**", "**", "bold text") == ("**word**", 2, 6)
        assert toggle_inline_wrap("**word**", "**", "**", "bold text") == ("word", 0, 4)
        assert toggle_inline_wrap("**word**", "*", "*", "italic text")[0] == "***word***"

        assert apply_heading_prefix("plain", 2) == "## plain"
        assert apply_heading_prefix("## old", 4) == "#### old"
        assert apply_heading_prefix("#tag_not_heading", 2) == "## #tag_not_heading"

        assert format_okf_wikilink("con_a") == "[[con_a]]"
        assert format_okf_wikilink("con_a", alias="Alpha", relation="supports", weight=0.8) == "[[con_a|Alpha]] (rel: supports, w: 0.80)"
        assert format_markdown_link("Chart", "assets/chart.png", as_image=True) == "![Chart](assets/chart.png)"

    def test_zero_prohibited_emojis_and_heading_close_char(self):
        forbidden = set("↻⚙✓✎💬✖🗑⚡✔✗↩⚠")
        for rel in ("schemarin/app.py", "schemarin/modals.py", "schemarin/model.py", "schemarin/refactor.py"):
            content = (REPO_ROOT / rel).read_text(encoding="utf-8")
            assert not forbidden.intersection(content)
        for cls in (InsertTableModal, InsertLinkModal, InsertClaimModal):
            keys = [b.key.lower() for b in getattr(cls, "BINDINGS", ())]
            assert all(k == "escape" for k in keys)


class TestPhase26FormatToolbarAndHeadings:
    @pytest.mark.asyncio
    async def test_format_bar_inline_formatting_headings_and_nav(self, tmp_path: Path):
        vdir = _make_sample_vault(tmp_path)
        app = VaultApp(load_vault(vdir))
        async with app.run_test(size=(128, 38)) as pilot:
            app.open_note("not_alpha")
            await pilot.pause(0.1)

            fbar = app.query_one("#editor-format-bar")
            assert fbar.display is False

            app.action_edit()
            await pilot.pause(0.1)
            assert fbar.display is True
            ed = app.query_one("#note-editor", TextArea)
            assert fbar.region.bottom <= ed.region.y
            assert app.query_one("#btn-fmt-h-close")._last_label == "×"

            ed.text = "alpha beta\nline two\nline three"
            ed.selection = TextSelection((0, 0), (0, 5))
            await pilot.pause(0.05)

            await pilot.click("#btn-fmt-bold")
            await pilot.pause(0.05)
            assert ed.document.get_line(0) == "**alpha** beta"
            assert app.focused is ed

            # Toggling bold again unwraps cleanly
            await pilot.click("#btn-fmt-bold")
            await pilot.pause(0.05)
            assert ed.document.get_line(0) == "alpha beta"
            assert app.focused is ed

            # Italic & Code
            ed.selection = TextSelection((0, 6), (0, 10))
            await pilot.pause(0.05)
            await pilot.click("#btn-fmt-italic")
            await pilot.pause(0.05)
            assert ed.document.get_line(0) == "alpha *beta*"

            # Multi-line fenced code block
            ed.selection = TextSelection((1, 0), (2, 10))
            await pilot.pause(0.05)
            await pilot.click("#btn-fmt-code")
            await pilot.pause(0.05)
            assert "```\nline two\nline three\n```" in ed.text
            assert app.focused is ed

            # List & Quote on line 0
            ed.text = "alpha beta"
            ed.cursor_location = (0, 0)
            await pilot.pause(0.05)
            await pilot.click("#btn-fmt-list")
            await pilot.pause(0.05)
            assert ed.document.get_line(0) == "- alpha beta"
            await pilot.click("#btn-fmt-list")
            await pilot.pause(0.05)
            assert ed.document.get_line(0) == "alpha beta"
            await pilot.click("#btn-fmt-quote")
            await pilot.pause(0.05)
            assert ed.document.get_line(0) == "> alpha beta"

            # HR insertion
            ed.cursor_location = (0, len(ed.document.get_line(0)))
            await pilot.pause(0.05)
            await pilot.click("#btn-fmt-hr")
            await pilot.pause(0.05)
            assert "---" in ed.text

            # Heading inline expander & Esc precedence
            ed.text = "Heading Target\nBody line"
            ed.cursor_location = (0, 2)
            await pilot.pause(0.05)
            await pilot.click("#btn-fmt-heading")
            await pilot.pause(0.05)
            hgrp = app.query_one("#editor-heading-group")
            hbtn = app.query_one("#btn-fmt-heading")
            assert hgrp.display is True
            assert hbtn.display is False

            # Esc collapses heading picker WITHOUT cancelling edit mode
            await pilot.press("escape")
            await pilot.pause(0.05)
            assert app.editing_note is True
            assert hgrp.display is False
            assert hbtn.display is True
            assert app.focused is ed

            # Expand again and click H2
            await pilot.click("#btn-fmt-heading")
            await pilot.pause(0.05)
            await pilot.click("#btn-fmt-h2")
            await pilot.pause(0.05)
            assert ed.document.get_line(0) == "## Heading Target"
            assert hgrp.display is False
            assert hbtn.display is True
            assert app.focused is ed

            # Up arrow from line 0 of #note-editor moves into #editor-format-bar
            ed.cursor_location = (0, 0)
            await pilot.pause(0.05)
            await pilot.press("up")
            await pilot.pause(0.05)
            assert app.focused is not ed
            assert fbar in app.focused.ancestors


class TestPhase26InsertModals:
    @pytest.mark.asyncio
    async def test_table_link_and_claim_modals_128x38_and_80x24(self, tmp_path: Path):
        vdir = _make_sample_vault(tmp_path)
        app = VaultApp(load_vault(vdir))
        async with app.run_test(size=(128, 38)) as pilot:
            app.open_note("not_alpha")
            await pilot.pause(0.1)
            app.action_edit()
            await pilot.pause(0.1)
            ed = app.query_one("#note-editor", TextArea)
            ed.text = "Intro line\n\n"
            ed.cursor_location = (2, 0)
            await pilot.pause(0.05)

            # 1. InsertTableModal default 3x3 -> custom 2x4
            await pilot.click("#btn-fmt-table")
            await pilot.pause(0.1)
            assert isinstance(app.screen, InsertTableModal)
            rows_inp = app.screen.query_one("#tbl-rows", Input)
            cols_inp = app.screen.query_one("#tbl-cols", Input)
            assert rows_inp.value == "3" and cols_inp.value == "3"

            # Reject invalid rows=1 without dismissing
            rows_inp.value = "1"
            await pilot.pause(0.05)
            await pilot.click("#btn-tbl-insert")
            await pilot.pause(0.25)  # allow Textual Button's 0.2s -active press cooldown to clear
            assert isinstance(app.screen, InsertTableModal)

            rows_inp.value = "2"
            cols_inp.value = "4"
            await pilot.pause(0.05)
            await pilot.click("#btn-tbl-insert")
            await pilot.pause(0.1)
            assert len(app.screen_stack) == 1
            assert "| Header 1 | Header 2 | Header 3 | Header 4 |" in ed.text
            assert "| Cell 2:1 | Cell 2:2 | Cell 2:3 | Cell 2:4 |" in ed.text
            assert app.focused is ed

            # 2. InsertLinkModal: Wiki & URL/Image modes with prefill
            ed.text = "Click Diagram Link\n"
            ed.selection = TextSelection((0, 6), (0, 18))
            await pilot.pause(0.05)
            await pilot.click("#btn-fmt-link")
            await pilot.pause(0.1)
            assert isinstance(app.screen, InsertLinkModal)
            assert app.screen.query_one("#link-wiki-alias", Input).value == "Diagram Link"
            await pilot.click("#btn-link-mode-url")
            await pilot.pause(0.05)
            assert app.screen.query_one("#link-url-text", Input).value == "Diagram Link"
            app.screen.query_one("#link-url-href", Input).value = "assets/diagram.png"
            await pilot.pause(0.05)
            assert app.screen.query_one("#link-url-image", Checkbox).value is True
            await pilot.click("#btn-link-insert")
            await pilot.pause(0.1)
            assert "![Diagram Link](assets/diagram.png)" in ed.text
            assert app.focused is ed

            # Wiki link mode with relation & weight
            ed.text = "Next\n"
            ed.cursor_location = (1, 0)
            await pilot.pause(0.05)
            await pilot.click("#btn-fmt-link")
            await pilot.pause(0.1)
            app.screen.query_one("#link-wiki-target", Input).value = "con_beta"
            app.screen.query_one("#link-wiki-rel", Input).value = "supports"
            app.screen.query_one("#link-wiki-weight", Input).value = "0.80"
            await pilot.pause(0.05)
            await pilot.click("#btn-link-insert")
            await pilot.pause(0.1)
            assert "[[con_beta]] (rel: supports, w: 0.80)" in ed.text

            # 3. InsertClaimModal auto-increments past [c1] -> c2 & validates confidence
            ed.text = "- [c1] Existing claim (active, conf: 0.90)\nGraph is sparse\n"
            ed.selection = TextSelection((1, 0), (1, 15))
            await pilot.pause(0.05)
            await pilot.click("#btn-fmt-claim")
            await pilot.pause(0.1)
            assert isinstance(app.screen, InsertClaimModal)
            assert app.screen.query_one("#claim-id", Input).value == "c2"
            assert app.screen.query_one("#claim-statement", Input).value == "Graph is sparse"
            app.screen.query_one("#claim-conf", Input).value = "1.5"
            await pilot.pause(0.05)
            await pilot.click("#btn-claim-insert")
            await pilot.pause(0.25)  # allow Textual Button's 0.2s -active press cooldown to clear
            assert isinstance(app.screen, InsertClaimModal)  # stays open on invalid conf
            app.screen.query_one("#claim-conf", Input).value = "0.92"
            app.screen.query_one("#claim-source", Input).value = "ep_obs"
            await pilot.pause(0.05)
            await pilot.click("#btn-claim-insert")
            await pilot.pause(0.1)
            assert "- [c2] Graph is sparse (active, conf: 0.92, src: ep_obs)" in ed.text

        # Narrow 80x24 bounds verification across all 3 modals
        app_n = VaultApp(load_vault(vdir))
        async with app_n.run_test(size=(80, 24)) as pilot:
            app_n.open_note("not_alpha")
            await pilot.pause(0.1)
            app_n.action_edit()
            await pilot.pause(0.1)

            for chip_id, dlg_id, btn_id in (
                ("#btn-fmt-table", "#insert-table-dialog", "#btn-tbl-insert"),
                ("#btn-fmt-link", "#insert-link-dialog", "#btn-link-insert"),
                ("#btn-fmt-claim", "#insert-claim-dialog", "#btn-claim-insert"),
            ):
                await pilot.click(chip_id)
                await pilot.pause(0.1)
                dlg = app_n.screen.query_one(dlg_id)
                btn = app_n.screen.query_one(btn_id, Button)
                assert dlg.region.width > 0 and dlg.region.height > 0
                assert dlg.region.bottom <= 24 and dlg.region.right <= 80
                assert btn.region.bottom <= 24 and btn.region.right <= 80
                await pilot.press("escape")
                await pilot.pause(0.05)


class TestPhase26AdaptivePreview:
    @pytest.mark.asyncio
    async def test_adaptive_preview_placement_live_render_esc_and_save(self, tmp_path: Path):
        vdir = _make_sample_vault(tmp_path)
        note_path = vdir / "note" / "not_alpha.md"
        orig_disk_text = note_path.read_text(encoding="utf-8")

        app = VaultApp(load_vault(vdir))
        async with app.run_test(size=(128, 38)) as pilot:
            app.open_note("not_alpha")
            await pilot.pause(0.1)
            app.action_edit()
            await pilot.pause(0.1)

            ptop = app.query_one("#btn-editor-preview-top")
            pbot = app.query_one("#btn-editor-preview-bottom")
            ebar = app.query_one("#editor-actions-bar")
            sec_b = app.query_one("#sec-body")
            bext = app.query_one("#btn-editor-ext-edit")
            bsave = app.query_one("#btn-editor-save")
            bcancel = app.query_one("#btn-editor-cancel")

            # Wide layout (>= 48): top-right Preview + split bottom bar
            assert ptop.display is True
            assert pbot.display is False
            assert ptop.region.x > sec_b.region.x
            assert bext.parent is ebar and bsave.parent is ebar and bcancel.parent is ebar
            assert bext.region.x < bsave.region.x < bcancel.region.x

            # Mutate draft WITHOUT saving to disk
            ed = app.query_one("#note-editor", TextArea)
            draft_text = (
                orig_disk_text
                + "\n| Header 1 | Header 2 |\n| --- | --- |\n| Cell 2:1 | Cell 2:2 |\n"
                + "\n- [c2] Live preview claim (active, conf: 0.91)\n"
            )
            ed.text = draft_text
            ed.cursor_location = (4, 3)
            await pilot.pause(0.05)

            await pilot.click("#btn-editor-preview-top")
            await pilot.pause(0.1)
            assert app.previewing_note is True
            assert app.query_one("#note-editor").display is False
            assert app.query_one("#editor-format-bar").display is False
            assert app.query_one("#note-body").display is True
            assert app.query_one("#note-claims").display is True
            assert note_path.read_text(encoding="utf-8") == orig_disk_text  # untouched on disk!

            badge = app.query_one("#note-editing-badge")
            assert badge.has_class("-preview")
            assert "PREVIEW" in str(badge.render())
            assert "●" not in str(badge.render())
            assert "c2" in str(app.query_one("#note-claims", Static).render())

            # Theme toggle during Preview preserves unsaved draft & applies light-mode PREVIEW contrast
            app.action_toggle_theme()
            await pilot.pause(0.1)
            assert app.editing_note is True and app.previewing_note is True
            assert "c2" in str(app.query_one("#note-claims", Static).render())
            assert "PREVIEW" in str(badge.render())
            assert badge.styles.color.hex.upper() == "#FFFFFF"
            assert badge.styles.background.hex.upper() == "#4F5BD5"
            app.action_toggle_theme()
            await pilot.pause(0.1)

            # Esc exits Preview back to Edit mode & preserves cursor
            await pilot.press("escape")
            await pilot.pause(0.1)
            assert app.editing_note is True
            assert app.previewing_note is False
            assert ed.display is True
            assert tuple(ed.cursor_location) == (4, 3)

            # Saving directly from Preview writes draft cleanly & exits editing
            await pilot.click("#btn-editor-preview-top")
            await pilot.pause(0.1)
            assert app.previewing_note is True
            await pilot.click("#btn-editor-save")
            await pilot.pause(0.1)
            assert app.editing_note is False
            assert app.previewing_note is False
            assert "- [c2] Live preview claim" in note_path.read_text(encoding="utf-8")

        # Narrow layout (avail_w < 48): Preview moves bottom-left next to Ext while Save/Cancel stay right
        app_narrow = VaultApp(load_vault(vdir))
        async with app_narrow.run_test(size=(70, 24)) as pilot:
            app_narrow.open_note("not_alpha")
            await pilot.pause(0.1)
            assert app_narrow.query_one("#file-tree").display is True
            app_narrow.action_edit()
            await pilot.pause(0.1)

            ptop_n = app_narrow.query_one("#btn-editor-preview-top")
            pbot_n = app_narrow.query_one("#btn-editor-preview-bottom")
            bext_n = app_narrow.query_one("#btn-editor-ext-edit")
            bsave_n = app_narrow.query_one("#btn-editor-save")
            bcancel_n = app_narrow.query_one("#btn-editor-cancel")
            assert ptop_n.display is False
            assert pbot_n.display is True
            assert bext_n.region.right <= pbot_n.region.x
            assert pbot_n.region.right <= bsave_n.region.x < bcancel_n.region.x


class TestPhase26LinkClicking:
    @pytest.mark.asyncio
    async def test_local_file_traversal_guard_and_preview_wiki_block(self, tmp_path: Path, monkeypatch):
        vdir = _make_sample_vault(tmp_path)
        (tmp_path / "secret.txt").write_text("outside", encoding="utf-8")

        opened_files: list[Path] = []
        opened_urls: list[str] = []
        app = VaultApp(load_vault(vdir))
        monkeypatch.setattr(app, "_open_local_file", lambda p: opened_files.append(p))
        monkeypatch.setattr(app_mod.webbrowser, "open", lambda u: opened_urls.append(u) or True)

        async with app.run_test(size=(120, 34)) as pilot:
            app.open_note("not_alpha")
            await pilot.pause(0.1)
            md = app.query_one("#note-body", Markdown)

            # Valid vault-relative file/image opens safely via _open_local_file
            md.post_message(Markdown.LinkClicked(md, "assets/diagram.png"))
            await pilot.pause(0.05)
            assert opened_files == [(vdir / "assets" / "diagram.png").resolve()]

            # Path traversal outside vault root is blocked
            md.post_message(Markdown.LinkClicked(md, "../../secret.txt"))
            await pilot.pause(0.05)
            assert len(opened_files) == 1

            # HTTP URL goes to webbrowser.open
            md.post_message(Markdown.LinkClicked(md, "https://example.com/guide"))
            await pilot.pause(0.05)
            assert opened_urls == ["https://example.com/guide"]

            # Wiki links inside unsaved Draft Preview do NOT discard edits
            app.action_edit()
            await pilot.pause(0.1)
            await pilot.click("#btn-editor-preview-top")
            await pilot.pause(0.1)
            assert app.editing_note is True and app.previewing_note is True
            md.post_message(Markdown.LinkClicked(md, "wiki:con_beta"))
            await pilot.pause(0.05)
            assert app.current == "not_alpha"
            assert app.editing_note is True and app.previewing_note is True
