"""Phase 24 regression suite — Multilingual Unicode Hardening (Thai, CJK, Vietnamese, combining marks)."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import unicodedata
import unittest.mock

import pytest
from rich.text import Text
from textual.widgets import OptionList, Static

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from schemarin import ai
from schemarin.app import AIAssistantModal, VaultApp
from schemarin.graph import PALETTES, GraphView
from schemarin.model import TAG, Note, Vault, load_vault, normalize_nfc, parse_note_content
from schemarin.text_utils import (
    FOLLOWING_DEPENDENT_VOWELS,
    LEADING_VOWELS,
    display_width,
    pad_cells,
    render_markdown_to_rich,
    split_graphemes,
    truncate_cells,
    truncate_rich_text,
    wrap_multilingual_text,
)


# ── 1. text_utils Unit Tests ──────────────────────────────────────────────────


def test_split_graphemes_and_display_width():
    # Thai combining marks attach to base consonant (width 0 added)
    thai = "ความเชื่อมั่น"
    clusters = split_graphemes(thai)
    assert "".join(c for c, _ in clusters) == thai
    assert sum(w for _, w in clusters) == display_width(thai)
    assert display_width(thai) < len(thai)

    # CJK double-width characters
    jp = "日本語"
    assert display_width(jp) == 6
    assert split_graphemes(jp) == [("日", 2), ("本", 2), ("語", 2)]

    # Vietnamese NFD combines diacritics cleanly onto base letter
    vn_nfd = unicodedata.normalize("NFD", "tiếng")
    assert display_width(vn_nfd) == 5


def test_truncate_cells_thai_dependent_and_leading_vowels():
    # Dependent following vowel `ำ` (U+0E33) backoff: "ทองคำแท้" at max_cells=5 -> "ทอง…" (not "ทองค…")
    assert truncate_cells("ทองคำแท้", 5) == "ทอง…"

    # Dependent following vowel `ะ` backoff: "กระทะร้อน" at max_cells=3 (budget=2: ก ร, next=ะ) -> "ก…"
    res_a = truncate_cells("ระยะทางไกล", 3)
    assert not res_a.endswith("ร…") or display_width(res_a) <= 3
    assert truncate_cells("ปะทะกัน", 4) == "ปะ…"  # budget=3: ป ะ ท, next=ะ -> pops ท -> "ปะ…"

    # Chained backoff: "เกะกะมาก" -> budget=2 ("เก", next=ะ? no, index 2 is 'ะ' -> wait index 0='เ',1='ก',2='ะ')
    # At max_cells=3: kept=['เ','ก'], next='ะ' -> pops 'ก', then leading-vowel trim sees 'เ' (only 1 left so kept non-empty)
    chained = truncate_cells("ทดสอบเกะกะ", 8)
    # clusters: ท(1) ด(2) ส(3) อ(4) บ(5) เ(6) ก(7) ะ(8) ก(9) ะ(10); budget=7 keeps up to ก, next=ะ -> pops ก AND เ!
    assert chained == "ทดสอบ…"

    # Leading vowels never stranded before ellipsis
    s1 = "ข้ออ้างอิงและการเสื่อมค่าความเชื่อมั่น"
    t15 = truncate_cells(s1, 15)
    assert display_width(t15) <= 15
    assert t15[:-1][-1] not in LEADING_VOWELS
    assert not t15.endswith("เ…")

    s2 = "ขั้นตอนทบทวนและจัดระเบียบความรู้ประจำวัน"
    t12 = truncate_cells(s2, 12)
    assert display_width(t12) <= 12
    assert t12[:-1][-1] not in LEADING_VOWELS

    # Dependent `า` backoff avoids chopping `ค่า` into `ค…`
    # "ข้ออ้างอิงและการเสื่อมค่าความ": cells up to ค่ = 19, next = า
    t20 = truncate_cells(s1, 20)
    assert display_width(t20) <= 20
    assert not t20.endswith("ค่…")


def test_truncate_cells_cjk_exact_bounds_and_pad_cells():
    jp = "日本語の知識グラフとノート管理"
    for w in range(2, 24):
        cut = truncate_cells(jp, w)
        assert display_width(cut) <= w

    samples = [
        "ASCII Title",
        "ข้ออ้างอิงและการเสื่อมค่าความเชื่อมั่น",
        "日本語の知識グラフ",
        "한국어 지식 그래프",
        unicodedata.normalize("NFD", "Quản lý kiến thức tiếng Việt"),
    ]
    for s in samples:
        padded = pad_cells(s, 18)
        assert display_width(padded) == 18


def test_truncate_rich_text_preserves_styles_and_thai_rules():
    rt = Text.assemble(("◆ ", "#8B9CFF"), ("id ", "#E6E8EE"), ("ทองคำแท้", "#7A8194"))
    # "◆ "(2) + "id "(3) + "ทองคำ"(5) -> budget at max_cells=10 is 9 cells: "◆ id ทองค" + next "ำ" -> backs off to "◆ id ทอง…"
    cut = truncate_rich_text(rt, 10)
    assert cut.plain == "◆ id ทอง…"
    assert display_width(cut.plain) <= 10
    assert len(cut.spans) >= 2


def test_wrap_multilingual_text_no_broken_thai_syllables():
    title = "ข้ออ้างอิงและการเสื่อมค่าความเชื่อมั่น"
    wrapped = wrap_multilingual_text(title, 18)
    lines = wrapped.splitlines()
    assert len(lines) >= 2
    for ln in lines:
        assert display_width(ln) <= 18
        assert ln[0] not in FOLLOWING_DEPENDENT_VOWELS
    for ln in lines[:-1]:
        assert ln[-1] not in LEADING_VOWELS
    # Verify "ค่า" stayed intact together (never split as "ค่" / "า")
    assert "ค่า" in wrapped
    assert not any(ln.startswith("า") for ln in lines)

    # English prose still wraps at spaces
    en = wrap_multilingual_text("Welcome to Schemarin Interactive Guide", 18)
    assert en.splitlines() == ["Welcome to", "Schemarin", "Interactive Guide"]


def test_render_markdown_to_rich_precedence_and_tight_thai_bold():
    pal = PALETTES[True]
    md = (
        "## หัวข้อหลัก\n"
        "- คำว่า**สำคัญ**นี้ และ 日本語**重要**テスト\n"
        "- อ่าน [[con_epistemic_claims]] และ [[ent_schemarin_ai|ผู้ช่วย AI]]\n"
        "- โค้ด `**not_bold** [[not_link]] _not_italic_` ต้องคงรูป\n"
        "- ตัวแปร con_epistemic_claims และ _ข้อความเอียง_\n"
        "```python\n"
        "x = 1 ** 2\n"
        "```"
    )
    rendered = render_markdown_to_rich(md, pal)
    plain = rendered.plain

    # Raw formatting markers stripped outside code
    assert "## " not in plain
    assert "คำว่าสำคัญนี้" in plain
    assert "日本語重要テスト" in plain
    assert "ผู้ช่วย AI" in plain
    # Inline code protected inner ** / [[ ]] / _
    assert "**not_bold** [[not_link]] _not_italic_" in plain
    # Snake-case ID preserved intact (not turned into italic)
    assert "con_epistemic_claims" in plain
    assert "ข้อความเอียง" in plain
    # Raw triple-backtick fences stripped and no redundant empty line inserted
    assert "```" not in plain
    assert "x = 1 ** 2" in plain

    # Verify bold span exists on "สำคัญ" and "重要"
    def _style_for(sub: str) -> str:
        idx = plain.index(sub)
        end = idx + len(sub)
        matched = [str(sp.style) for sp in rendered.spans if sp.start <= idx and sp.end >= end]
        return " ".join(matched)

    assert "bold" in _style_for("สำคัญ")
    assert "bold" in _style_for("重要")
    assert pal["warn"] in _style_for("**not_bold** [[not_link]] _not_italic_")
    assert "bold" not in _style_for("**not_bold** [[not_link]] _not_italic_")
    assert "italic" not in _style_for("con_epistemic_claims")
    assert "italic" in _style_for("ข้อความเอียง")
    assert pal["accent"] in _style_for("ผู้ช่วย AI")


# ── 2. Unicode TAG Extraction, NFC Normalization & Multilingual Search ────────


def test_unicode_tags_extraction_and_nfc_normalization():
    nfd_cafe = unicodedata.normalize("NFD", "café")
    nfc_cafe = unicodedata.normalize("NFC", "café")
    assert nfd_cafe != nfc_cafe

    md = (
        f"---\nid: not_uni_tags\ntitle: Unicode Tags\ntags: [{nfd_cafe}, ภาษาไทย]\n---\n\n"
        f"Body with #ความรู้ #ความเชื่อมั่น #คู่มือ #ภาษาไทย/ทดสอบ #日本語 #한국어 #tiếng-việt #देवनागरी #{nfc_cafe}\n"
        "Negative: ความรู้#ติดกัน should not extract.\n"
        "`#แท็กในโค้ด` must be ignored.\n"
    )
    note = parse_note_content(md, "not_uni_tags")
    for expected in (
        "ความรู้",
        "ความเชื่อมั่น",
        "คู่มือ",
        "ภาษาไทย/ทดสอบ",
        "日本語",
        "한국어",
        "tiếng-việt",
        "देवनागरी",
        nfc_cafe,
    ):
        assert expected in note.tags, f"Missing tag {expected!r} in {note.tags}"

    assert "ติดกัน" not in note.tags
    assert "แท็กในโค้ด" not in note.tags
    # NFD frontmatter tag + NFC body tag collapsed to a single NFC tag
    assert nfd_cafe not in note.tags
    assert len([t for t in note.tags if unicodedata.normalize("NFC", t) == nfc_cafe]) == 1


def test_multilingual_vault_search_thai_cjk_nfc_and_cache_invalidation():
    n_th = parse_note_content(
        "---\nid: con_thai_epistemic\ntitle: ข้ออ้างอิงและการเสื่อมค่าความเชื่อมั่น\ntype: concept\ntags: [ความรู้]\n---\n\n"
        "Schemarin ผสานรวมกราฟความรู้และการเสื่อมค่าความเชื่อมั่นเชิงญาณวิทยา\n"
        "- [c1] ค่าความเชื่อมั่นจะลดลงเมื่อเวลาผ่านไป (active, conf: 0.92, src: ep_01)\n",
        "con_thai_epistemic",
    )
    n_jp = parse_note_content(
        "---\nid: con_jp_graph\ntitle: ナレッジグラフ管理\ntype: concept\ntags: [日本語]\n---\n\n"
        "量子もつれと知識グラフの統合について整理する。\n",
        "con_jp_graph",
    )
    n_vn = parse_note_content(
        "---\nid: con_vn_nfc\ntitle: " + unicodedata.normalize("NFD", "Quản lý kiến thức café") + "\ntype: concept\n---\n\n"
        "Nội dung về " + unicodedata.normalize("NFD", "triết học nhận thức") + ".\n",
        "con_vn_nfc",
    )
    n_en = parse_note_content(
        "---\nid: con_en_raft\ntitle: Raft Consensus Protocol\ntype: concept\ntags: [systems]\n---\n\n"
        "Distributed quorum election ensures log consistency.\n",
        "con_en_raft",
    )

    vault = Vault(None, {n.id: n for n in (n_th, n_jp, n_vn, n_en)})

    # Thai embedded words without spaces
    hits_ep = vault.search("ญาณวิทยา")
    assert [h.note.id for h in hits_ep] == ["con_thai_epistemic"]
    assert hits_ep[0].match_field == "body"
    assert "ญาณวิทยา" in hits_ep[0].snippet

    hits_graph = vault.search("กราฟ")
    assert [h.note.id for h in hits_graph] == ["con_thai_epistemic"]

    # Multi-term Thai query across title/body/claims
    hits_multi = vault.search("ความเชื่อมั่น ญาณวิทยา")
    assert [h.note.id for h in hits_multi] == ["con_thai_epistemic"]

    # 2-char CJK queries (must bypass ASCII min_len=3)
    assert [h.note.id for h in vault.search("知識")] == ["con_jp_graph"]
    assert [h.note.id for h in vault.search("量子")] == ["con_jp_graph"]

    # NFC query matches NFD note content & title
    assert [h.note.id for h in vault.search("café")] == ["con_vn_nfc"]
    assert [h.note.id for h in vault.search("nhận thức")] == ["con_vn_nfc"]

    # Lazy cache populated and invalidates automatically on in-place edit
    assert "con_thai_epistemic" in vault._norm_cache
    assert vault.search("ดาวเคราะห์") == []
    n_th.body += "\nเพิ่มข้อมูลเรื่องดาวเคราะห์นอกระบบ\n"
    hits_updated = vault.search("ดาวเคราะห์")
    assert [h.note.id for h in hits_updated] == ["con_thai_epistemic"]

    # Pure ASCII search regression remains intact
    assert [h.note.id for h in vault.search("quorum")] == ["con_en_raft"]
    assert vault.search("el") == []  # ASCII full_text_min_len=3 preserved (does not match body word "election")


# ── 3. GraphView CJK Minimap Wide-Char Safety ─────────────────────────────────


def test_graph_view_cjk_labels_never_shift_minimap_border():
    notes = {}
    titles = [
        ("con_jp_1", "日本語の知識グラフ管理システム検証テストノード壱"),
        ("con_jp_2", "量子もつれと相関ネットワーク解析モデル検証弐"),
        ("con_zh_3", "中文知识图谱与认知衰减验证测试节点叁"),
        ("con_th_4", "ข้ออ้างอิงและการเสื่อมค่าความเชื่อมั่นเชิงญาณวิทยา"),
    ]
    for idx, (nid, title) in enumerate(titles):
        nxt = titles[(idx + 1) % len(titles)][0]
        notes[nid] = parse_note_content(
            f"---\nid: {nid}\ntitle: {title}\ntype: concept\n---\n\nLinks to [[{nxt}]] (related, 0.9).\n",
            nid,
        )
    vault = Vault(None, notes)
    gv = GraphView(vault)
    gv.show_labels = True
    gv.show_minimap = True
    gv.selected = "con_jp_1"

    # Place nodes directly to the left of the minimap border to force CJK/minimap collision
    w, h = 96, 26
    gv._pos = {
        "con_jp_1": (20.0, 22.0),
        "con_jp_2": (24.0, 26.0),
        "con_zh_3": (22.0, 30.0),
        "con_th_4": (18.0, 34.0),
    }
    gv.cam = (0.0, 0.0)
    gv.zoom = 1.0

    from textual.geometry import Size

    with (
        unittest.mock.patch.object(GraphView, "size", new_callable=unittest.mock.PropertyMock, return_value=Size(w, h)),
        unittest.mock.patch.object(GraphView, "_palette", return_value=PALETTES[True]),
    ):
        rendered = gv.render()

    lines = rendered.plain.splitlines()
    assert len(lines) == h
    for row_idx, ln in enumerate(lines):
        assert display_width(ln) == w, f"Row {row_idx} width mismatch: {display_width(ln)} != {w}: {ln!r}"


# ── 4. Headless TUI Integration Tests (app.py & modals.py) ────────────────────


def test_tui_multilingual_tags_click_meta_wrap_search_and_qa(tmp_path: Path):
    vdir = tmp_path / "ml_vault"
    (vdir / "concept").mkdir(parents=True)

    (vdir / "concept" / "con_thai_main.md").write_text(
        "---\n"
        "id: con_thai_main\n"
        'title: "ข้ออ้างอิงและการเสื่อมค่าความเชื่อมั่น"\n'
        "type: concept\n"
        "confidence: 0.92\n"
        "valence: 0.25\n"
        "tags: [ความรู้, ความเชื่อมั่น, 日本語, 機械学習]\n"
        "---\n\n"
        "เนื้อหาเกี่ยวกับกราฟความรู้เชิงญาณวิทยา และ [[con_jp_side]] (relates, 0.85)\n"
        "- [c1] ค่าความเชื่อมั่นจะเสื่อมตามเวลา (active, conf: 0.92, src: ep_01)\n",
        encoding="utf-8",
    )
    (vdir / "concept" / "con_jp_side.md").write_text(
        "---\n"
        "id: con_jp_side\n"
        'title: "日本語の知識グラフとノート管理"\n'
        "type: concept\n"
        "tags: [日本語]\n"
        "---\n\n"
        "量子ネットワークの検証メモ。\n",
        encoding="utf-8",
    )

    async def _run() -> None:
        vault = load_vault(vdir)
        app = VaultApp(vault)
        async with app.run_test(size=(128, 38)) as pilot:
            await pilot.pause(0.25)

            # 1) Home search finds embedded Thai word "ญาณวิทยา" on a single aligned line with matched term in snippet
            app._update_home_search("ญาณวิทยา")
            await pilot.pause(0.1)
            ol = app.query_one("#home-search-results", OptionList)
            assert ol.display is True
            assert ol.option_count == 1
            assert ol.get_option_at_index(0).id == "con_thai_main"
            row0_txt = ol.render_line(0).text
            assert "con_thai_main" in row0_txt
            assert "ญาณวิทยา" in row0_txt

            # 2) Home search column alignment check across Thai + CJK notes
            app._update_home_search("con_")
            await pilot.pause(0.1)
            assert ol.option_count == 2
            line0 = ol.render_line(0).text
            line1 = ol.render_line(1).text
            # Both rows have tag column starting at the exact same terminal cell column
            tag_col_0 = display_width(line0[: line0.index("#")])
            tag_col_1 = display_width(line1[: line1.index("#")])
            assert tag_col_0 == tag_col_1, f"Jagged columns: {tag_col_0} != {tag_col_1} ({line0!r} vs {line1!r})"

            # 2b) GraphView live render_line(y) preserves exact cell width on every Thai + CJK row (no Textual crop bug)
            app.action_page("graph")
            await pilot.pause(0.45)
            gv = app.query_one("#graph-view", GraphView)
            for gy in range(gv.region.height):
                g_txt = gv.render_line(gy).text
                assert display_width(g_txt) == gv.region.width, (
                    f"GraphView row {gy} width mismatch: {display_width(g_txt)} != {gv.region.width}: {g_txt!r}"
                )

            # 3) Open Thai note -> verify #note-meta Title wraps without breaking ค่ / า
            app.open_note("con_thai_main")
            await pilot.pause(0.25)
            meta_w = app.query_one("#note-meta", Static)
            meta_lines = [meta_w.render_line(y).text for y in range(meta_w.region.height)]
            title_lines = [ln[12:].strip() for ln in meta_lines if any("\u0e00" <= c <= "\u0e7f" for c in ln)]
            assert title_lines
            for tl in title_lines:
                assert tl[0] not in FOLLOWING_DEPENDENT_VOWELS, f"Broken leading vowel on wrap: {title_lines!r}"

            # 4) Click 2nd Thai tag (#ความเชื่อมั่น), 3rd CJK tag (#日本語), and wrapped CJK tag (#機械学習) via exact display column
            tags_w = app.query_one("#note-tags", Static)
            filtered_tags: list[str] = []
            orig_filter = app.action_filter_graph_tag

            def _capture_filter(t: str) -> None:
                filtered_tags.append(t)
                orig_filter(t)

            with unittest.mock.patch.object(app, "action_filter_graph_tag", side_effect=_capture_filter):
                for target_tag in ("ความเชื่อมั่น", "日本語", "機械学習"):
                    app.action_page("notes")
                    await pilot.pause(0.1)
                    token = f"#{target_tag}"
                    found_pos = None
                    for row_y in range(tags_w.region.height):
                        line_txt = tags_w.render_line(row_y).text
                        if token in line_txt:
                            click_x = display_width(line_txt[: line_txt.index(token)]) + 2
                            found_pos = (click_x, row_y)
                            break
                    assert found_pos is not None, f"{token!r} not found in #note-tags lines"
                    await pilot.click("#note-tags", offset=found_pos)
                    await pilot.pause(0.1)

            assert filtered_tags == ["ความเชื่อมั่น", "日本語", "機械学習"]

            # 5) AIAssistantModal Tab 2 Q&A renders Thai Markdown cleanly without raw ** or backticks
            app.action_page("notes")
            await pilot.pause(0.1)
            modal = AIAssistantModal(app.vault.notes["con_thai_main"], app.vault)
            app.push_screen(modal)
            await pilot.pause(0.25)
            await pilot.click("#ai-tab-2")
            await pilot.pause(0.1)
            await pilot.click("#pill-mode-qa")
            await pilot.pause(0.1)

            thai_answer = (
                "**2. ทดลองใช้งานได้ที่นี่**\n"
                "- คำว่า**สำคัญ**นี้ อ่าน [[con_jp_side]] แล้วกด `Approve`\n"
                "- อ้างอิงโน้ต con_thai_main และ _หมายเหตุ_"
            )
            modal._qa_history = [("สรุปโน้ตนี้หน่อย", thai_answer)]
            modal._render_tab2_view()
            await pilot.pause(0.1)

            qa_view = modal.query_one("#ai-diff-view", Static)
            qa_plain = str(qa_view.render())
            assert "Q1: สรุปโน้ตนี้หน่อย" in qa_plain
            assert "2. ทดลองใช้งานได้ที่นี่" in qa_plain
            assert "คำว่าสำคัญนี้" in qa_plain
            assert "Approve" in qa_plain
            assert "con_thai_main" in qa_plain
            assert "**" not in qa_plain
            assert "`Approve`" not in qa_plain

    asyncio.run(_run())
