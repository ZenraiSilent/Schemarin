"""text_utils.py — Multilingual Unicode grapheme, display-width, wrapping, and Q&A Markdown helpers."""
from __future__ import annotations

import re
import unicodedata

from rich.text import Text

try:
    from schemarin.model import COMBINING_MARK_RANGES
except ImportError:
    from model import COMBINING_MARK_RANGES

try:
    from rich.cells import cell_len as _rich_cell_len
except ImportError:
    _rich_cell_len = None

# Thai & Lao leading vowels (must not be left stranded at line/truncation ends)
LEADING_VOWELS = frozenset("เแโใไເແໂໃໄ")
# Thai & Lao dependent following spacing vowels (cell_len == 1, but belong tightly to preceding consonant)
FOLLOWING_DEPENDENT_VOWELS = frozenset("ำะาๅຳະາ")


def _char_cell_len(ch: str) -> int:
    if _rich_cell_len is not None:
        return _rich_cell_len(ch)
    cat = unicodedata.category(ch)
    if cat in ("Mn", "Mc", "Me", "Cf"):
        return 0
    if unicodedata.east_asian_width(ch) in ("W", "F"):
        return 2
    return 1


def display_width(text: str) -> int:
    """Return exact terminal display cell width for multilingual strings (Thai, CJK, Latin, etc.)."""
    if not text:
        return 0
    if _rich_cell_len is not None:
        return _rich_cell_len(text)
    return sum(_char_cell_len(ch) for ch in text)


def split_graphemes(text: str) -> list[tuple[str, int]]:
    """Split text into `(cluster, cell_width)` tuples keeping combining marks & ZWJ sequences atomic."""
    clusters: list[tuple[str, int]] = []
    for ch in text:
        cw = _char_cell_len(ch)
        cat = unicodedata.category(ch)
        if clusters and clusters[-1][0].endswith("\u200d"):
            prev_s, prev_w = clusters[-1]
            clusters[-1] = (prev_s + ch, prev_w)
            continue
        if (cw == 0 or cat in ("Mn", "Mc", "Me")) and clusters:
            prev_s, prev_w = clusters[-1]
            clusters[-1] = (prev_s + ch, prev_w)
        elif cw > 0:
            clusters.append((ch, cw))
        else:
            clusters.append((ch, 0))
    return clusters


def truncate_cells(text: str, max_cells: int, ellipsis: str = "…") -> str:
    """Truncate text to at most `max_cells` terminal columns without breaking graphemes or Thai/Lao vowels."""
    if max_cells <= 0 or not text:
        return ""
    if display_width(text) <= max_cells:
        return text

    ell_w = display_width(ellipsis)
    if max_cells <= ell_w:
        return ellipsis if ell_w <= max_cells else "." * max_cells

    budget = max_cells - ell_w
    clusters = split_graphemes(text)
    kept: list[tuple[str, int]] = []
    used = 0
    cut_idx = len(clusters)

    for idx, (cl, cw) in enumerate(clusters):
        if used + cw > budget:
            cut_idx = idx
            break
        kept.append((cl, cw))
        used += cw

    # If the first dropped cluster is a dependent Thai/Lao following vowel (e.g. ำ, ะ, า),
    # back off one base consonant so words like "ทองคำ" truncate to "ทอง…" instead of "ทองค…".
    if (
        cut_idx < len(clusters)
        and clusters[cut_idx][0]
        and clusters[cut_idx][0][0] in FOLLOWING_DEPENDENT_VOWELS
        and len(kept) > 1
        and not kept[-1][0].isspace()
    ):
        kept.pop()

    # Trim dangling leading vowels (เ แ โ ใ ไ) and trailing whitespace before appending ellipsis
    while len(kept) > 1 and (
        (kept[-1][0] and kept[-1][0][0] in LEADING_VOWELS)
        or kept[-1][0].isspace()
    ):
        kept.pop()

    return "".join(cl for cl, _ in kept) + ellipsis


def pad_cells(text: str, width: int, align: str = "left", ellipsis: str = "…") -> str:
    """Truncate and pad `text` to exact terminal column `width` (aligned across Thai, CJK, and ASCII)."""
    if width <= 0:
        return ""
    fitted = truncate_cells(text, width, ellipsis=ellipsis)
    pad = max(0, width - display_width(fitted))
    if align == "right":
        return (" " * pad) + fitted
    if align == "center":
        left = pad // 2
        return (" " * left) + fitted + (" " * (pad - left))
    return fitted + (" " * pad)


def truncate_rich_text(text: Text, max_cells: int, ellipsis: str = "…") -> Text:
    """Grapheme- and Thai/Lao-vowel-safe truncation of a styled Rich `Text` object."""
    if max_cells <= 0:
        return Text("", no_wrap=text.no_wrap, overflow=text.overflow)
    plain = text.plain
    if display_width(plain) <= max_cells:
        return text

    cut_str = truncate_cells(plain, max_cells, ellipsis=ellipsis)
    if ellipsis and cut_str.endswith(ellipsis):
        prefix_len = len(cut_str) - len(ellipsis)
    else:
        prefix_len = len(cut_str)

    out = text[:prefix_len]
    out.no_wrap = text.no_wrap
    out.overflow = text.overflow
    if ellipsis:
        tail_style = out.spans[-1].style if out.spans else out.style
        out.append(ellipsis, style=tail_style)
    return out


def wrap_multilingual_text(text: str, max_cells: int) -> str:
    """Wrap text within `max_cells` without splitting Thai/Lao dependent vowels (`ำ ะ า`) or stranding `เ แ โ ใ ไ`."""
    if not text or max_cells <= 2:
        return text

    out_lines: list[str] = []
    for para in text.split("\n"):
        if display_width(para) <= max_cells:
            out_lines.append(para)
            continue

        clusters = split_graphemes(para)
        buf: list[tuple[str, int]] = []
        buf_w = 0
        last_space_idx = -1

        for cl, cw in clusters:
            if not buf and cl.isspace() and out_lines:
                # Skip leading spaces on continuation lines
                continue
            if buf and buf_w + cw > max_cells:
                if last_space_idx > 0:
                    line_str = "".join(c for c, _ in buf[:last_space_idx]).rstrip()
                    out_lines.append(line_str)
                    rem = buf[last_space_idx + 1 :]
                    buf = []
                    buf_w = 0
                    last_space_idx = -1
                    for r_cl, r_cw in rem:
                        if not buf and r_cl.isspace():
                            continue
                        if r_cl.isspace():
                            last_space_idx = len(buf)
                        buf.append((r_cl, r_cw))
                        buf_w += r_cw
                else:
                    cut = len(buf)
                    # Avoid starting the next line with a dependent following vowel (ำ ะ า ๅ)
                    if cl and cl[0] in FOLLOWING_DEPENDENT_VOWELS and cut > 1:
                        cut -= 1
                    # Avoid stranding a leading vowel (เ แ โ ใ ไ) at the end of the line
                    while cut > 1 and buf[cut - 1][0] and buf[cut - 1][0][0] in LEADING_VOWELS:
                        cut -= 1
                    out_lines.append("".join(c for c, _ in buf[:cut]))
                    rem = buf[cut:]
                    buf = []
                    buf_w = 0
                    last_space_idx = -1
                    for r_cl, r_cw in rem:
                        if r_cl.isspace():
                            last_space_idx = len(buf)
                        buf.append((r_cl, r_cw))
                        buf_w += r_cw

            if cl.isspace():
                if not buf:
                    continue
                last_space_idx = len(buf)
            buf.append((cl, cw))
            buf_w += cw

        if buf:
            out_lines.append("".join(c for c, _ in buf).rstrip())

    return "\n".join(out_lines)


# Single-pass inline Markdown tokenizer with strict precedence:
# 1. `inline code` (including multi-backtick ``a`b``) FIRST (protects inner ** / _ / [[ ]])
# 2. [[wikilink]] or [[target|alias]]
# 3. **bold** (no outer \b so tight Thai/CJK spans like คำว่า**สำคัญ**นี้ render bold)
# 4. __bold__ (guarded from snake_case identifiers & combining marks)
# 5. *italic* (non-space flanked)
# 6. _italic_ (strictly \w+combining-mark guarded so con_epistemic_claims stays literal)
_WORD_OR_MARK = rf"[\w{COMBINING_MARK_RANGES}]"
_INLINE_MD_RE = re.compile(
    r"(`+)([^\n]+?)\1"
    r"|\[\[([^\]|#\n]+)(?:#[^\]|\n]*)?(?:\|([^\]\n]+))?\]\]"
    r"|\*\*(?!\s)(.+?)(?<!\s)\*\*"
    rf"|(?<!{_WORD_OR_MARK})__(?!\s)([^_\n]+?)(?<!\s)__(?!{_WORD_OR_MARK})"
    r"|\*(?!\s)([^\*\n]+?)(?<!\s)\*"
    rf"|(?<!{_WORD_OR_MARK})_(?!\s)([^_\n]+?)(?<!\s)_(?!{_WORD_OR_MARK})"
)
_ATX_HEADING_RE = re.compile(r"^[ \t]*(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$")
_BULLET_RE = re.compile(r"^([ \t]*)[-*•][ \t]+(.*)$")
_ORDERED_RE = re.compile(r"^([ \t]*)(\d+\.)[ \t]+(.*)$")
_QUOTE_RE = re.compile(r"^[ \t]*>[ \t]?(.*)$")
_HR_RE = re.compile(r"^[ \t]*(?:[-*_][ \t]*){3,}$")


def _combine_style(base: str, extra: str) -> str:
    if not base:
        return extra
    if not extra:
        return base
    if extra in base.split():
        return base
    return f"{base} {extra}"


def _append_inline_markdown(
    out: Text,
    line: str,
    pal: dict[str, str],
    base_style: str = "",
    depth: int = 0,
) -> None:
    pos = 0
    fg = pal.get("fg", "#E6E8EE")
    accent = pal.get("accent", "#7CE0C3")
    warn = pal.get("warn", "#E5C07B")

    for m in _INLINE_MD_RE.finditer(line):
        if m.start() > pos:
            out.append(line[pos : m.start()], style=base_style or fg)
        if m.group(2) is not None:
            # Inline `code` (supports multi-backtick spans)
            out.append(m.group(2), style=warn)
        elif m.group(3) is not None:
            # [[wikilink]] or [[target|alias]]
            label = (m.group(4) or m.group(3)).strip()
            out.append(label, style=f"underline {accent}")
        elif m.group(5) is not None:
            # **bold** — recurse so nested `code` or [[link]] inside bold still render cleanly
            bold_style = _combine_style(base_style or fg, "bold")
            if depth < 2:
                _append_inline_markdown(out, m.group(5), pal, base_style=bold_style, depth=depth + 1)
            else:
                out.append(m.group(5), style=bold_style)
        elif m.group(6) is not None:
            # __bold__
            bold_style = _combine_style(base_style or fg, "bold")
            if depth < 2:
                _append_inline_markdown(out, m.group(6), pal, base_style=bold_style, depth=depth + 1)
            else:
                out.append(m.group(6), style=bold_style)
        elif m.group(7) is not None:
            # *italic*
            italic_style = _combine_style(base_style or fg, "italic")
            if depth < 2:
                _append_inline_markdown(out, m.group(7), pal, base_style=italic_style, depth=depth + 1)
            else:
                out.append(m.group(7), style=italic_style)
        elif m.group(8) is not None:
            # _italic_
            italic_style = _combine_style(base_style or fg, "italic")
            if depth < 2:
                _append_inline_markdown(out, m.group(8), pal, base_style=italic_style, depth=depth + 1)
            else:
                out.append(m.group(8), style=italic_style)
        pos = m.end()

    if pos < len(line):
        out.append(line[pos:], style=base_style or fg)


def render_markdown_to_rich(md_text: str, pal: dict[str, str]) -> Text:
    """Render lightweight Markdown (headings, bullets, code, bold, italic, wikilinks) into Rich `Text`."""
    out = Text()
    if not md_text:
        return out

    primary = pal.get("primary", "#8B9CFF")
    accent = pal.get("accent", "#7CE0C3")
    muted = pal.get("muted", "#7A8194")
    fg = pal.get("fg", "#E6E8EE")

    lines = md_text.replace("\r\n", "\n").split("\n")
    in_fence = False
    fence_char = ""
    fence_len = 0
    emitted = False

    def _newline_if_needed() -> None:
        nonlocal emitted
        if emitted:
            out.append("\n")
        emitted = True

    for line in lines:
        stripped = line.lstrip(" \t")
        if not in_fence and (stripped.startswith("```") or stripped.startswith("~~~")):
            marker = stripped[0]
            run = 0
            while run < len(stripped) and stripped[run] == marker:
                run += 1
            if run >= 3 and (marker != "`" or "`" not in stripped[run:]):
                in_fence = True
                fence_char = marker
                fence_len = run
                lang = stripped[run:].strip()
                if lang:
                    _newline_if_needed()
                    out.append(f"  [{lang}]", style=muted)
                continue
        elif in_fence:
            if stripped.startswith(fence_char):
                run = 0
                while run < len(stripped) and stripped[run] == fence_char:
                    run += 1
                if run >= fence_len and stripped[run:].strip() == "":
                    in_fence = False
                    fence_char = ""
                    fence_len = 0
                    continue
            _newline_if_needed()
            out.append(f"  {line}", style=accent)
            continue

        _newline_if_needed()
        if _HR_RE.match(line):
            out.append("─" * 36, style=muted)
            continue

        hm = _ATX_HEADING_RE.match(line)
        if hm:
            lvl = len(hm.group(1))
            h_color = primary if lvl <= 2 else accent
            _append_inline_markdown(out, hm.group(2), pal, base_style=f"bold {h_color}")
            continue

        bm = _BULLET_RE.match(line)
        if bm:
            out.append(f"{bm.group(1)}• ", style=accent)
            _append_inline_markdown(out, bm.group(2), pal, base_style=fg)
            continue

        om = _ORDERED_RE.match(line)
        if om:
            out.append(f"{om.group(1)}{om.group(2)} ", style=f"bold {accent}")
            _append_inline_markdown(out, om.group(3), pal, base_style=fg)
            continue

        qm = _QUOTE_RE.match(line)
        if qm:
            out.append("│ ", style=muted)
            _append_inline_markdown(out, qm.group(1), pal, base_style=f"italic {muted}")
            continue

        _append_inline_markdown(out, line, pal, base_style=fg)

    return out
