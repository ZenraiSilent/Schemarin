"""
schemarin.modals — Shared spatial-navigation helpers, focusable chips, and TUI modal screens.

Re-exported from `schemarin.app` (and root `app.py`) for full backward compatibility.
"""
from __future__ import annotations

from datetime import date
import hashlib
from pathlib import Path
import re
import sys
import time
from typing import Any
import urllib.error

from rich.console import RenderableType
from rich.text import Text
from textual import events, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen, Screen
from textual.widget import Widget
from textual.widgets import (
    Button, Checkbox, ContentSwitcher, DataTable, Input, Label, ListItem, ListView,
    OptionList, Select, SelectionList, Static, TextArea, Tree,
)
from textual.widgets.option_list import Option
from textual.widgets.selection_list import Selection

try:
    from schemarin.monkey_patches import (
        VaultCheckbox, VaultOptionList, VaultSelect, VaultSelectionList, VaultVerticalScroll,
    )
    from schemarin.graph import PALETTES, GraphView
    from schemarin.history import (
        DayActivityItem, RevisionRecord, TrashItem, _atomic_write_text, _current_note_text, compute_unified_diff, empty_trash,
        ensure_baseline_revision, list_revisions, list_trash, purge_trash_item,
        restore_trash_item, rollback_note_revision, snapshot_note,
    )
    from schemarin.model import (
        BUILT_IN_SANDBOX_IDS, TYPES, VAULT_TEMPLATES, Claim, Link, Note, Vault, VaultProfile,
        create_vault_from_template, delete_vault_profile, ensure_diary_vault, ensure_guide_vault,
        load_vault, load_vault_profiles_store, parse_note_content, render_note_markdown,
        reset_guide_vault, reset_sandbox_vault, set_active_vault_profile, slugify_vault_id,
        upsert_vault_profile,
    )
    from schemarin.text_utils import display_width, render_markdown_to_rich, truncate_cells
except ImportError:
    from monkey_patches import (
        VaultCheckbox, VaultOptionList, VaultSelect, VaultSelectionList, VaultVerticalScroll,
    )
    from graph import PALETTES, GraphView
    from history import (
        DayActivityItem, RevisionRecord, TrashItem, _atomic_write_text, _current_note_text, compute_unified_diff, empty_trash,
        ensure_baseline_revision, list_revisions, list_trash, purge_trash_item,
        restore_trash_item, rollback_note_revision, snapshot_note,
    )
    from model import (
        BUILT_IN_SANDBOX_IDS, TYPES, VAULT_TEMPLATES, Claim, Link, Note, Vault, VaultProfile,
        create_vault_from_template, delete_vault_profile, ensure_diary_vault, ensure_guide_vault,
        load_vault, load_vault_profiles_store, parse_note_content, render_note_markdown,
        reset_guide_vault, reset_sandbox_vault, set_active_vault_profile, slugify_vault_id,
        upsert_vault_profile,
    )
    from text_utils import display_width, render_markdown_to_rich, truncate_cells

try:
    from schemarin.ai import (
        AIAnalysisResult, AIAssistant, AIConfig, AINoteDraft, AIOrganization, AIProfile, AISummary,
        CrossVaultAudit, LocalHeuristicAssistant, PROVIDER_PRESETS, REASONING_EFFORT_OPTIONS,
        _enforce_frontmatter_id, _extract_http_error_detail, _resolve_provider_env_key, clear_analysis_cache,
        compute_local_cross_vault_audit, delete_profile, describe_ai_mode, fetch_provider_models,
        load_profiles_store, mask_api_key, normalize_reasoning_effort,
        resolve_active_profile_info, resolve_ai_config, set_active_profile, slugify_profile_id,
        test_ai_connection, upsert_profile,
    )
except ImportError:
    try:
        from ai import (
            AIAnalysisResult, AIAssistant, AIConfig, AINoteDraft, AIOrganization, AIProfile, AISummary,
            CrossVaultAudit, LocalHeuristicAssistant, PROVIDER_PRESETS, REASONING_EFFORT_OPTIONS,
            _enforce_frontmatter_id, _extract_http_error_detail, _resolve_provider_env_key, clear_analysis_cache,
            compute_local_cross_vault_audit, delete_profile, describe_ai_mode, fetch_provider_models,
            load_profiles_store, mask_api_key, normalize_reasoning_effort,
            resolve_active_profile_info, resolve_ai_config, set_active_profile, slugify_profile_id,
            test_ai_connection, upsert_profile,
        )
    except ImportError:
        AIAnalysisResult = None
        AIAssistant = None
        AIConfig = None
        AINoteDraft = None
        AIOrganization = None
        AIProfile = None
        AISummary = None
        CrossVaultAudit = None
        LocalHeuristicAssistant = None
        PROVIDER_PRESETS = {}
        REASONING_EFFORT_OPTIONS = (("", "Default (Provider)"), ("none", "Off (No Reasoning)"), ("low", "Low"), ("medium", "Medium"), ("high", "High"))
        _enforce_frontmatter_id = None
        _extract_http_error_detail = None
        _resolve_provider_env_key = None
        clear_analysis_cache = None
        compute_local_cross_vault_audit = None
        delete_profile = None
        describe_ai_mode = None
        fetch_provider_models = None
        load_profiles_store = None
        mask_api_key = None
        normalize_reasoning_effort = None
        resolve_active_profile_info = None
        resolve_ai_config = None
        set_active_profile = None
        slugify_profile_id = None
        test_ai_connection = None
        upsert_profile = None

try:
    from schemarin.refactor import (
        RefactorPlan,
        _rewrite_body_wikilinks,
        _rewrite_frontmatter_links,
        _split_frontmatter_and_body,
        execute_refactor_plan,
        has_refactor_undo,
        list_broken_link_targets,
        plan_redirect_broken_link,
        plan_rename_note_id,
        undo_last_refactor,
        validate_note_id,
    )
except ImportError:
    try:
        from refactor import (
            RefactorPlan,
            _rewrite_body_wikilinks,
            _rewrite_frontmatter_links,
            _split_frontmatter_and_body,
            execute_refactor_plan,
            has_refactor_undo,
            list_broken_link_targets,
            plan_redirect_broken_link,
            plan_rename_note_id,
            undo_last_refactor,
            validate_note_id,
        )
    except ImportError:
        RefactorPlan = None
        _rewrite_body_wikilinks = None
        _rewrite_frontmatter_links = None
        _split_frontmatter_and_body = None
        execute_refactor_plan = None
        has_refactor_undo = None
        list_broken_link_targets = None
        plan_redirect_broken_link = None
        plan_rename_note_id = None
        undo_last_refactor = None
        validate_note_id = None

try:
    from schemarin.embeddings import (
        EmbeddingError,
        embedding_index_status,
        hybrid_search,
        index_vault,
        resolve_embedding_config,
    )
except ImportError:
    try:
        from embeddings import (
            EmbeddingError,
            embedding_index_status,
            hybrid_search,
            index_vault,
            resolve_embedding_config,
        )
    except ImportError:
        EmbeddingError = RuntimeError
        embedding_index_status = None
        hybrid_search = None
        index_vault = None
        resolve_embedding_config = None


def _app_attr(name: str, default: Any) -> Any:
    """Resolve hook via schemarin.app if loaded so test patches on app_mod work seamlessly."""
    app_mod = sys.modules.get("schemarin.app") or sys.modules.get("app")
    if app_mod is not None and hasattr(app_mod, name):
        return getattr(app_mod, name)
    return default


def _safe_call_from_thread(screen: ModalScreen, fn: Any, *args: Any) -> None:
    """Safely dispatch a worker thread callback only if the modal & app are still mounted."""
    if not getattr(screen, "is_mounted", False):
        return
    try:
        app = screen.app
    except Exception:
        return
    if not getattr(app, "is_running", True):
        return
    try:
        app.call_from_thread(fn, *args)
    except Exception:
        pass


_NON_CHAT_MODEL_TOKENS = (
    "embed",
    "aqa",
    "imagen",
    "veo",
    "tts",
    "whisper",
    "dall-e",
    "moderation",
    "rerank",
    "babbage",
    "davinci",
    "realtime",
    "transcribe",
    "lyria",
)


def _partition_chat_models(models: list[str]) -> tuple[list[str], list[str]]:
    """Separate likely chat models from embedding/image/audio/legacy models."""
    chat: list[str] = []
    other: list[str] = []
    for mid in models:
        low = mid.lower()
        if any(tok in low for tok in _NON_CHAT_MODEL_TOKENS) or low.endswith("-audio"):
            other.append(mid)
        else:
            chat.append(mid)
    return chat, other


_BODY_CLAIM_NUM_RE = re.compile(r"^[ \t]*[-*•][ \t]*\[c(\d+)\]", re.M)
_YAML_CLAIM_NUM_RE = re.compile(r"^[ \t]*-?[ \t]*id:[ \t]*['\"]?c(\d+)['\"]?[ \t]*$", re.M)
_HEADING_PREFIX_RE = re.compile(r"^[ \t]*#{1,6}(?:[ \t]+|$)")
_VALID_CLAIM_STATUSES = ("active", "pending", "disputed", "deprecated")


def build_markdown_table(rows: int, cols: int) -> str:
    """Build a standard GFM Markdown table with ``rows`` (>= 2) total rows and ``cols`` (>= 1) columns."""
    r_count = max(2, min(20, int(rows)))
    c_count = max(1, min(12, int(cols)))
    lines = [
        "| " + " | ".join(f"Header {c}" for c in range(1, c_count + 1)) + " |",
        "| " + " | ".join("---" for _ in range(c_count)) + " |",
    ]
    for r in range(2, r_count + 1):
        lines.append("| " + " | ".join(f"Cell {r}:{c}" for c in range(1, c_count + 1)) + " |")
    return "\n".join(lines)


def next_claim_id_from_text(text: str) -> str:
    """Return the next unused ``cN`` claim identifier across note body and YAML frontmatter."""
    max_n = 0
    for pattern in (_BODY_CLAIM_NUM_RE, _YAML_CLAIM_NUM_RE):
        for m in pattern.finditer(text or ""):
            try:
                max_n = max(max_n, int(m.group(1)))
            except ValueError:
                pass
    return f"c{max_n + 1}"


def format_okf_claim_line(
    claim_id: str,
    statement: str,
    status: str = "active",
    confidence: float = 0.85,
    source: str = "",
) -> str:
    """Format an inline OKF claim bullet matching ``schemarin.model.CLAIM_LINE``."""
    cid = re.sub(r"\W+", "", (claim_id or "").strip()) or "c1"
    stmt = " ".join((statement or "").strip().splitlines()) or "Claim statement"
    conf = max(0.0, min(1.0, float(confidence)))
    st_low = (status or "active").strip().lower()
    st = st_low if st_low in _VALID_CLAIM_STATUSES else "active"
    src = " ".join((source or "").strip().splitlines()).replace("(", "").replace(")", "").replace(",", " ").strip()
    meta_parts = [st, f"conf: {conf:.2f}"]
    if src:
        meta_parts.append(f"src: {src}")
    return f"- [{cid}] {stmt} ({', '.join(meta_parts)})"


def toggle_inline_wrap(selected: str, prefix: str, suffix: str, placeholder: str) -> tuple[str, int, int]:
    """Wrap or unwrap ``selected`` text with ``prefix``/``suffix``, returning `(text, sel_lo, sel_hi)`."""
    if not selected:
        out = f"{prefix}{placeholder}{suffix}"
        return out, len(prefix), len(prefix) + len(placeholder)
    double_bold_for_italic = (
        prefix == "*"
        and suffix == "*"
        and selected.startswith("**")
        and selected.endswith("**")
        and not (selected.startswith("***") and selected.endswith("***"))
    )
    if (
        not double_bold_for_italic
        and len(selected) >= len(prefix) + len(suffix)
        and selected.startswith(prefix)
        and selected.endswith(suffix)
    ):
        inner = selected[len(prefix) : len(selected) - len(suffix)]
        return inner, 0, len(inner)
    wrapped = f"{prefix}{selected}{suffix}"
    return wrapped, len(prefix), len(prefix) + len(selected)


def apply_heading_prefix(line: str, level: int) -> str:
    """Apply or replace a Markdown heading prefix (`#`..`######`) on a single line."""
    lvl = max(1, min(6, int(level)))
    stripped = _HEADING_PREFIX_RE.sub("", line).lstrip()
    return f"{'#' * lvl} {stripped}" if stripped else f"{'#' * lvl} "


def format_okf_wikilink(
    target: str,
    alias: str = "",
    relation: str = "",
    weight: float | None = None,
) -> str:
    """Format an OKF wikilink ``[[target|alias]] (rel: ..., w: ...)``."""
    raw_tgt = (target or "").strip()
    tgt = re.sub(r"^\[\[|\]\]$", "", raw_tgt).strip()
    al = (alias or "").strip()
    if "|" in tgt:
        t_part, a_part = tgt.split("|", 1)
        tgt = t_part.strip()
        if not al:
            al = a_part.strip()
    if "#" in tgt:
        tgt = tgt.split("#", 1)[0].strip()
    core = f"[[{tgt}|{al}]]" if al and al != tgt else f"[[{tgt}]]"
    rel = re.sub(r"^(?:rel|relation)\s*:\s*", "", (relation or "").strip(), flags=re.I).strip()
    has_rel = bool(rel and rel.lower() != "related")
    has_wt = weight is not None and abs(float(weight) - 1.0) > 1e-6
    if has_rel or has_wt:
        parts = [f"rel: {rel or 'related'}"]
        if weight is not None:
            wt = max(0.0, min(1.0, float(weight)))
            parts.append(f"w: {wt:.2f}")
        return f"{core} ({', '.join(parts)})"
    return core


def format_markdown_link(label: str, url: str, as_image: bool = False) -> str:
    """Format a standard Markdown hyperlink or image reference."""
    url_clean = (url or "").strip()
    lbl = (label or "").strip() or (Path(url_clean).stem if as_image and url_clean else url_clean or "link")
    url_fmt = f"<{url_clean}>" if (" " in url_clean and not (url_clean.startswith("<") and url_clean.endswith(">"))) else url_clean
    return f"![{lbl}]({url_fmt})" if as_image else f"[{lbl}]({url_fmt})"


def list_vault_assets(vault: Vault | None, max_items: int = 200) -> list[str]:
    """List non-Markdown asset/document paths inside `vault.root`, prioritizing `assets/`."""
    if vault is None or vault.root is None or not vault.root.is_dir():
        return []
    root_res = vault.root.resolve()
    assets: list[str] = []
    try:
        for p in root_res.rglob("*"):
            if not p.is_file():
                continue
            try:
                rel = p.relative_to(root_res)
            except ValueError:
                continue
            if any(part.startswith(".") for part in rel.parts):
                continue
            if p.suffix.lower() == ".md":
                continue
            assets.append(rel.as_posix())
    except OSError:
        return []
    assets.sort(key=lambda s: (0 if s.lower().startswith("assets/") else 1, s.lower()))
    return assets[:max_items]


def find_text_matches(
    text: str,
    query: str,
    case_sensitive: bool = False,
) -> list[tuple[tuple[int, int], tuple[int, int]]]:
    """Find non-overlapping occurrences of `query` in `text`, returning `((row, col0), (row, col1))`."""
    if not query or not text:
        return []
    pat = re.compile(re.escape(query), flags=0 if case_sensitive else re.IGNORECASE)
    lines = text.split("\n")
    if "\n" not in query:
        out: list[tuple[tuple[int, int], tuple[int, int]]] = []
        for r, line in enumerate(lines):
            for m in pat.finditer(line):
                out.append(((r, m.start()), (r, m.end())))
        return out

    # Multi-line query fallback using character offset to (row, col)
    offsets: list[int] = []
    acc = 0
    for line in lines:
        offsets.append(acc)
        acc += len(line) + 1

    def _to_loc(ch_idx: int) -> tuple[int, int]:
        lo, hi = 0, len(offsets) - 1
        while lo <= hi:
            mid = (lo + hi) // 2
            if offsets[mid] <= ch_idx:
                lo = mid + 1
            else:
                hi = mid - 1
        row = max(0, hi)
        return (row, ch_idx - offsets[row])

    matches: list[tuple[tuple[int, int], tuple[int, int]]] = []
    for m in pat.finditer(text):
        matches.append((_to_loc(m.start()), _to_loc(m.end())))
    return matches


def _focused_chip_text(widget: Widget, content: RenderableType) -> Text:
    """Return bold themed Text matching Style 1 ($panel) focus styling."""
    plain = content.plain if isinstance(content, Text) else str(content)
    try:
        pal = widget.app.pal
    except Exception:
        pal = PALETTES[True]
    col = pal["error"] if widget.has_class("-danger") else pal["accent"]
    return Text(plain, style=f"bold {col}", no_wrap=True)


def _is_widget_effectively_visible(w: Widget, root: Widget) -> bool:
    """Return True if ``w`` is a focusable, laid-out, non-container control in ``root``."""
    if isinstance(w, VerticalScroll):
        return False
    if not (w.can_focus and not w.disabled and w.display and w.visible):
        return False
    reg = getattr(w, "region", None)
    if reg is None or reg.width <= 0 or reg.height <= 0:
        return False
    cur_p: Widget | None = w
    while cur_p is not None and cur_p is not root:
        if not cur_p.display:
            return False
        parent = getattr(cur_p, "parent", None)
        if isinstance(parent, ContentSwitcher) and parent.current and cur_p.id != parent.current:
            return False
        cur_p = parent if isinstance(parent, Widget) else None
    return True


def _move_focus_2d(
    screen: Screen,
    direction: str,
    from_widget: Widget | None = None,
    root: Widget | list[Widget] | tuple[Widget, ...] | None = None,
) -> bool:
    """Move focus spatially across visible interactive widgets on ``screen`` (or within ``root``)."""
    cur = from_widget or getattr(screen, "focused", None)
    if root is None:
        raw_nodes = list(screen.query("*"))
    else:
        roots = list(root) if isinstance(root, (list, tuple)) else [root]
        seen_ids: set[int] = set()
        raw_nodes = []
        for r in roots:
            for w in (r, *r.query("*")):
                oid = id(w)
                if oid not in seen_ids:
                    seen_ids.add(oid)
                    raw_nodes.append(w)

    candidates = [
        w for w in raw_nodes
        if w is not cur and _is_widget_effectively_visible(w, screen)
    ]
    if not candidates:
        return False
    if cur is None or getattr(cur, "region", None) is None:
        candidates.sort(key=lambda w: (w.region.y, w.region.x))
        candidates[0].focus(scroll_visible=True)
        return True

    cr = cur.region
    cx = cr.x + cr.width / 2.0
    cy = cr.y + cr.height / 2.0
    best: Widget | None = None
    best_score = float("inf")

    for w in candidates:
        wr = w.region
        wx = wr.x + wr.width / 2.0
        wy = wr.y + wr.height / 2.0

        if direction == "right":
            if not (wr.x >= cr.right - 0.5 or (wx > cx + 0.5 and wr.right > cr.right)):
                continue
            dx = max(0.0, wr.x - cr.right) if wr.x >= cr.right else max(0.5, wx - cx)
            v_overlap = wr.y < cr.bottom and cr.y < wr.bottom
            edge_dy = 0.0 if v_overlap else min(abs(wr.y - cr.bottom), abs(cr.y - wr.bottom))
            same_row_bonus = 0.0 if abs(wy - cy) <= 1.5 else (15.0 if v_overlap else 40.0)
            score = same_row_bonus + dx + edge_dy * 6.0 + abs(wy - cy) * 0.5
        elif direction == "left":
            if not (wr.right <= cr.x + 0.5 or (wx < cx - 0.5 and wr.x < cr.x)):
                continue
            dx = max(0.0, cr.x - wr.right) if wr.right <= cr.x else max(0.5, cx - wx)
            v_overlap = wr.y < cr.bottom and cr.y < wr.bottom
            edge_dy = 0.0 if v_overlap else min(abs(wr.y - cr.bottom), abs(cr.y - wr.bottom))
            same_row_bonus = 0.0 if abs(wy - cy) <= 1.5 else (15.0 if v_overlap else 40.0)
            score = same_row_bonus + dx + edge_dy * 6.0 + abs(wy - cy) * 0.5
        elif direction == "down":
            if not (wy > cy + 0.5 and wr.y >= cr.y + 1):
                continue
            dy = max(0.0, wr.y - cr.bottom) if wr.y >= cr.bottom else max(0.5, wy - cy)
            h_overlap = wr.x < cr.right and cr.x < wr.right
            edge_dx = 0.0 if h_overlap else min(abs(wr.x - cr.right), abs(cr.x - wr.right))
            score = dy * 4.0 + edge_dx + 0.05 * abs(wx - cx)
        elif direction == "up":
            if not (wy < cy - 0.5 and wr.bottom <= cr.bottom - 1):
                continue
            dy = max(0.0, cr.y - wr.bottom) if wr.bottom <= cr.y else max(0.5, cy - wy)
            h_overlap = wr.x < cr.right and cr.x < wr.right
            edge_dx = 0.0 if h_overlap else min(abs(wr.x - cr.right), abs(cr.x - wr.right))
            score = dy * 4.0 + edge_dx + 0.05 * abs(wx - cx)
        else:
            return False

        if score < best_score:
            best_score = score
            best = w

    if best is None:
        return False
    best.focus(scroll_visible=(best.id != "note-body"))
    return True


def _handle_spatial_nav_key(screen: Screen, event: events.Key) -> bool:
    """Shared basic-key handler: Space activates Buttons, arrows navigate within zone/screen."""
    focused = getattr(screen, "focused", None)
    if event.key == "space" and isinstance(focused, Button):
        focused.action_press()
        event.stop()
        event.prevent_default()
        return True
    if event.key not in ("up", "down", "left", "right"):
        return False

    app = getattr(screen, "app", None)
    zone_root: Any = None
    if app is not None and len(getattr(app, "screen_stack", ())) == 1:
        finder = getattr(app, "_get_zone_scope_for_widget", None)
        if callable(finder):
            zone_root = finder(focused)

    if isinstance(focused, TextArea):
        if focused.id == "note-editor":
            row = focused.cursor_location[0] if getattr(focused, "cursor_location", None) else 0
            if event.key == "down":
                doc = getattr(focused, "document", None)
                line_count = getattr(doc, "line_count", 0)
                if line_count and row >= line_count - 1:
                    if app is not None and len(getattr(app, "screen_stack", ())) == 1 and callable(getattr(app, "_move_focus_2d", None)):
                        if app._move_focus_2d("down", from_widget=focused):
                            event.stop()
                            event.prevent_default()
                            return True
                    elif _move_focus_2d(screen, "down", from_widget=focused, root=zone_root):
                        event.stop()
                        event.prevent_default()
                        return True
            elif event.key == "up" and row <= 0:
                if app is not None and len(getattr(app, "screen_stack", ())) == 1 and callable(getattr(app, "_move_focus_2d", None)):
                    if app._move_focus_2d("up", from_widget=focused):
                        event.stop()
                        event.prevent_default()
                        return True
                elif _move_focus_2d(screen, "up", from_widget=focused, root=zone_root):
                    event.stop()
                    event.prevent_default()
                    return True
        return False
    if isinstance(focused, (GraphView, Tree, OptionList, SelectionList, DataTable)):
        return False
    if isinstance(focused, ListView):
        idx = focused.index
        count = len(focused.children)
        if event.key in ("left", "right"):
            pass
        elif event.key == "up" and (count == 0 or idx is None or idx <= 0):
            pass
        elif event.key == "down" and (count == 0 or idx is None or idx >= count - 1):
            pass
        else:
            return False
    elif isinstance(focused, Input) and event.key in ("left", "right"):
        return False
    elif isinstance(focused, Select) and getattr(focused, "expanded", False):
        return False

    if app is not None and len(getattr(app, "screen_stack", ())) == 1:
        mover = getattr(app, "_move_focus_2d", None)
        if callable(mover):
            if mover(event.key, from_widget=focused):
                event.stop()
                event.prevent_default()
                return True
            return False

    if _move_focus_2d(screen, event.key, from_widget=focused, root=zone_root):
        event.stop()
        event.prevent_default()
        return True
    fallback = getattr(app, "_scroll_notes_side_fallback", None)
    if zone_root is not None and callable(fallback) and fallback(focused, event.key):
        event.stop()
        event.prevent_default()
        return True
    return False


class NewNoteModal(ModalScreen[dict | None]):
    ALLOW_SELECT = False
    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
    ]

    def compose(self) -> ComposeResult:
        with Vertical(id="new-note-dialog"):
            yield Static("Create New Note", classes="section")
            with VaultVerticalScroll(id="new-note-body"):
                yield Static("Title", classes="modal-label")
                yield Input(placeholder="e.g. Graph Neural Networks", id="modal-title")
                yield Static("ID (optional, leave blank to auto-slug)", classes="modal-label")
                yield Input(placeholder="e.g. clm_gnn", id="modal-id")
                yield Static("→ Auto ID: not_...", id="modal-id-preview")
                yield Static("Type", classes="modal-label")
                yield VaultSelect[str]([(k, k) for k in TYPES], value="note", id="modal-type", allow_blank=False)
                yield Static("Tags (comma separated)", classes="modal-label")
                yield Input(placeholder="e.g. ai, ml, neural", id="modal-tags")
            with Horizontal(id="new-note-buttons"):
                yield Button("Cancel", variant="default", id="btn-cancel")
                yield Button("Create", variant="primary", id="btn-create")

    def on_key(self, event: events.Key) -> None:
        _handle_spatial_nav_key(self, event)

    def on_mount(self) -> None:
        self.query_one("#modal-title", Input).focus()
        self._update_preview()

    def _compute_slug(self, title: str, ntype: str, *, for_submit: bool = False) -> str:
        type_prefixes = {
            "claim": "clm_",
            "entity": "ent_",
            "concept": "con_",
            "event": "evt_",
            "place": "plc_",
            "procedure": "prc_",
            "source": "src_",
            "question": "qst_",
            "note": "not_",
        }
        slug = re.sub(r"[^a-z0-9_-]+", "_", title.lower()).strip("_")
        prefix = type_prefixes.get(ntype, "not_")
        if not slug:
            if for_submit and title.strip():
                digest = hashlib.sha1(title.strip().encode("utf-8")).hexdigest()[:8]
                return f"{prefix}note_{digest}"
            return f"{prefix}..."
        return slug if slug.startswith(prefix) else f"{prefix}{slug}"

    def _update_preview(self) -> None:
        try:
            title = self.query_one("#modal-title", Input).value.strip()
            raw_id = self.query_one("#modal-id", Input).value.strip().lower()
            ntype = self.query_one("#modal-type", Select).value or "note"
            preview = self.query_one("#modal-id-preview", Static)
            if raw_id:
                preview.update(Text(f"→ Custom ID: {raw_id}", style="italic"))
            else:
                computed = self._compute_slug(title, ntype, for_submit=bool(title))
                preview.update(Text(f"→ Auto ID: {computed}", style="italic"))
        except Exception:
            pass

    def on_input_changed(self, event: Input.Changed) -> None:
        self._update_preview()

    def on_select_changed(self, event: Select.Changed) -> None:
        self._update_preview()

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-cancel":
            self.dismiss(None)
        elif event.button.id == "btn-create":
            self._submit()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        self._submit()

    def _submit(self) -> None:
        title = self.query_one("#modal-title", Input).value.strip()
        if not title:
            self.notify("กรุณากรอกชื่อ Note Title", severity="warning")
            return
        ntype = self.query_one("#modal-type", Select).value or "note"
        raw_id = self.query_one("#modal-id", Input).value.strip().lower()
        if raw_id:
            if validate_note_id is not None:
                ok_id, norm_id, err = validate_note_id(raw_id)
                if not ok_id:
                    self.notify(err, severity="warning")
                    try:
                        self.query_one("#modal-id", Input).focus()
                    except Exception:
                        pass
                    return
                raw_id = norm_id
            elif any(sep in raw_id for sep in ("/", "\\", "..")) or any(ch.isspace() for ch in raw_id):
                self.notify(f"Invalid note ID '{raw_id}': use lowercase [a-z0-9_-] only.", severity="warning")
                return
        else:
            raw_id = self._compute_slug(title, ntype, for_submit=True)

        tags_raw = self.query_one("#modal-tags", Input).value
        tags = [t.strip().lstrip("#") for t in tags_raw.split(",") if t.strip()]

        self.dismiss({
            "title": title,
            "id": raw_id,
            "type": ntype,
            "tags": tags,
        })


class HelpModal(ModalScreen[None]):
    ALLOW_SELECT = False
    BINDINGS = [
        Binding("escape", "dismiss", "Close"),
    ]

    def compose(self) -> ComposeResult:
        with Vertical(id="help-dialog"):
            yield Static("◆ Schemarin Navigation & Workspace Guide", id="help-title")
            with VaultVerticalScroll(id="help-scroll"):
                with Horizontal(id="help-cols"):
                    with Vertical(classes="help-col"):
                        yield Static("Basic Keyboard & Mouse Control", classes="help-section")
                        yield self._row("Tab / S-Tab", "Switch between Header, Sidebar, Content & Footer zones")
                        yield self._row("Arrows ↑↓←→", "Move & select items cleanly within the focused zone")
                        yield self._row("Enter / Space", "Activate chip/button, open note, toggle item or menu")
                        yield self._row("Esc", "Close dialog, clear search results, or cancel editing")

                        yield Static("Topbar & Vault Profiles", classes="help-section")
                        yield self._row("▾ Vault Chip", "Open Vault Profiles to switch vaults or create templates")
                        yield self._row("Sandboxes", "Built-in Guide & Holiday Diary sandboxes with Reset Sandbox")
                        yield self._row("Home / Notes", "Page tabs at topbar; Trash opens Recycle Bin")
                        yield self._row("Footer Bar", "+ New Note, Reload, Quit, AI, Help & Settings")

                        yield Static("Notes & Staging Queue", classes="help-section")
                        yield self._row("Note Bar", "Back, Forward, + New, Edit, External, Pin, AI, History")
                        yield self._row("Staging Bar", "Prev, Approve, Reject, Undo, Next (auto-advances queue)")
                        yield self._row("Editor Bar", "Header Undo/Redo/Find/Preview + Save, Cancel & Ext")

                    with Vertical(classes="help-col"):
                        yield Static("Graph View Controls", classes="help-section")
                        yield self._row("Graph Canvas", "Tab to right dock: Fit, Dive, Layout, Zoom + / −")
                        yield self._row("Filter Side", "Search, Orphans, Tags, Color, Focus, Depth & Min wt")
                        yield self._row("Canvas Keys", "Arrows select/pan nodes · Enter opens · Space dives")

                        yield Static("Index, Settings & AI Workbench", classes="help-section")
                        yield self._row("Index Tabs", "Tags, Types, Relations & Sources; Detail in right pane")
                        yield self._row("AI Tabs", "Analyze & Tick, Draft & Diff, Cross-Vault, History")
                        yield self._row("Settings", "Theme toggle, AI Provider Profiles, Vaults & Trash")
                        yield self._row("Quick Find", "Use Home Search or Command Palette for instant jump")

            with Horizontal(id="help-close"):
                yield Button("Close", variant="primary", id="btn-close-help")

    def on_key(self, event: events.Key) -> None:
        _handle_spatial_nav_key(self, event)

    def _row(self, key: str, desc: str) -> Static:
        pal = self.app.pal
        t = Text(no_wrap=False, overflow="fold")
        t.append(f"  {key:<15}  ", f"bold {pal['warn']}")
        t.append(desc, pal["fg"])
        return Static(t, classes="help-row")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-close-help":
            self.dismiss(None)


class AIProfileModal(ModalScreen[bool]):
    """Modal for configuring AI provider presets, models, endpoints, fetch & advanced settings."""

    ALLOW_SELECT = False
    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
    ]

    def __init__(self, vault: Vault | None = None, profiles_path: str | Path | None = None) -> None:
        super().__init__()
        self.vault = vault
        self._profiles_path = profiles_path
        self._profiles: dict[str, Any] = {}
        self._active_id: str = "auto"
        self._selected_id: str = "auto"
        self._current_preset: str = ""
        self._changed: bool = False
        self._advanced_open: bool = False
        self._fetched_models: list[str] = []
        self._fetch_gen: int = 0
        self._test_gen: int = 0

    def compose(self) -> ComposeResult:
        preset_options = (
            [(str(meta["label"]), str(key)) for key, meta in PROVIDER_PRESETS.items()]
            if PROVIDER_PRESETS
            else [("OpenAI", "openai"), ("Custom", "custom")]
        )
        with Vertical(id="ai-profile-dialog"):
            yield Static("AI Provider & Profile Settings", id="ai-prof-title")
            with Horizontal(id="ai-prof-body"):
                with Vertical(id="ai-prof-list-col"):
                    yield VaultOptionList(id="ai-prof-list")
                    with Horizontal(id="ai-prof-list-actions"):
                        yield Button("+ New", id="btn-prof-new", variant="default")
                        yield Button("Delete", id="btn-prof-delete", variant="error")
                with VaultVerticalScroll(id="ai-prof-form-col"):
                    yield Static("Profile Name", classes="ai-prof-label-first")
                    yield Input(id="prof-name", placeholder="e.g. Work OpenRouter")
                    yield Static("Provider Preset", classes="ai-prof-label")
                    yield VaultSelect(preset_options, id="prof-preset", allow_blank=False)
                    yield Static("Base URL (OpenAI-compatible)", classes="ai-prof-label")
                    yield Input(id="prof-base-url", placeholder="https://api.openai.com/v1")
                    yield Static("Model", classes="ai-prof-label")
                    with Horizontal(id="prof-model-row"):
                        yield Input(id="prof-model", placeholder="Click 'Fetch Models' or type model ID...")
                        yield Button("Fetch Models", id="btn-prof-fetch-models", variant="default")
                    model_sel = VaultSelect([], id="prof-model-select", prompt="Select fetched model...", allow_blank=True)
                    model_sel.display = False
                    yield model_sel
                    yield Static("API Key (optional for localhost)", classes="ai-prof-label")
                    with Horizontal(id="prof-api-key-row"):
                        yield Input(id="prof-api-key", password=True, placeholder="sk-... (optional for localhost)")
                        yield Button("Show", id="btn-prof-toggle-key", variant="default")
                    yield _ActionChip("▸ Advanced Settings", id="btn-prof-advanced", classes="action-chip", on_activate=self._toggle_advanced)
                    adv_box = Vertical(id="ai-prof-advanced-box")
                    adv_box.display = False
                    with adv_box:
                        yield Static("Request Timeout (sec)", classes="ai-prof-label")
                        yield Input(id="prof-timeout", value="30.0", placeholder="30.0")
                        yield Static("Max Retries (0-5)", classes="ai-prof-label")
                        yield Input(id="prof-retries", value="2", placeholder="2")
                        yield Static("Temperature (0.0-2.0)", classes="ai-prof-label")
                        yield Input(id="prof-temperature", value="0.2", placeholder="0.2")
                        yield Static("Max Tokens (0 = default)", classes="ai-prof-label")
                        yield Input(id="prof-max-tokens", value="4096", placeholder="4096")
                        yield Static("Reasoning / Thinking", classes="ai-prof-label")
                        yield VaultSelect(
                            [(lbl, val) for val, lbl in REASONING_EFFORT_OPTIONS],
                            id="prof-reasoning",
                            value="",
                            allow_blank=False,
                        )
                        yield Static("Embedding Model (optional)", classes="ai-prof-label")
                        yield Input(id="prof-embed-model", placeholder="e.g. nomic-embed-text (blank = disabled)")
                        yield Static("Embedding Base URL (optional)", classes="ai-prof-label")
                        yield Input(id="prof-embed-base-url", placeholder="Blank = reuse profile Base URL")
                    yield Static("Loading profiles...", id="ai-prof-status")
            with Horizontal(id="ai-prof-buttons"):
                yield Button("Test Connection", id="btn-prof-test", variant="default")
                yield Button("Save", id="btn-prof-save-only", variant="default")
                yield Button("Activate & Save", id="btn-prof-save", variant="primary")
                yield Button("Cancel", id="btn-prof-cancel", variant="default")

    def on_key(self, event: events.Key) -> None:
        _handle_spatial_nav_key(self, event)

    def on_mount(self) -> None:
        self._reload_store()

    def _hide_fetched_models(self) -> None:
        self._fetched_models = []
        try:
            sel = self.query_one("#prof-model-select", Select)
            sel.display = False
            with sel.prevent(Select.Changed):
                sel.set_options([])
        except Exception:
            pass

    def _toggle_advanced(self) -> None:
        self._advanced_open = not self._advanced_open
        try:
            self.query_one("#ai-prof-advanced-box").display = self._advanced_open
            self.query_one("#btn-prof-advanced", _ActionChip).update(
                "▾ Advanced Settings" if self._advanced_open else "▸ Advanced Settings"
            )
            if self._advanced_open:
                self.call_after_refresh(lambda: self.query_one("#ai-prof-form-col").scroll_end(animate=False))
        except Exception:
            pass

    def _toggle_key_visibility(self) -> None:
        try:
            inp_key = self.query_one("#prof-api-key", Input)
            btn_tog = self.query_one("#btn-prof-toggle-key", Button)
            inp_key.password = not inp_key.password
            btn_tog.label = "Show" if inp_key.password else "Hide"
        except Exception:
            pass

    def _parse_advanced_inputs(self) -> tuple[float, int, float, int]:
        try:
            timeout = max(1.0, float(self.query_one("#prof-timeout", Input).value.strip() or "30.0"))
        except Exception:
            timeout = 30.0
        try:
            retries = max(0, min(5, int(self.query_one("#prof-retries", Input).value.strip() or "2")))
        except Exception:
            retries = 2
        try:
            temperature = max(0.0, min(2.0, float(self.query_one("#prof-temperature", Input).value.strip() or "0.2")))
        except Exception:
            temperature = 0.2
        try:
            max_tokens = max(0, min(128000, int(self.query_one("#prof-max-tokens", Input).value.strip() or "4096")))
        except Exception:
            max_tokens = 4096
        return timeout, retries, temperature, max_tokens

    def _read_reasoning_input(self) -> str:
        try:
            sel = self.query_one("#prof-reasoning", Select)
            raw = sel.value
            val = "" if sel.is_blank() or raw is None or raw == Select.NULL else str(raw)
        except Exception:
            val = ""
        if normalize_reasoning_effort is not None:
            return normalize_reasoning_effort(val)
        return val.strip().lower() if val.strip().lower() in ("none", "low", "medium", "high") else ""

    def _reload_store(self, select_id: str | None = None) -> None:
        if load_profiles_store is not None:
            self._active_id, loaded = load_profiles_store(self._profiles_path)
            self._profiles = {
                pid: prof for pid, prof in loaded.items() if pid not in ("auto", "__new__")
            }
            if self._active_id not in self._profiles:
                self._active_id = "auto"
        else:
            self._active_id, self._profiles = "auto", {}

        ol = self.query_one("#ai-prof-list", VaultOptionList)
        ol.clear_options()
        auto_prefix = "● " if self._active_id == "auto" else "  "
        options = [Option(Text(f"{auto_prefix}Auto (Env / Vault)"), id="prof::auto")]
        highlight_idx = 0
        target = select_id if select_id is not None else self._active_id
        for idx, prof in enumerate(self._profiles.values(), start=1):
            mark = "● " if prof.id == self._active_id else "  "
            options.append(Option(Text(f"{mark}{prof.name} ({prof.model})"), id=f"prof::{prof.id}"))
            if prof.id == target:
                highlight_idx = idx
        ol.add_options(options)
        if target == "auto":
            highlight_idx = 0
        ol.highlighted = highlight_idx
        self._load_selection_into_form(target if (target == "auto" or target in self._profiles) else "auto")

    @property
    def pal(self) -> dict[str, str]:
        app = getattr(self, "_app", None)
        if app is not None and hasattr(app, "pal"):
            return app.pal
        try:
            return self.app.pal
        except Exception:
            return PALETTES[True]

    def _set_form_disabled(self, disabled: bool) -> None:
        for wid in (
            "#prof-name", "#prof-preset", "#prof-base-url", "#prof-model",
            "#prof-api-key", "#btn-prof-toggle-key", "#btn-prof-fetch-models", "#prof-model-select",
            "#prof-timeout", "#prof-retries", "#prof-temperature", "#prof-max-tokens",
            "#prof-reasoning", "#prof-embed-model", "#prof-embed-base-url",
            "#btn-prof-save-only",
        ):
            try:
                self.query_one(wid).disabled = disabled
            except Exception:
                pass

    def _set_status(self, message: str, style: str = "muted") -> None:
        try:
            pal = self.pal
            style_map = {
                "green": pal["accent"],
                "success": pal["accent"],
                "accent": pal["accent"],
                "yellow": pal["warn"],
                "warning": pal["warn"],
                "warn": pal["warn"],
                "red": pal["error"],
                "error": pal["error"],
                "dim": pal["muted"],
                "muted": pal["muted"],
            }
            resolved = style_map.get(style, style)
            self.query_one("#ai-prof-status", Static).update(Text(message, style=resolved))
        except Exception:
            pass

    def _load_selection_into_form(self, pid: str) -> None:
        self._selected_id = pid
        self._fetch_gen += 1
        self._test_gen += 1
        self._hide_fetched_models()
        try:
            self.query_one("#btn-prof-test", Button).disabled = False
        except Exception:
            pass
        inp_name = self.query_one("#prof-name", Input)
        sel_preset = self.query_one("#prof-preset", Select)
        inp_url = self.query_one("#prof-base-url", Input)
        inp_model = self.query_one("#prof-model", Input)
        inp_key = self.query_one("#prof-api-key", Input)
        inp_key.password = True
        try:
            self.query_one("#btn-prof-toggle-key", Button).label = "Show"
        except Exception:
            pass
        inp_timeout = self.query_one("#prof-timeout", Input)
        inp_retries = self.query_one("#prof-retries", Input)
        inp_temp = self.query_one("#prof-temperature", Input)
        inp_max_tok = self.query_one("#prof-max-tokens", Input)
        sel_reason = self.query_one("#prof-reasoning", Select)
        inp_emb_model = self.query_one("#prof-embed-model", Input)
        inp_emb_url = self.query_one("#prof-embed-base-url", Input)
        btn_del = self.query_one("#btn-prof-delete", Button)
        btn_save_only = self.query_one("#btn-prof-save-only", Button)
        btn_save = self.query_one("#btn-prof-save", Button)

        def _set_reasoning_select(raw_val: str) -> None:
            norm = normalize_reasoning_effort(raw_val) if normalize_reasoning_effort else str(raw_val or "")
            with sel_reason.prevent(Select.Changed):
                sel_reason.value = norm

        if pid == "auto":
            self._set_form_disabled(True)
            btn_del.disabled = True
            btn_save_only.disabled = True
            btn_save.label = "Activate Auto"
            btn_save.refresh(layout=True)
            self._current_preset = ""
            vroot = self.vault.root if self.vault else None
            if resolve_active_profile_info is not None:
                cfg, _, _ = resolve_active_profile_info(
                    vault_path=vroot, profile_id="auto", profiles_path=self._profiles_path
                )
                inp_name.value = "Auto (Env / Vault)"
                auto_preset = "custom" if "custom" in PROVIDER_PRESETS else "openai"
                self._current_preset = auto_preset
                with sel_preset.prevent(Select.Changed):
                    sel_preset.value = auto_preset
                inp_url.value = cfg.base_url
                inp_model.value = cfg.model
                inp_key.value = ""
                inp_timeout.value = str(getattr(cfg, "timeout", 30.0))
                inp_retries.value = str(getattr(cfg, "max_retries", 2))
                raw_t = getattr(cfg, "temperature", None)
                raw_m = getattr(cfg, "max_tokens", None)
                inp_temp.value = str(0.2 if raw_t is None else raw_t)
                inp_max_tok.value = str(4096 if raw_m is None else raw_m)
                _set_reasoning_select(getattr(cfg, "reasoning_effort", "") or "")
                inp_emb_model.value = str(getattr(cfg, "embedding_model", "") or "")
                inp_emb_url.value = str(getattr(cfg, "embedding_base_url", "") or "")
                key_hint = mask_api_key(cfg.api_key) if mask_api_key else "(none)"
                self._set_status(
                    f"Auto mode (read-only): {cfg.model} @ {cfg.base_url} · key={key_hint} — Click '+ New' to create a custom profile."
                )
            return

        self._set_form_disabled(False)
        btn_save_only.disabled = False
        if pid == "__new__":
            btn_del.disabled = True
            btn_save.label = "Activate & Save"
            btn_save.refresh(layout=True)
            preset = PROVIDER_PRESETS.get("openai", {})
            inp_name.value = ""
            new_preset = "openai" if "openai" in PROVIDER_PRESETS else next(iter(PROVIDER_PRESETS), "openai")
            self._current_preset = new_preset
            with sel_preset.prevent(Select.Changed):
                sel_preset.value = new_preset
            inp_url.value = str(preset.get("base_url", "https://api.openai.com/v1"))
            inp_model.value = ""
            inp_key.value = ""
            inp_timeout.value = "30.0"
            inp_retries.value = "2"
            inp_temp.value = "0.2"
            inp_max_tok.value = "4096"
            _set_reasoning_select("")
            inp_emb_model.value = ""
            inp_emb_url.value = ""
            self._set_status("New profile: fill Name, Preset, Base URL, API Key & click Fetch Models (or type Model ID).")
            return

        prof = self._profiles.get(pid)
        if prof is None:
            self._load_selection_into_form("auto")
            return
        btn_del.disabled = False
        btn_save.label = "Activate & Save"
        btn_save.refresh(layout=True)
        preset_key = prof.provider if prof.provider in PROVIDER_PRESETS else (
            "custom" if "custom" in PROVIDER_PRESETS else "openai"
        )
        inp_name.value = prof.name
        self._current_preset = preset_key
        with sel_preset.prevent(Select.Changed):
            sel_preset.value = preset_key
        inp_url.value = prof.base_url
        inp_model.value = prof.model
        inp_key.value = prof.api_key
        inp_timeout.value = str(getattr(prof, "timeout", 30.0))
        inp_retries.value = str(getattr(prof, "max_retries", 2))
        inp_temp.value = str(getattr(prof, "temperature", 0.2))
        inp_max_tok.value = str(getattr(prof, "max_tokens", 4096))
        _set_reasoning_select(getattr(prof, "reasoning_effort", "") or "")
        inp_emb_model.value = str(getattr(prof, "embedding_model", "") or "")
        inp_emb_url.value = str(getattr(prof, "embedding_base_url", "") or "")
        masked = mask_api_key(prof.api_key) if mask_api_key else ("(set)" if prof.api_key else "(none)")
        active_note = " (Active)" if prof.id == self._active_id else ""
        self._set_status(f"Profile '{prof.name}'{active_note} · key={masked}")

    def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        if event.option_list.id != "ai-prof-list" or not event.option.id:
            return
        pid = event.option.id.split("prof::", 1)[-1]
        if pid != self._selected_id:
            self._load_selection_into_form(pid)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        if event.option_list.id != "ai-prof-list" or not event.option.id:
            return
        pid = event.option.id.split("prof::", 1)[-1]
        if pid != self._selected_id:
            self._load_selection_into_form(pid)

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "prof-model-select":
            val = event.value
            if val is not None and val != Select.NULL and not event.select.is_blank() and str(val).strip():
                self.query_one("#prof-model", Input).value = str(val).strip()
                self._set_status(f"Selected model: {val}", "accent")
            return
        if event.select.id != "prof-preset" or self._selected_id == "auto":
            return
        preset_key = str(event.value or "custom")
        if event.value != event.select.value or preset_key == self._current_preset:
            return
        meta = PROVIDER_PRESETS.get(preset_key)
        if not meta:
            return
        self._current_preset = preset_key
        self._hide_fetched_models()
        self.query_one("#prof-base-url", Input).value = str(meta.get("base_url", ""))
        self.query_one("#prof-model", Input).value = ""
        if not meta.get("requires_key", True):
            self._set_status(f"Local preset '{meta['label']}': no API key needed — click Fetch Models or type model ID.", "accent")
        else:
            self._set_status(f"Preset '{meta['label']}' selected — enter API key & click Fetch Models or type model ID.", "muted")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "btn-prof-cancel":
            self.action_cancel()
        elif bid == "btn-prof-new":
            self._load_selection_into_form("__new__")
            self.query_one("#prof-name", Input).focus()
        elif bid == "btn-prof-delete":
            self._handle_delete()
        elif bid == "btn-prof-toggle-key":
            self._toggle_key_visibility()
        elif bid == "btn-prof-fetch-models":
            self._handle_fetch_models()
        elif bid == "btn-prof-test":
            self._handle_test_connection()
        elif bid == "btn-prof-save-only":
            self._handle_save_only()
        elif bid == "btn-prof-save":
            self._handle_save_and_activate()

    def _handle_delete(self) -> None:
        if self._selected_id in ("auto", "__new__") or delete_profile is None:
            return
        delete_profile(self._selected_id, profiles_path=self._profiles_path)
        self._changed = True
        self._reload_store()
        self._set_status("Deleted profile.", "warn")

    def _build_test_config(self) -> AIConfig | None:
        if AIConfig is None:
            return None
        if self._selected_id == "auto":
            vroot = self.vault.root if self.vault else None
            if resolve_active_profile_info is not None:
                cfg, _, _ = resolve_active_profile_info(
                    vault_path=vroot, profile_id="auto", profiles_path=self._profiles_path
                )
                return cfg
            return None
        preset = str(self.query_one("#prof-preset", Select).value or "custom")
        url = self.query_one("#prof-base-url", Input).value.strip() or "https://api.openai.com/v1"
        key = self.query_one("#prof-api-key", Input).value.strip()
        if not key and _resolve_provider_env_key is not None:
            key = _resolve_provider_env_key(url, preset)
        timeout, retries, temperature, max_tokens = self._parse_advanced_inputs()
        return AIConfig(
            api_key=key,
            base_url=url,
            model=self.query_one("#prof-model", Input).value.strip(),
            timeout=timeout,
            max_retries=retries,
            fallback_to_heuristic=False,
            temperature=temperature,
            max_tokens=max_tokens,
            reasoning_effort=self._read_reasoning_input(),
        )

    def _handle_fetch_models(self) -> None:
        cfg = self._build_test_config()
        fetcher = _app_attr("fetch_provider_models", fetch_provider_models)
        if cfg is None or fetcher is None:
            self._set_status("Model fetching unavailable.", "error")
            return
        self._fetch_gen += 1
        gen = self._fetch_gen
        expected_pid = self._selected_id
        self.query_one("#btn-prof-fetch-models", Button).disabled = True
        self._set_status(f"Fetching models from {cfg.base_url}...", "warn")
        self._run_fetch_models(cfg, gen, expected_pid)

    @work(thread=True)
    def _run_fetch_models(self, cfg: AIConfig, gen: int, expected_pid: str) -> None:
        fetcher = _app_attr("fetch_provider_models", fetch_provider_models)
        try:
            ok, models, msg = fetcher(cfg)
        except Exception as exc:
            ok, models, msg = False, [], str(exc)
        _safe_call_from_thread(self, self._on_models_fetched, gen, expected_pid, ok, models, msg)

    def _on_models_fetched(
        self,
        gen: int,
        expected_pid: str,
        ok: bool,
        models: list[str],
        msg: str,
    ) -> None:
        if not getattr(self, "is_mounted", False) or gen != self._fetch_gen or expected_pid != self._selected_id:
            return
        try:
            self.query_one("#btn-prof-fetch-models", Button).disabled = False
        except Exception:
            pass
        if ok and models:
            chat_models, other_models = _partition_chat_models(models)
            ordered_models = chat_models + other_models
            self._fetched_models = list(ordered_models)
            auto_hint = ""
            try:
                sel = self.query_one("#prof-model-select", Select)
                with sel.prevent(Select.Changed):
                    sel.set_options([(m, m) for m in ordered_models])
                    cur_model = self.query_one("#prof-model", Input).value.strip()
                    if cur_model in ordered_models:
                        sel.value = cur_model
                    elif not cur_model and len(chat_models) == 1:
                        sel.value = chat_models[0]
                        self.query_one("#prof-model", Input).value = chat_models[0]
                    else:
                        sel.value = Select.NULL
                        if not cur_model:
                            auto_hint = " — pick a model from the dropdown."
                sel.display = True
            except Exception:
                pass
            self._set_status(f"[OK] {msg}{auto_hint}", "accent")
        else:
            self._hide_fetched_models()
            self._set_status(f"[ERR] {msg}" if msg else "[ERR] No models returned.", "error")

    def _handle_test_connection(self) -> None:
        cfg = self._build_test_config()
        tester = _app_attr("test_ai_connection", test_ai_connection)
        if cfg is None or tester is None:
            self._set_status("AI module unavailable.", "error")
            return
        self._test_gen += 1
        gen = self._test_gen
        expected_pid = self._selected_id
        self.query_one("#btn-prof-test", Button).disabled = True
        self._set_status(f"Testing {cfg.model} @ {cfg.base_url}...", "warn")
        self._run_test_connection(cfg, gen, expected_pid)

    @work(thread=True)
    def _run_test_connection(self, cfg: AIConfig, gen: int, expected_pid: str) -> None:
        tester = _app_attr("test_ai_connection", test_ai_connection)
        try:
            ok, msg = tester(cfg)
        except Exception as exc:
            ok, msg = False, str(exc)
        _safe_call_from_thread(self, self._on_test_result, gen, expected_pid, ok, msg)

    def _on_test_result(self, gen: int, expected_pid: str, ok: bool, msg: str) -> None:
        if not getattr(self, "is_mounted", False) or gen != self._test_gen or expected_pid != self._selected_id:
            return
        try:
            self.query_one("#btn-prof-test", Button).disabled = False
        except Exception:
            pass
        self._set_status(f"[OK] {msg}" if ok else f"[ERR] {msg}", "accent" if ok else "error")

    def _save_profile_from_form(self, activate: bool) -> Any:
        if self._selected_id == "auto":
            return None
        name = self.query_one("#prof-name", Input).value.strip()
        preset = str(self.query_one("#prof-preset", Select).value or "custom")
        base_url = self.query_one("#prof-base-url", Input).value.strip()
        model = self.query_one("#prof-model", Input).value.strip()
        api_key = self.query_one("#prof-api-key", Input).value.strip()
        embed_model = self.query_one("#prof-embed-model", Input).value.strip()
        embed_url = self.query_one("#prof-embed-base-url", Input).value.strip()
        timeout, retries, temperature, max_tokens = self._parse_advanced_inputs()

        if not name:
            self._set_status("Profile Name is required.", "error")
            self.query_one("#prof-name", Input).focus()
            return None
        if not base_url:
            self._set_status("Base URL is required.", "error")
            self.query_one("#prof-base-url", Input).focus()
            return None
        if not model:
            self._set_status("Model ID is required — click 'Fetch Models' or enter one.", "error")
            self.query_one("#prof-model", Input).focus()
            return None

        if self._selected_id == "__new__":
            base_pid = slugify_profile_id(name) if slugify_profile_id else "profile"
            pid = base_pid
            idx = 2
            while pid in self._profiles or pid in {"auto", "__new__"}:
                pid = f"{base_pid}-{idx}"
                idx += 1
        else:
            pid = self._selected_id

        prof = None
        if AIProfile is not None and upsert_profile is not None:
            prof = AIProfile(
                id=pid,
                name=name,
                provider=preset,
                base_url=base_url,
                model=model,
                api_key=api_key,
                timeout=timeout,
                max_retries=retries,
                fallback_to_heuristic=False,
                temperature=temperature,
                max_tokens=max_tokens,
                embedding_model=embed_model,
                embedding_base_url=embed_url,
                reasoning_effort=self._read_reasoning_input(),
            )
            upsert_profile(prof, activate=activate, profiles_path=self._profiles_path)
        self._changed = True
        return prof

    def _handle_save_only(self) -> None:
        if self._selected_id == "auto":
            return
        keep_active = (self._selected_id == self._active_id)
        prof = self._save_profile_from_form(activate=keep_active)
        if prof is not None:
            self._reload_store(select_id=prof.id)
            self._set_status(f"[OK] Saved profile '{prof.name}'.", "accent")

    def _handle_save_and_activate(self) -> None:
        if self._selected_id == "auto":
            if set_active_profile is not None:
                set_active_profile("auto", profiles_path=self._profiles_path)
            self._changed = True
            self.dismiss(True)
            return
        if self._save_profile_from_form(activate=True) is not None:
            self.dismiss(True)

    def action_cancel(self) -> None:
        self.dismiss(self._changed)


class VaultProfileModal(ModalScreen[bool]):
    """Modal for managing Schemarin Vault Profiles, templates, and resetting Guide Vault."""

    ALLOW_SELECT = False
    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
    ]

    def __init__(self, vaults_path: str | Path | None = None) -> None:
        super().__init__()
        self._vaults_path = vaults_path
        self._vaults: dict[str, VaultProfile] = {}
        self._active_id: str = "guide"
        self._selected_id: str = "guide"
        self._changed: bool = False

    @property
    def pal(self) -> dict[str, str]:
        app = getattr(self, "_app", None)
        if app is not None and hasattr(app, "pal"):
            return app.pal
        try:
            return self.app.pal
        except Exception:
            return PALETTES[True]

    def compose(self) -> ComposeResult:
        tmpl_options = [(label, key) for key, label in VAULT_TEMPLATES.items()]
        with Vertical(id="vault-profile-dialog"):
            yield Static("◆ Schemarin Vault Profiles & Templates", id="vault-prof-title")
            with Horizontal(id="vault-prof-body"):
                with Vertical(id="vault-prof-list-col"):
                    yield VaultOptionList(id="vault-prof-list")
                    with Horizontal(id="vault-prof-list-actions"):
                        yield Button("+ New Vault", id="btn-vault-new", variant="default")
                        yield Button("Delete", id="btn-vault-delete", variant="error")
                with VaultVerticalScroll(id="vault-prof-form-col"):
                    yield Static("Vault Profile Name", classes="ai-prof-label-first")
                    yield Input(id="vault-name", placeholder="e.g. Research Notes")
                    yield Static("Directory Path", classes="ai-prof-label")
                    yield Input(id="vault-dir", placeholder="Leave blank for ~/.schemarin/vaults/<id>")
                    yield Static("Template", classes="ai-prof-label")
                    yield VaultSelect(tmpl_options, value="guide", id="vault-template", allow_blank=False)
                    yield Static("Loading vault profiles...", id="vault-prof-status")
            with Horizontal(id="vault-prof-buttons"):
                yield Button("Reset Sandbox", id="btn-vault-reset-guide", variant="warning")
                yield Button("Switch & Open", id="btn-vault-save", variant="primary")
                yield Button("Cancel", id="btn-vault-cancel", variant="default")

    def on_key(self, event: events.Key) -> None:
        _handle_spatial_nav_key(self, event)

    def on_mount(self) -> None:
        self._reload_store()

    def _set_status(self, message: str, style: str = "muted") -> None:
        try:
            pal = self.pal
            style_map = {
                "accent": pal["accent"], "success": pal["accent"],
                "warn": pal["warn"], "warning": pal["warn"],
                "error": pal["error"], "muted": pal["muted"],
            }
            resolved = style_map.get(style, style)
            self.query_one("#vault-prof-status", Static).update(Text(message, style=resolved))
        except Exception:
            pass

    def _reload_store(self, select_id: str | None = None) -> None:
        self._active_id, self._vaults = load_vault_profiles_store(self._vaults_path)
        ol = self.query_one("#vault-prof-list", VaultOptionList)
        ol.clear_options()
        highlight_idx = 0
        target = select_id if select_id is not None else self._active_id
        options: list[Option] = []
        for idx, prof in enumerate(self._vaults.values()):
            mark = "● " if prof.id == self._active_id else "  "
            badge = " [Guide]" if prof.is_guide else (" [Sandbox]" if prof.is_sandbox else "")
            options.append(Option(Text(f"{mark}{prof.name}{badge}"), id=f"vault::{prof.id}"))
            if prof.id == target:
                highlight_idx = idx
        ol.add_options(options)
        if options:
            ol.highlighted = highlight_idx
        self._load_selection_into_form(target if target in self._vaults else self._active_id)

    def _load_selection_into_form(self, vid: str) -> None:
        self._selected_id = vid
        inp_name = self.query_one("#vault-name", Input)
        inp_dir = self.query_one("#vault-dir", Input)
        sel_tmpl = self.query_one("#vault-template", Select)
        btn_del = self.query_one("#btn-vault-delete", Button)
        btn_reset = self.query_one("#btn-vault-reset-guide", Button)
        btn_save = self.query_one("#btn-vault-save", Button)

        if vid == "__new__":
            inp_name.disabled = False
            inp_dir.disabled = False
            sel_tmpl.disabled = False
            btn_del.disabled = True
            btn_reset.label = "Reset Sandbox"
            btn_reset.disabled = True
            btn_save.label = "Create & Open"
            inp_name.value = ""
            inp_dir.value = ""
            with sel_tmpl.prevent(Select.Changed):
                sel_tmpl.value = "starter"
            self._set_status("Create a new vault profile using Guide, Diary, Starter, or Empty template.", "accent")
            return

        prof = self._vaults.get(vid) or self._vaults.get("guide")
        if prof is None:
            return
        self._selected_id = prof.id
        is_sandbox = bool(prof.is_sandbox)
        is_guide = bool(prof.is_guide or prof.id == "guide")
        inp_name.disabled = is_sandbox
        inp_dir.disabled = is_sandbox
        sel_tmpl.disabled = True
        btn_del.disabled = is_sandbox
        btn_save.label = "Switch & Open"
        inp_name.value = prof.name
        inp_dir.value = prof.path
        tmpl_val = prof.template if prof.template in VAULT_TEMPLATES else "empty"
        with sel_tmpl.prevent(Select.Changed):
            sel_tmpl.value = tmpl_val
        active_note = " (Active)" if prof.id == self._active_id else ""
        if is_guide:
            btn_reset.label = "Reset Guide Sandbox"
            btn_reset.disabled = False
            self._set_status(
                f"Built-in interactive Guide Sandbox{active_note}. Use 'Reset Guide Sandbox' anytime.",
                "accent",
            )
        elif prof.id == "diary":
            btn_reset.label = "Reset Diary Sandbox"
            btn_reset.disabled = False
            self._set_status(
                f"Built-in Holiday Diary Sandbox{active_note}. Use 'Reset Diary Sandbox' anytime.",
                "accent",
            )
        else:
            btn_reset.label = "Reset Sandbox"
            btn_reset.disabled = True
            self._set_status(f"Vault '{prof.name}'{active_note} · template={tmpl_val}", "muted")

    def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        if event.option_list.id != "vault-prof-list" or not event.option.id:
            return
        vid = event.option.id.split("vault::", 1)[-1]
        if vid != self._selected_id:
            self._load_selection_into_form(vid)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        if event.option_list.id != "vault-prof-list" or not event.option.id:
            return
        vid = event.option.id.split("vault::", 1)[-1]
        if vid != self._selected_id:
            self._load_selection_into_form(vid)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "btn-vault-cancel":
            self.action_cancel()
        elif bid == "btn-vault-new":
            self._load_selection_into_form("__new__")
            self.query_one("#vault-name", Input).focus()
        elif bid == "btn-vault-delete":
            self._handle_delete()
        elif bid == "btn-vault-reset-guide":
            self._handle_reset_guide()
        elif bid == "btn-vault-save":
            self._handle_save_and_switch()

    def _handle_delete(self) -> None:
        sel_prof = self._vaults.get(self._selected_id)
        if self._selected_id in (*BUILT_IN_SANDBOX_IDS, "__new__") or (sel_prof and sel_prof.is_sandbox):
            self._set_status("Built-in sandbox profiles cannot be deleted.", "warn")
            return
        deleted_id = self._selected_id
        deleted_path = Path(sel_prof.path).expanduser().resolve() if (sel_prof and sel_prof.path) else None
        prev_active, _ = load_vault_profiles_store(vaults_path=self._vaults_path)
        if delete_vault_profile(deleted_id, vaults_path=self._vaults_path):
            self._changed = True
            try:
                app_root = getattr(getattr(self.app, "vault", None), "root", None)
                app_root_res = Path(app_root).expanduser().resolve() if app_root is not None else None
                if deleted_id == prev_active or (
                    deleted_path is not None and app_root_res is not None and app_root_res == deleted_path
                ):
                    gdir = ensure_guide_vault(vaults_path=self._vaults_path)
                    switcher = getattr(self.app, "switch_vault", None)
                    if callable(switcher) and not getattr(self.app, "editing_note", False):
                        switcher(load_vault(gdir), profile_id="guide")
            except Exception:
                pass
            self._reload_store(select_id="guide")
            self._set_status("Deleted vault profile (files on disk preserved).", "warn")

    def _handle_reset_guide(self) -> None:
        target_id = "diary" if self._selected_id == "diary" else "guide"
        sandbox_prof = self._vaults.get(target_id)
        spath = sandbox_prof.path if sandbox_prof and sandbox_prof.path else None
        reset_v = reset_sandbox_vault(target_id, sandbox_dir=spath, vaults_path=self._vaults_path)
        self._changed = True
        try:
            app_root = getattr(getattr(self.app, "vault", None), "root", None)
            if app_root is not None and reset_v.root is not None and Path(app_root).resolve() == Path(reset_v.root).resolve():
                switcher = getattr(self.app, "switch_vault", None)
                if callable(switcher):
                    switcher(reset_v, profile_id=target_id)
        except Exception:
            pass
        self._reload_store(select_id=target_id)
        label = "Diary Sandbox" if target_id == "diary" else "Guide Sandbox"
        self._set_status(f"[OK] Reset {label} ({len(reset_v.notes)} notes restored).", "accent")

    def _handle_save_and_switch(self) -> None:
        name = self.query_one("#vault-name", Input).value.strip()
        dir_raw = self.query_one("#vault-dir", Input).value.strip()
        tmpl = str(self.query_one("#vault-template", Select).value or "empty")

        if not name:
            self._set_status("Vault Name is required.", "error")
            self.query_one("#vault-name", Input).focus()
            return

        if self._selected_id == "__new__":
            base_vid = slugify_vault_id(name)
            vid = base_vid
            idx = 2
            while vid in self._vaults:
                vid = f"{base_vid}-{idx}"
                idx += 1
        else:
            vid = self._selected_id

        if vid == "guide":
            gdir = ensure_guide_vault(
                guide_dir=(self._vaults.get("guide").path if self._vaults.get("guide") else None),
                vaults_path=self._vaults_path,
            )
            set_active_vault_profile("guide", vaults_path=self._vaults_path)
            vault_obj = load_vault(gdir)
        elif vid == "diary":
            ddir = ensure_diary_vault(
                diary_dir=(self._vaults.get("diary").path if self._vaults.get("diary") else None),
                vaults_path=self._vaults_path,
            )
            set_active_vault_profile("diary", vaults_path=self._vaults_path)
            vault_obj = load_vault(ddir)
        else:
            if dir_raw:
                target_dir = Path(dir_raw).expanduser().resolve()
            else:
                guide_prof = self._vaults.get("guide")
                base_parent = Path(guide_prof.path).parent if guide_prof and guide_prof.path else (Path.home() / ".schemarin")
                target_dir = (base_parent / "vaults" / vid).resolve()

            if target_dir.exists() and target_dir.is_file():
                self._set_status(f"Path is an existing file, not a directory: {target_dir}", "error")
                return

            try:
                has_existing_md = target_dir.exists() and any(
                    p for p in target_dir.rglob("*.md")
                    if not any(part.startswith(".") for part in p.relative_to(target_dir).parts)
                )
                if self._selected_id == "__new__" and not has_existing_md:
                    vault_obj = create_vault_from_template(target_dir, tmpl)
                elif not target_dir.exists():
                    vault_obj = create_vault_from_template(target_dir, "empty")
                else:
                    vault_obj = load_vault(target_dir)
            except OSError as exc:
                self._set_status(f"Cannot open/create vault: {exc}", "error")
                return

            existing = self._vaults.get(vid)
            prof = VaultProfile(
                id=vid,
                name=name,
                path=str(target_dir),
                template=existing.template if existing else tmpl,
                is_guide=False,
                created_at=existing.created_at if existing else time.strftime("%Y-%m-%d %H:%M:%S"),
            )
            upsert_vault_profile(prof, activate=True, vaults_path=self._vaults_path)

        switcher = getattr(self.app, "switch_vault", None)
        if callable(switcher):
            switcher(vault_obj, profile_id=vid)
        self._changed = True
        self.dismiss(True)

    def action_cancel(self) -> None:
        self.dismiss(self._changed)


class _ActionChip(Static, can_focus=True):
    """Focusable & clickable header tab, toolbar chip, or mode pill."""

    BINDINGS = [
        Binding("enter", "activate", "Activate", show=False),
        Binding("space", "activate", "Activate", show=False),
    ]

    def __init__(self, renderable: Any = "", *, on_activate: Any = None, **kwargs: Any) -> None:
        super().__init__(renderable, **kwargs)
        self._on_activate = on_activate
        self._last_label: str | None = renderable if isinstance(renderable, str) else None

    def set_label(self, label: str) -> None:
        if self._last_label == label:
            return
        self._last_label = label
        self.update(label)

    def render(self) -> RenderableType:
        content = super().render()
        if self.has_focus and not self.has_class("ai-mode-pill"):
            return _focused_chip_text(self, content)
        return content

    def on_focus(self, event: events.Focus) -> None:
        self.refresh()

    def on_blur(self, event: events.Blur) -> None:
        self.refresh()

    def action_activate(self) -> None:
        if not self.disabled and callable(self._on_activate):
            self._on_activate()

    def on_click(self, event: events.Click) -> None:
        event.stop()
        self.action_activate()


class SettingsModal(ModalScreen[None]):
    """Application settings modal housing Theme switcher and quick workspace managers."""

    ALLOW_SELECT = False
    BINDINGS = [
        Binding("escape", "dismiss", "Close"),
    ]

    def _theme_label(self) -> str:
        cur = getattr(self.app, "theme", "vault-dark")
        if cur == "vault-dark":
            return "Theme: Dark (vault-dark)  ->  Switch to Light"
        return "Theme: Light (vault-light) ->  Switch to Dark"

    def compose(self) -> ComposeResult:
        with Vertical(id="settings-dialog"):
            yield Static("◆ Schemarin Settings", id="settings-title")
            yield Static("Appearance", classes="settings-section")
            yield _ActionChip(
                self._theme_label(),
                id="btn-settings-theme",
                classes="settings-item",
                on_activate=self._toggle_theme,
            )
            yield Static("Workspace & Managers", classes="settings-section")
            yield _ActionChip(
                "AI Provider & Model Profiles",
                id="btn-settings-ai",
                classes="settings-item",
                on_activate=self._open_ai_profiles,
            )
            yield _ActionChip(
                "Vault Profiles, Sandbox & Templates",
                id="btn-settings-vaults",
                classes="settings-item",
                on_activate=self._open_vault_profiles,
            )
            yield _ActionChip(
                "Cross-Vault Refactor (Rename ID / Fix Links)",
                id="btn-settings-refactor",
                classes="settings-item",
                on_activate=self._open_refactor,
            )
            yield _ActionChip(
                "Semantic Search & Embedding Index",
                id="btn-settings-semantic",
                classes="settings-item",
                on_activate=self._open_semantic_search,
            )
            yield _ActionChip(
                "Vault Recycle Bin",
                id="btn-settings-trash",
                classes="settings-item",
                on_activate=self._open_trash,
            )
            yield _ActionChip(
                "Navigation & Controls Guide",
                id="btn-settings-help",
                classes="settings-item",
                on_activate=self._open_help,
            )
            with Horizontal(id="settings-buttons"):
                yield Button("Close", variant="primary", id="btn-settings-close")

    def on_mount(self) -> None:
        try:
            self.query_one("#btn-settings-theme").focus()
        except Exception:
            pass

    def _toggle_theme(self) -> None:
        self.app.action_toggle_theme()
        try:
            self.query_one("#btn-settings-theme", _ActionChip).update(self._theme_label())
        except Exception:
            pass

    def _open_ai_profiles(self) -> None:
        app = self.app
        self.dismiss(None)
        app.call_later(app.action_open_ai_profiles)

    def _open_vault_profiles(self) -> None:
        app = self.app
        self.dismiss(None)
        app.call_later(app.action_open_vault_profiles)

    def _open_refactor(self) -> None:
        app = self.app
        self.dismiss(None)
        app.call_later(app.action_open_refactor)

    def _open_semantic_search(self) -> None:
        app = self.app
        self.dismiss(None)
        app.call_later(app.action_open_semantic_search)

    def _open_trash(self) -> None:
        app = self.app
        self.dismiss(None)
        app.call_later(app.action_open_recycle_bin)

    def _open_help(self) -> None:
        app = self.app
        self.dismiss(None)
        app.call_later(app.action_help)

    def on_key(self, event: events.Key) -> None:
        _handle_spatial_nav_key(self, event)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-settings-close":
            self.dismiss(None)


class ConfirmActionModal(ModalScreen[bool]):
    """Lightweight confirmation dialog for destructive or vault-modifying actions."""

    ALLOW_SELECT = False
    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
    ]

    def __init__(
        self,
        title: str,
        message: str,
        confirm_label: str = "Confirm",
        confirm_variant: str = "error",
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self._title_str = title
        self._message_str = message
        self._confirm_label = confirm_label
        self._confirm_variant = confirm_variant

    def compose(self) -> ComposeResult:
        with Vertical(id="confirm-dialog"):
            yield Static(Text(self._title_str), id="confirm-title")
            yield Static(Text(self._message_str), id="confirm-body")
            with Horizontal(id="confirm-buttons"):
                yield Button("Cancel", id="btn-confirm-cancel")
                yield Button(self._confirm_label, variant=self._confirm_variant, id="btn-confirm-ok")

    def on_key(self, event: events.Key) -> None:
        _handle_spatial_nav_key(self, event)

    def on_mount(self) -> None:
        try:
            self.query_one("#btn-confirm-cancel", Button).focus()
        except Exception:
            pass

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-confirm-ok":
            self.dismiss(True)
        elif event.button.id == "btn-confirm-cancel":
            self.dismiss(False)

    def action_confirm(self) -> None:
        self.dismiss(True)

    def action_cancel(self) -> None:
        self.dismiss(False)


class RecycleBinModal(ModalScreen[bool]):
    """Vault-wide modal for browsing, restoring, and purging .schemarin/trash/ items."""

    ALLOW_SELECT = False
    BINDINGS = [
        Binding("escape", "close_bin", "Close"),
    ]

    def __init__(self, vault: Vault | None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.vault = vault
        self._items: list[TrashItem] = []
        self._changed: bool = False
        self._armed_purge_id: str | None = None
        self._armed_empty: bool = False

    @property
    def pal(self) -> dict[str, str]:
        app = getattr(self, "_app", None)
        if app is not None and hasattr(app, "pal"):
            return app.pal
        try:
            return self.app.pal
        except Exception:
            return PALETTES[True]

    def compose(self) -> ComposeResult:
        with Vertical(id="trash-modal-dialog"):
            with Vertical(id="trash-modal-header"):
                with Horizontal(id="trash-header-top"):
                    yield Static("◆ Schemarin Vault Recycle Bin", id="trash-modal-title")
                    yield Static("Select an item to preview, restore, or purge", id="trash-modal-status")
            with Horizontal(id="trash-modal-body"):
                with Vertical(classes="ai-col-left"):
                    yield Static("TRASHED & REJECTED NOTES", id="trash-list-hdr", classes="ai-sec-title")
                    yield ListView(id="trash-list")
                    yield Static("ITEM METADATA", id="trash-meta-hdr", classes="ai-sec-title")
                    yield Static("", id="trash-meta-card", classes="ai-card")
                with Vertical(classes="ai-col-right"):
                    yield Static("NOTE CONTENT PREVIEW", id="trash-preview-hdr", classes="ai-sec-title")
                    with VaultVerticalScroll(id="trash-preview-scroll"):
                        yield Static("", id="trash-preview-content")
            with Horizontal(id="trash-modal-buttons"):
                with Horizontal(id="trash-footer-left"):
                    yield Button("Empty Recycle Bin", variant="error", id="btn-trash-empty")
                with Horizontal(id="trash-footer-right"):
                    yield Button("Restore", variant="success", id="btn-trash-restore")
                    yield Button("Purge", variant="error", id="btn-trash-purge")
                    yield Button("Close", id="btn-trash-close")

    def on_key(self, event: events.Key) -> None:
        _handle_spatial_nav_key(self, event)

    def on_mount(self) -> None:
        self._apply_responsive_layout()
        self._reload_trash()
        try:
            self.query_one("#trash-list", ListView).focus()
        except Exception:
            pass

    def on_resize(self, _event: events.Resize) -> None:
        self._apply_responsive_layout()

    def _apply_responsive_layout(self) -> None:
        try:
            w = getattr(self.app.size, "width", 120) or 120
            h = getattr(self.app.size, "height", 36) or 36
        except Exception:
            w, h = 120, 36
        compact_w = w < 105
        compact_box = compact_w or h < 28
        try:
            self.query_one("#trash-modal-dialog").set_class(compact_box, "-compact")
            self.query_one("#trash-modal-title", Static).update(
                "◆ Recycle Bin" if compact_w else "◆ Schemarin Vault Recycle Bin"
            )
            self.query_one("#btn-trash-empty", Button).label = "Empty Bin" if compact_w else "Empty Recycle Bin"
            self.query_one("#btn-trash-restore", Button).label = "Restore"
            self.query_one("#btn-trash-purge", Button).label = "Purge"
            self.query_one("#btn-trash-close", Button).label = "Close"
        except Exception:
            pass

    def _reload_trash(self) -> None:
        self._items = list_trash(self.vault)
        self._armed_purge_id = None
        self._armed_empty = False
        lv = self.query_one("#trash-list", ListView)
        lv.clear()
        self.query_one("#trash-list-hdr", Static).update(
            f"TRASHED & REJECTED NOTES ({len(self._items)})"
        )
        has_items = bool(self._items)
        self.query_one("#btn-trash-restore", Button).disabled = not has_items
        self.query_one("#btn-trash-purge", Button).disabled = not has_items
        self.query_one("#btn-trash-empty", Button).disabled = not has_items

        if not has_items:
            lv.append(ListItem(Label("  (Recycle Bin is empty)")))
            self.query_one("#trash-meta-card", Static).update("No trashed or rejected notes found in .schemarin/trash/.")
            self.query_one("#trash-preview-hdr", Static).update("NOTE CONTENT PREVIEW")
            self.query_one("#trash-preview-content", Static).update(
                "Deleted notes (Delete) and rejected staging notes appear here for recovery."
            )
            self.query_one("#trash-modal-status", Static).update("0 items")
            return

        for it in self._items:
            tag = "[rej]" if it.status == "rejected" else "[del]"
            label = f"{tag} {it.note_id}  · {it.deleted_at[:16]}"
            lv.append(ListItem(Label(Text(label))))
        lv.index = 0
        self._show_trash_index(0)

    def _selected_item(self) -> TrashItem | None:
        if not self._items:
            return None
        idx = self.query_one("#trash-list", ListView).index
        if idx is None or not (0 <= idx < len(self._items)):
            return self._items[0]
        return self._items[idx]

    def _show_trash_index(self, idx: int) -> None:
        if not (0 <= idx < len(self._items)):
            return
        it = self._items[idx]
        self._armed_purge_id = None
        self._armed_empty = False
        pal = self.pal
        self.query_one("#trash-modal-status", Static).update(f"{len(self._items)} item(s)")
        meta = Text()
        meta.append("Note ID: ", style=pal["muted"])
        meta.append(f"{it.note_id}", style=f"bold {pal['fg']}")
        meta.append(f"  ·  Status: {it.status}\n", style=pal["muted"])
        meta.append("Restore Target: ", style=pal["muted"])
        meta.append(it.orig_rel_path or f"{it.note_id}.md", style=pal["fg"])
        self.query_one("#trash-meta-card", Static).update(meta)
        self.query_one("#trash-preview-hdr", Static).update(f"NOTE CONTENT PREVIEW · {it.note_id}")
        self.query_one("#trash-preview-content", Static).update(Text(it.content or "(empty file)"))

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        if event.list_view.id == "trash-list":
            idx = event.list_view.index
            if idx is not None:
                self._show_trash_index(idx)

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.list_view.id == "trash-list":
            idx = event.list_view.index
            if idx is not None:
                self._show_trash_index(idx)

    def _sync_parent_app(self, restored_id: str | None = None) -> None:
        try:
            app = self.app
            if hasattr(app, "_sync_scan_mtime"):
                app._sync_scan_mtime()
            if hasattr(app, "_rebuild_all") and self.vault is not None:
                if (
                    restored_id
                    and restored_id in self.vault.notes
                    and not getattr(app, "editing_note", False)
                ):
                    app.current = restored_id
                app.query_one(GraphView).set_vault(self.vault)
                app._rebuild_all()
        except Exception:
            pass

    def action_restore_selected(self) -> None:
        it = self._selected_item()
        if it is None or self.vault is None:
            return
        try:
            restored = restore_trash_item(self.vault, it.trash_id)
            self._changed = True
            self._sync_parent_app(restored.id)
            self.notify(f"Restored '{restored.id}' to {restored.file or restored.folder or 'vault'}")
            self._reload_trash()
        except Exception as exc:
            self.notify(f"Restore failed: {exc}", severity="error")

    def action_purge_selected(self) -> None:
        it = self._selected_item()
        if it is None:
            return
        if self._armed_purge_id != it.trash_id:
            self._armed_purge_id = it.trash_id
            self._armed_empty = False
            self.query_one("#trash-modal-status", Static).update(
                Text(f"[!] Press Purge again to permanently delete '{it.note_id}'", style=f"bold {self.pal['warn']}")
            )
            return
        purge_trash_item(self.vault, it.trash_id)
        self._changed = True
        self.notify(f"Permanently purged '{it.note_id}'", severity="warning")
        self._reload_trash()

    def _action_empty_bin(self) -> None:
        if not self._items:
            return
        if not self._armed_empty:
            self._armed_empty = True
            self._armed_purge_id = None
            self.query_one("#trash-modal-status", Static).update(
                Text(f"[!] Click Empty Recycle Bin again to delete ALL {len(self._items)} item(s)", style=f"bold {self.pal['error']}")
            )
            return
        removed = empty_trash(self.vault)
        self._changed = True
        self.notify(f"Emptied Recycle Bin ({removed} item(s) removed)", severity="warning")
        self._reload_trash()

    def action_close_bin(self) -> None:
        self.dismiss(self._changed)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "btn-trash-close":
            self.action_close_bin()
        elif bid == "btn-trash-restore":
            self.action_restore_selected()
        elif bid == "btn-trash-purge":
            self.action_purge_selected()
        elif bid == "btn-trash-empty":
            self._action_empty_bin()


def _format_diff_renderable(rows: list[tuple[str, str]], pal: dict[str, str], dark: bool = True) -> Text:
    """Format unified diff rows using theme palette colors."""
    del_bg = "#2A161B" if dark else "#FBEAEA"
    add_bg = "#132A24" if dark else "#E4F5F0"
    out = Text()
    for i, (kind, line) in enumerate(rows):
        if i:
            out.append("\n")
        if kind == "meta":
            out.append(line, style=f"bold {pal['muted']}")
        elif kind == "hunk":
            out.append(line, style=pal["primary"])
        elif kind == "add":
            out.append(line, style=f"{pal['accent']} on {add_bg}")
        elif kind == "del":
            out.append(line, style=f"{pal['error']} on {del_bg}")
        else:
            out.append(line, style=pal["muted"])
    return out


class RefactorModal(ModalScreen[bool]):
    """Deterministic cross-vault refactor modal: Safe Rename Note ID & Bulk Redirect Broken Links."""

    ALLOW_SELECT = False
    BINDINGS = [
        Binding("escape", "escape_or_close", "Close"),
    ]

    def __init__(
        self,
        vault: Vault,
        initial_note_id: str | None = None,
        initial_tab: int = 1,
    ) -> None:
        super().__init__()
        self.vault = vault
        self._initial_note_id = initial_note_id
        self._active_tab = 2 if int(initial_tab) == 2 else 1
        self._plan: Any = None
        self._changed: bool = False
        self.selected_note_after: str | None = None
        self.renamed_pair: tuple[str, str] | None = None
        self._broken_rows: list[dict[str, Any]] = (
            list_broken_link_targets(self.vault) if list_broken_link_targets else []
        )

    @property
    def pal(self) -> dict[str, str]:
        try:
            return self.app.pal
        except Exception:
            return PALETTES[True]

    def _is_dark(self) -> bool:
        try:
            return bool(self.app.current_theme.dark)
        except Exception:
            return True

    def compose(self) -> ComposeResult:
        note_ids = sorted(self.vault.notes.keys())
        rename_opts = [
            (f"{nid} · {truncate_cells(self.vault.notes[nid].title or nid, 28)}", nid)
            for nid in note_ids
        ]
        default_src = (
            self._initial_note_id
            if (self._initial_note_id and self._initial_note_id in self.vault.notes)
            else (note_ids[0] if note_ids else Select.NULL)
        )
        broken_opts = [
            (f"[[{r['target']}]] ({r['count']} ref{'s' if r['count'] != 1 else ''})", r["target"])
            for r in self._broken_rows
        ]
        first_broken = self._broken_rows[0]["target"] if self._broken_rows else Select.NULL
        first_sug = (
            self._broken_rows[0]["suggested_target"]
            if self._broken_rows and self._broken_rows[0].get("suggested_target") in self.vault.notes
            else Select.NULL
        )

        with Vertical(id="refactor-dialog"):
            with Vertical(id="refactor-header"):
                with Horizontal(id="refactor-header-top"):
                    yield Static("◆ Cross-Vault Refactor", id="refactor-title")
                    yield Static("Dry-run before apply · Full Undo", id="refactor-status")
            with Horizontal(id="refactor-tab-bar"):
                yield _ActionChip(
                    " Rename Note ID ",
                    id="ref-tab-1",
                    classes="ai-tab -active" if self._active_tab == 1 else "ai-tab",
                    on_activate=lambda: self._switch_tab(1),
                )
                yield _ActionChip(
                    f" Bulk Redirect Broken ({len(self._broken_rows)}) " if self._broken_rows else " Bulk Redirect Broken ",
                    id="ref-tab-2",
                    classes="ai-tab -active" if self._active_tab == 2 else "ai-tab",
                    on_activate=lambda: self._switch_tab(2),
                )
            with ContentSwitcher(id="refactor-switcher", initial=f"ref-pane-{self._active_tab}"):
                with Vertical(id="ref-pane-1", classes="ref-pane"):
                    with Horizontal(id="ref-rename-row", classes="ref-form-row"):
                        with Vertical(classes="ref-field-col"):
                            yield Static("Source Note ID", classes="ai-prof-label-first")
                            yield VaultSelect(
                                rename_opts,
                                id="ref-rename-source",
                                value=default_src,
                                allow_blank=len(rename_opts) == 0,
                            )
                        with Vertical(classes="ref-field-col"):
                            yield Static("New Note ID", classes="ai-prof-label-first")
                            yield Input(
                                id="ref-rename-target",
                                placeholder="e.g. con_refined_topic (lowercase [a-z0-9_-])",
                            )
                with Vertical(id="ref-pane-2", classes="ref-pane"):
                    with Horizontal(id="ref-broken-row", classes="ref-form-row"):
                        with Vertical(classes="ref-field-col"):
                            yield Static("Broken Target ID", classes="ai-prof-label-first")
                            yield VaultSelect(
                                broken_opts,
                                id="ref-broken-source",
                                value=first_broken,
                                allow_blank=True,
                                prompt="No broken links found" if not broken_opts else "Select broken link...",
                            )
                        with Vertical(classes="ref-field-col"):
                            yield Static("Redirect To Existing Note", classes="ai-prof-label-first")
                            yield VaultSelect(
                                rename_opts,
                                id="ref-broken-target",
                                value=first_sug,
                                allow_blank=True,
                                prompt="Select destination note...",
                            )
            yield Static("UNIFIED DIFF PREVIEW", id="refactor-diff-hdr", classes="ai-sec-title")
            with VaultVerticalScroll(id="refactor-diff-scroll"):
                yield Static(
                    "Choose parameters above and click Preview Diff to inspect exact cross-vault changes.",
                    id="refactor-diff-view",
                )
            with Horizontal(id="refactor-buttons"):
                with Horizontal(id="refactor-footer-left"):
                    yield Button("Undo Last", id="btn-ref-undo", variant="default")
                with Horizontal(id="refactor-footer-right"):
                    yield Button("Preview Diff", id="btn-ref-preview", variant="default")
                    yield Button("Apply Refactor", id="btn-ref-apply", variant="primary", disabled=True)
                    yield Button("Close", id="btn-ref-close", variant="default")

    def on_key(self, event: events.Key) -> None:
        _handle_spatial_nav_key(self, event)

    def on_mount(self) -> None:
        self._apply_responsive_layout()
        self._sync_undo_button()
        if not self._broken_rows:
            try:
                self.query_one("#ref-broken-source", Select).disabled = True
            except Exception:
                pass
        self._switch_tab(self._active_tab)

    def on_resize(self, _event: events.Resize) -> None:
        self._apply_responsive_layout()

    def _viewport_flags(self) -> tuple[bool, bool]:
        try:
            w = getattr(self.app.size, "width", 120) or 120
            h = getattr(self.app.size, "height", 36) or 36
        except Exception:
            w, h = 120, 36
        return (w < 105), (w < 105 or h < 28)

    def _apply_responsive_layout(self) -> None:
        compact_w, compact_box = self._viewport_flags()
        try:
            self.query_one("#refactor-dialog").set_class(compact_box, "-compact")
        except Exception:
            pass
        b_cnt = f" ({len(self._broken_rows)})" if self._broken_rows else ""
        try:
            self.query_one("#ref-tab-1", _ActionChip).update(" Rename " if compact_w else " Rename Note ID ")
            self.query_one("#ref-tab-2", _ActionChip).update(
                f" Redirect{b_cnt} " if compact_w else f" Bulk Redirect Broken{b_cnt} "
            )
            label_map = {
                "#btn-ref-undo": "Undo" if compact_w else "Undo Last",
                "#btn-ref-preview": "Preview" if compact_w else "Preview Diff",
                "#btn-ref-apply": "Apply" if compact_w else "Apply Refactor",
                "#btn-ref-close": "Close",
            }
            for bid, lbl in label_map.items():
                btn = self.query_one(bid, Button)
                if str(btn.label) != lbl:
                    btn.label = lbl
                    btn.refresh(layout=True)
        except Exception:
            pass

    def _sync_undo_button(self) -> None:
        try:
            btn_undo = self.query_one("#btn-ref-undo", Button)
            btn_undo.disabled = not (has_refactor_undo(self.vault) if has_refactor_undo else False)
        except Exception:
            pass

    def _set_status(self, message: str, tone: str = "muted") -> None:
        color = self.pal.get(tone, self.pal["muted"])
        try:
            self.query_one("#refactor-status", Static).update(
                Text(message, style=color, no_wrap=True, overflow="ellipsis")
            )
        except Exception:
            pass

    def _switch_tab(self, tab_idx: int) -> None:
        self._active_tab = 2 if tab_idx == 2 else 1
        self._plan = None
        try:
            self.query_one("#refactor-switcher", ContentSwitcher).current = f"ref-pane-{self._active_tab}"
            self.query_one("#ref-tab-1", _ActionChip).set_class(self._active_tab == 1, "-active")
            self.query_one("#ref-tab-2", _ActionChip).set_class(self._active_tab == 2, "-active")
            self.query_one("#btn-ref-apply", Button).disabled = True
            if self._active_tab == 2 and not self._broken_rows:
                self._set_status("Vault has 0 broken links", "accent")
                self.query_one("#refactor-diff-view", Static).update(
                    Text("No broken links detected across the vault.", style=self.pal["accent"])
                )
            else:
                self._set_status("Dry-run before apply · Full Undo", "muted")
                self.query_one("#refactor-diff-view", Static).update(
                    Text(
                        "Click Preview Diff to compute deterministic frontmatter & wikilink changes (skips code blocks).",
                        style=self.pal["muted"],
                    )
                )
            if self._active_tab == 1:
                self.query_one("#ref-rename-target", Input).focus()
            elif self._broken_rows:
                self.query_one("#ref-broken-target", Select).focus()
        except Exception:
            pass

    def _invalidate_preview(self) -> None:
        self._plan = None
        try:
            self.query_one("#btn-ref-apply", Button).disabled = True
        except Exception:
            pass

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "ref-rename-target":
            self._invalidate_preview()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        if event.input.id == "ref-rename-target":
            self._preview_refactor()

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id in ("ref-rename-source", "ref-broken-target"):
            self._invalidate_preview()
        elif event.select.id == "ref-broken-source":
            self._invalidate_preview()
            chosen = "" if (event.select.is_blank() or event.value == Select.NULL or event.value is None) else str(event.value)
            sug = next(
                (r.get("suggested_target", "") for r in self._broken_rows if r["target"] == chosen),
                "",
            )
            try:
                sel_dst = self.query_one("#ref-broken-target", Select)
                sel_dst.value = sug if (sug and sug in self.vault.notes) else Select.NULL
            except Exception:
                pass

    def _render_plan_preview(self, plan: RefactorPlan) -> None:
        pal = self.pal
        dark = self._is_dark()
        if plan.error:
            self._set_status(plan.error, "error")
            self.query_one("#refactor-diff-view", Static).update(Text(f"[X] {plan.error}", style=pal["error"]))
            self.query_one("#btn-ref-apply", Button).disabled = True
            return

        if not plan.changes:
            msg = plan.warnings[0] if plan.warnings else "No matching references found."
            self._set_status(msg, "warn")
            self.query_one("#refactor-diff-view", Static).update(Text(msg, style=pal["warn"]))
            self.query_one("#btn-ref-apply", Button).disabled = True
            return

        preview = Text()
        for warn in plan.warnings:
            preview.append(f"[!] {warn}\n", style=f"bold {pal['warn']}")
        for idx, ch in enumerate(plan.changes):
            if idx or plan.warnings:
                preview.append("\n")
            move_str = f" → {ch.new_rel_path}" if ch.rel_path != ch.new_rel_path else ""
            preview.append(
                f"◆ {ch.rel_path}{move_str}  ({ch.replacements} ref(s))\n",
                style=f"bold {pal['primary']}",
            )
            rows, _add, _rem = compute_unified_diff(
                ch.before_text,
                ch.after_text,
                old_label=f"saved/{ch.rel_path}",
                new_label=f"refactored/{ch.new_rel_path}",
            )
            preview.append_text(_format_diff_renderable(rows, pal, dark))
            preview.append("\n")

        self.query_one("#refactor-diff-view", Static).update(preview)
        self._set_status(
            f"Preview: {len(plan.changes)} file(s) · {plan.total_replacements} link(s)",
            "accent",
        )
        self.query_one("#btn-ref-apply", Button).disabled = False

    def _preview_refactor(self) -> None:
        if self._active_tab == 1:
            if plan_rename_note_id is None:
                self._set_status("Refactor module unavailable.", "error")
                return
            sel_src = self.query_one("#ref-rename-source", Select)
            src_val = sel_src.value
            src_id = "" if (sel_src.is_blank() or src_val is None or src_val == Select.NULL) else str(src_val)
            new_id = self.query_one("#ref-rename-target", Input).value.strip()
            plan = plan_rename_note_id(self.vault, src_id, new_id)
        else:
            if plan_redirect_broken_link is None:
                self._set_status("Refactor module unavailable.", "error")
                return
            sel_b = self.query_one("#ref-broken-source", Select)
            sel_d = self.query_one("#ref-broken-target", Select)
            b_val = sel_b.value
            d_val = sel_d.value
            broken_id = "" if (sel_b.is_blank() or b_val is None or b_val == Select.NULL) else str(b_val)
            dest_id = "" if (sel_d.is_blank() or d_val is None or d_val == Select.NULL) else str(d_val)
            plan = plan_redirect_broken_link(self.vault, broken_id, dest_id)

        self._plan = plan
        self._render_plan_preview(plan)

    def _apply_refactor(self) -> None:
        if self._plan is None or self._plan.error or not self._plan.changes:
            self._preview_refactor()
            return
        if execute_refactor_plan is None:
            self._set_status("Refactor module unavailable.", "error")
            return
        res = execute_refactor_plan(self.vault, self._plan)
        if not res.ok:
            self._set_status(res.error, "error")
            self.query_one("#refactor-diff-view", Static).update(Text(f"[X] {res.error}", style=self.pal["error"]))
            return
        self._changed = True
        if res.action == "rename_id" and res.new_id:
            self.selected_note_after = res.new_id
            if res.old_id:
                self.renamed_pair = (res.old_id, res.new_id)
        self.notify(
            f"[OK] Applied {res.action}: {res.old_id} → {res.new_id} ({res.modified_files} file(s), {res.total_replacements} ref(s))"
        )
        self.dismiss(True)

    def _undo_refactor(self) -> None:
        if undo_last_refactor is None:
            return
        res = undo_last_refactor(self.vault)
        if not res.ok:
            self._set_status(res.error, "error")
            return
        self._changed = True
        if res.action == "undo_rename_id" and res.new_id:
            self.selected_note_after = res.new_id
            if res.old_id:
                self.renamed_pair = (res.old_id, res.new_id)
        self.notify(f"[OK] Reverted refactor: restored {res.modified_files} file(s)")
        self.dismiss(True)

    def action_escape_or_close(self) -> None:
        if isinstance(self.focused, Input):
            self.set_focus(None)
            return
        self.dismiss(self._changed)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "btn-ref-close":
            self.dismiss(self._changed)
        elif bid == "btn-ref-preview":
            self._preview_refactor()
        elif bid == "btn-ref-apply":
            self._apply_refactor()
        elif bid == "btn-ref-undo":
            self._undo_refactor()


class SemanticSearchModal(ModalScreen[str | None]):
    """Opt-in semantic/hybrid search & `.schemarin/embeddings.sqlite` index manager."""

    ALLOW_SELECT = False
    BINDINGS = [
        Binding("escape", "escape_or_close", "Close"),
    ]

    def __init__(self, vault: Vault) -> None:
        super().__init__()
        self.vault = vault
        self._mode: str = "hybrid"
        self._index_gen: int = 0
        self._search_gen: int = 0
        self._indexing: bool = False
        self._searching: bool = False

    def _viewport_flags(self) -> tuple[bool, bool]:
        try:
            w = getattr(self.app.size, "width", 120) or 120
            h = getattr(self.app.size, "height", 36) or 36
        except Exception:
            w, h = 120, 36
        return (w < 105), (w < 105 or h < 28)

    def _apply_responsive_layout(self) -> None:
        compact_w, compact_box = self._viewport_flags()
        try:
            self.query_one("#semantic-dialog").set_class(compact_box, "-compact")
        except Exception:
            pass
        try:
            label_map = {
                "#btn-sem-search": "Find" if compact_w else "Search",
                "#btn-sem-sync": "Sync" if compact_w else "Sync Index",
                "#btn-sem-rebuild": "Rebuild" if compact_w else "Rebuild Index",
                "#btn-sem-close": "Close",
            }
            for bid, lbl in label_map.items():
                btn = self.query_one(bid, Button)
                if str(btn.label) != lbl:
                    btn.label = lbl
                    btn.refresh(layout=True)
        except Exception:
            pass

    def on_resize(self, _event: events.Resize) -> None:
        self._apply_responsive_layout()

    @property
    def pal(self) -> dict[str, str]:
        try:
            return self.app.pal
        except Exception:
            return PALETTES[True]

    def compose(self) -> ComposeResult:
        with Vertical(id="semantic-dialog"):
            with Vertical(id="sem-header"):
                with Horizontal(id="sem-header-top"):
                    yield Static("◆ Semantic & Hybrid Search", id="sem-title")
                    yield Static("Opt-in · 0 background calls", id="sem-status")
            yield Static("", id="sem-index-info", classes="ai-card")
            with Horizontal(id="sem-search-row"):
                yield _ActionChip(
                    "Hybrid",
                    id="btn-sem-mode-hybrid",
                    classes="ai-mode-pill -active",
                    on_activate=lambda: self._set_mode("hybrid"),
                )
                yield _ActionChip(
                    "Semantic",
                    id="btn-sem-mode-semantic",
                    classes="ai-mode-pill",
                    on_activate=lambda: self._set_mode("semantic"),
                )
                yield Input(id="sem-query", placeholder="Type concept or question & press Enter...")
                yield Button("Search", id="btn-sem-search", variant="primary")
            yield VaultOptionList(id="sem-results")
            with Horizontal(id="sem-buttons"):
                with Horizontal(id="sem-footer-left"):
                    yield Button("Sync Index", id="btn-sem-sync", variant="default")
                    yield Button("Rebuild Index", id="btn-sem-rebuild", variant="default")
                with Horizontal(id="sem-footer-right"):
                    yield Button("Close", id="btn-sem-close", variant="default")

    def on_key(self, event: events.Key) -> None:
        _handle_spatial_nav_key(self, event)

    def on_mount(self) -> None:
        self._apply_responsive_layout()
        self._refresh_index_banner()
        self._sync_busy_buttons()
        try:
            self.query_one("#sem-query", Input).focus()
        except Exception:
            pass

    def _set_status(self, message: str, tone: str = "muted") -> None:
        color = self.pal.get(tone, self.pal["muted"])
        try:
            self.query_one("#sem-status", Static).update(
                Text(message, style=color, no_wrap=True, overflow="ellipsis")
            )
        except Exception:
            pass

    def _set_mode(self, mode: str) -> None:
        self._mode = "semantic" if mode == "semantic" else "hybrid"
        try:
            self.query_one("#btn-sem-mode-hybrid", _ActionChip).set_class(self._mode == "hybrid", "-active")
            self.query_one("#btn-sem-mode-semantic", _ActionChip).set_class(self._mode == "semantic", "-active")
        except Exception:
            pass

    def _refresh_index_banner(self, error_detail: str = "") -> None:
        pal = self.pal
        st = embedding_index_status(self.vault) if embedding_index_status else {"exists": False}
        cfg = resolve_embedding_config(vault_path=self.vault.root) if resolve_embedding_config else None
        model_lbl = (cfg.model if cfg and cfg.model else "") or "(not configured)"
        url_lbl = cfg.base_url if cfg else ""

        info = Text()
        if st.get("exists"):
            info.append(
                f"Index: {st['indexed_count']}/{st['vault_notes']} notes  ·  "
                f"Indexed model: {st.get('model') or '?'} ({st.get('dims', 0)}d)  ·  "
                f"{st.get('size_bytes', 0)} B\n",
                style=pal["accent"],
            )
        else:
            info.append(
                f"Index: not created yet ({len(self.vault.notes)} vault notes) — click Sync Index to build.\n",
                style=pal["warn"],
            )
        info.append(f"Configured model: {model_lbl} @ {url_lbl}", style=pal["muted"])
        if error_detail:
            info.append(f"\n[ERR] {error_detail}", style=f"bold {pal['error']}")
        try:
            self.query_one("#sem-index-info", Static).update(info)
        except Exception:
            pass

    def _sync_busy_buttons(self) -> None:
        busy = bool(self._indexing or self._searching)
        for bid in ("#btn-sem-sync", "#btn-sem-rebuild", "#btn-sem-search"):
            try:
                self.query_one(bid, Button).disabled = busy
            except Exception:
                pass

    def _start_index(self, rebuild: bool) -> None:
        if self._indexing or self._searching:
            return
        idx_fn = _app_attr("index_vault", index_vault)
        cfg_fn = _app_attr("resolve_embedding_config", resolve_embedding_config)
        if idx_fn is None or cfg_fn is None:
            self._refresh_index_banner("Embeddings module unavailable.")
            return
        self._index_gen += 1
        gen = self._index_gen
        self._indexing = True
        self._sync_busy_buttons()
        self._set_status("Rebuilding index..." if rebuild else "Syncing index...", "warn")
        self._run_index_worker(rebuild, gen)

    @work(thread=True)
    def _run_index_worker(self, rebuild: bool, gen: int) -> None:
        idx_fn = _app_attr("index_vault", index_vault)
        cfg_fn = _app_attr("resolve_embedding_config", resolve_embedding_config)
        try:
            cfg = cfg_fn(vault_path=self.vault.root)
            stats = idx_fn(self.vault, cfg, rebuild=rebuild)
            err = ""
        except Exception as exc:
            stats = None
            err = str(exc)
        _safe_call_from_thread(self, self._on_index_done, gen, stats, err)

    def _on_index_done(self, gen: int, stats: Any, err: str) -> None:
        if gen == self._index_gen:
            self._indexing = False
        if not getattr(self, "is_mounted", False) or gen != self._index_gen:
            return
        self._sync_busy_buttons()
        if err:
            self._set_status("Index failed", "error")
            self._refresh_index_banner(err)
            return
        self._set_status(
            f"Indexed {stats.indexed} (skipped {stats.skipped})",
            "accent",
        )
        self._refresh_index_banner()

    def _start_search(self) -> None:
        if self._indexing or self._searching:
            return
        query = self.query_one("#sem-query", Input).value.strip()
        if not query:
            self._set_status("Enter a search query first.", "warn")
            self.query_one("#sem-query", Input).focus()
            return
        search_fn = _app_attr("hybrid_search", hybrid_search)
        cfg_fn = _app_attr("resolve_embedding_config", resolve_embedding_config)
        if search_fn is None or cfg_fn is None:
            self._refresh_index_banner("Embeddings module unavailable.")
            return
        self._search_gen += 1
        gen = self._search_gen
        self._searching = True
        self._sync_busy_buttons()
        self._set_status(f"Searching ({self._mode})...", "warn")
        self._run_search_worker(query, self._mode, gen)

    @work(thread=True)
    def _run_search_worker(self, query: str, mode: str, gen: int) -> None:
        search_fn = _app_attr("hybrid_search", hybrid_search)
        cfg_fn = _app_attr("resolve_embedding_config", resolve_embedding_config)
        try:
            cfg = cfg_fn(vault_path=self.vault.root)
            hits = search_fn(self.vault, query, cfg, limit=30, mode=mode)
            err = ""
        except Exception as exc:
            hits = []
            err = str(exc)
        _safe_call_from_thread(self, self._on_search_done, gen, query, mode, hits, err)

    def _on_search_done(self, gen: int, query: str, mode: str, hits: list[Any], err: str) -> None:
        if gen == self._search_gen:
            self._searching = False
        if not getattr(self, "is_mounted", False) or gen != self._search_gen:
            return
        self._sync_busy_buttons()
        try:
            ol = self.query_one("#sem-results", VaultOptionList)
        except Exception:
            return
        ol.clear_options()
        if err:
            self._set_status("Search failed", "error")
            self._refresh_index_banner(err)
            ol.add_option(Option(Text(f"[X] {err}", style=self.pal["error"]), id="_err", disabled=True))
            return

        self._refresh_index_banner()
        if not hits:
            self._set_status(f"0 matches ({mode})", "muted")
            ol.add_option(Option(Text(f"No matches found for '{query}'.", style=self.pal["muted"]), id="_none", disabled=True))
            return

        pal = self.pal
        for h in hits:
            n = h.note
            lbl = Text(no_wrap=True, overflow="ellipsis")
            lbl.append(f"[{h.score:>5.1f}] ", pal["warn"])
            lbl.append(f"{h.match_field:<8} ", pal["accent"])
            lbl.append(f"{n.id}  ", f"bold {pal['fg']}")
            lbl.append(truncate_cells(n.title, 30), pal["muted"])
            if h.snippet:
                lbl.append(f"  · {truncate_cells(h.snippet, 48)}", pal["muted"])
            ol.add_option(Option(lbl, id=n.id))
        ol.highlighted = 0
        self._set_status(f"{len(hits)} hit(s) · {mode}", "accent")

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        if event.input.id == "sem-query":
            self._start_search()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        if event.option_list.id != "sem-results" or not event.option_id or str(event.option_id).startswith("_"):
            return
        self.dismiss(str(event.option_id))

    def action_escape_or_close(self) -> None:
        if isinstance(self.focused, Input):
            self.set_focus(None)
            return
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "btn-sem-close":
            self.dismiss(None)
        elif bid == "btn-sem-search":
            self._start_search()
        elif bid == "btn-sem-sync":
            self._start_index(False)
        elif bid == "btn-sem-rebuild":
            self._start_index(True)


class AIAssistantModal(ModalScreen[None]):
    """4-Tab Hybrid AI Workbench: Analyze & Tick, Draft & Diff Gate, Cross-Vault & Note History."""

    ALLOW_SELECT = False
    BINDINGS = [
        Binding("escape", "escape_or_close", "Close"),
    ]

    def __init__(self, note: Note, vault: Vault | None = None, initial_tab: int = 1, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.note = note
        self.vault = vault
        self.active_tab: int = max(1, min(4, int(initial_tab)))
        self._summary: AISummary | None = None
        self._org: AIOrganization | None = None
        self._analysis: AIAnalysisResult | None = None
        self._analysis_started: bool = False
        self._draft: AINoteDraft | None = None
        self._edit_draft: AINoteDraft | None = None
        self._qa_history: list[tuple[str, str]] = []
        self._last_draft_err: str | None = None
        self._draft_mode: str = "edit"
        self._tick_items: dict[str, dict[str, Any]] = {}
        self._vault_tick_items: dict[str, dict[str, Any]] = {}
        self._checklist_populated: bool = False
        self._vault_checklist_populated: bool = False
        self._revisions: list[RevisionRecord] = []
        self._selected_rev_id: str = ""
        self._analysis_gen: int = 0
        self._draft_gen: int = 0

    def on_key(self, event: events.Key) -> None:
        _handle_spatial_nav_key(self, event)

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        return True

    def compose(self) -> ComposeResult:
        with Vertical(id="ai-modal-dialog"):
            with Vertical(id="ai-modal-header"):
                with Horizontal(id="ai-header-top"):
                    yield Static(Text(f"◆ Schemarin AI Workbench · {self.note.title}"), id="ai-modal-title")
                    yield Static("Ready · Local data loaded", id="ai-modal-status")
                with Horizontal(id="ai-tab-bar"):
                    yield _ActionChip(" Analyze & Tick ", id="ai-tab-1", classes="ai-tab -active", on_activate=lambda: self.action_switch_tab(1))
                    yield _ActionChip(" Draft & Diff ", id="ai-tab-2", classes="ai-tab", on_activate=lambda: self.action_switch_tab(2))
                    yield _ActionChip(" Cross-Vault ", id="ai-tab-3", classes="ai-tab", on_activate=lambda: self.action_switch_tab(3))
                    yield _ActionChip(" Note History ", id="ai-tab-4", classes="ai-tab", on_activate=lambda: self.action_switch_tab(4))

            with ContentSwitcher(id="ai-tab-switcher", initial=f"ai-pane-{self.active_tab}"):
                # ── Tab 1: Analyze & Tick ──
                with Horizontal(id="ai-pane-1", classes="ai-pane-split"):
                    with VaultVerticalScroll(classes="ai-col-left"):
                        yield Static("SUMMARY", classes="ai-sec-title")
                        yield Static("Analyzing note content...", id="ai-summary-content", classes="ai-card")
                        yield Static("KEY POINTS", classes="ai-sec-title")
                        yield Static("Extracting key insights...", id="ai-keypoints-content", classes="ai-card")
                        yield Static("CURRENT NOTE STATE (Instant Local)", classes="ai-sec-title")
                        yield Static("", id="ai-state-card", classes="ai-card")
                    with Vertical(classes="ai-col-right"):
                        yield Static("SUGGESTED UPDATES · Tick items to apply", id="ai-org-content", classes="ai-sec-title")
                        yield VaultSelectionList(id="ai-checklist")
                        yield Static("Space/Click: toggle · Apply saves auto-snapshot first", classes="ai-mini-hint")

                # ── Tab 2: Draft & Diff (Mandatory Approval Gate) ──
                with Vertical(id="ai-pane-2"):
                    with Horizontal(id="ai-input-row"):
                        yield _ActionChip("Edit Note", id="pill-mode-edit", classes="ai-mode-pill -active", on_activate=lambda: self._set_draft_mode("edit"))
                        yield _ActionChip("Q&A", id="pill-mode-qa", classes="ai-mode-pill", on_activate=lambda: self._set_draft_mode("qa"))
                        yield Input(placeholder="Describe note edits to draft (or switch to Q&A)...", id="ai-prompt-input")
                        yield Button("Draft", variant="primary", id="btn-ai-draft")
                    yield Static("", id="ai-approval-strip")
                    with VaultVerticalScroll(id="ai-diff-scroll"):
                        yield Static("", id="ai-diff-view")

                # ── Tab 3: Cross-Vault Audit ──
                with Horizontal(id="ai-pane-3", classes="ai-pane-split"):
                    with VaultVerticalScroll(classes="ai-col-left"):
                        yield Static("BROKEN LINKS & CONFLICTS", classes="ai-sec-title")
                        yield Static("Scanning vault...", id="ai-audit-broken", classes="ai-card")
                        yield Static("", id="ai-audit-tensions", classes="ai-card")
                        yield Static("STAGING & HEALTH READINESS", id="ai-audit-ready-hdr", classes="ai-sec-title")
                        yield Static("", id="ai-audit-readiness", classes="ai-card")
                    with Vertical(classes="ai-col-right"):
                        yield Static("CROSS-VAULT REPAIRS & LINKS", id="ai-vault-tick-hdr", classes="ai-sec-title")
                        yield VaultSelectionList(id="ai-vault-checklist")
                        yield Static("Space/Click: toggle · Preview Diff inspects body link edits", classes="ai-mini-hint")

                # ── Tab 4: Note Revision History ──
                with Horizontal(id="ai-pane-4", classes="ai-pane-split"):
                    with Vertical(classes="ai-col-left"):
                        yield Static("REVISION SNAPSHOTS", id="ai-hist-hdr", classes="ai-sec-title")
                        yield ListView(id="ai-hist-list", classes="ai-hist-list")
                        yield Static("SELECTED SNAPSHOT DETAILS", classes="ai-sec-title")
                        yield Static("", id="ai-hist-meta-card", classes="ai-card")
                    with Vertical(classes="ai-col-right"):
                        yield Static("FULL DIFF PREVIEW", id="ai-hist-diff-hdr", classes="ai-sec-title")
                        with VaultVerticalScroll(id="ai-hist-diff-scroll"):
                            yield Static("", id="ai-hist-diff-view")

            with Horizontal(id="ai-modal-buttons"):
                with Horizontal(id="ai-footer-left"):
                    yield Button("Re-analyze", id="btn-ai-reanalyze")
                    yield Button("Heuristics", id="btn-ai-fallback")
                    yield Button("Profile", id="btn-ai-profile")
                    yield Button("Regenerate", id="btn-ai-regen")
                    yield Button("Open in Editor", id="btn-ai-open-editor")
                    yield Button("Re-scan Vault", id="btn-ai-rescan")
                    yield Button("Vault Refactor", id="btn-ai-vault-refactor")
                with Horizontal(id="ai-footer-right"):
                    yield Button("Preview Diff", id="btn-ai-preview-diff")
                    yield Button("Apply Selected", variant="primary", id="btn-ai-apply-all")
                    yield Button("Approve & Save", variant="success", id="btn-ai-approve")
                    yield Button("Discard", variant="error", id="btn-ai-discard")
                    yield Button("Preview Diff", id="btn-ai-preview-links")
                    yield Button("Apply Fixes", variant="primary", id="btn-ai-apply-links")
                    yield Button("Open in Editor", id="btn-ai-edit-rev")
                    yield Button("Rollback", variant="primary", id="btn-ai-rollback")
                    yield Button("Close", id="btn-ai-close")

    def on_mount(self) -> None:
        self._render_instant_local_panels()
        self._sync_tab_chrome()
        self._apply_responsive_labels()
        if self.active_tab == 1:
            self._refresh_header_and_run()
        else:
            _mode, short = self._model_display_summary()
            try:
                self.query_one("#ai-modal-status", Static).update(
                    Text(f"Ready · ◆ {short}", style=self.pal["muted"])
                )
            except Exception:
                pass

    def on_resize(self, _event: events.Resize) -> None:
        self._apply_responsive_labels()

    def _viewport_flags(self) -> tuple[bool, bool, int]:
        try:
            w = getattr(self.app.size, "width", 120) or 120
            h = getattr(self.app.size, "height", 36) or 36
        except Exception:
            w, h = 120, 36
        return (w < 105), (w < 105 or h < 28), w

    def _refresh_tab_labels(self) -> None:
        compact_w, _compact_box, _w = self._viewport_flags()
        has_pending_edit = bool(self._draft and self._draft.mode == "edit" and self._draft.proposed_markdown)
        issues_cnt = 0
        if self._analysis and self._analysis.cross_vault:
            issues_cnt = len(self._analysis.cross_vault.broken_links) + len(self._analysis.cross_vault.potential_conflicts)
        elif self.vault:
            issues_cnt = len(self.vault.broken_links(self.note.id))
        rev_cnt = len(self._revisions)
        try:
            self.query_one("#ai-tab-1", _ActionChip).update(" Analyze " if compact_w else " Analyze & Tick ")
            self.query_one("#ai-tab-2", _ActionChip).update(
                (" Draft* " if has_pending_edit else " Draft ")
                if compact_w
                else (" Draft & Diff · Pending " if has_pending_edit else " Draft & Diff ")
            )
            self.query_one("#ai-tab-3", _ActionChip).update(
                (f" Vault ({issues_cnt}) " if issues_cnt else " Vault ")
                if compact_w
                else (f" Cross-Vault ({issues_cnt}) " if issues_cnt else " Cross-Vault ")
            )
            self.query_one("#ai-tab-4", _ActionChip).update(
                (f" Hist ({rev_cnt}) " if rev_cnt else " Hist ")
                if compact_w
                else (f" Note History ({rev_cnt}) " if rev_cnt else " Note History ")
            )
        except Exception:
            pass

    def _apply_responsive_labels(self) -> None:
        compact_w, compact_box, w = self._viewport_flags()
        med_w = w <= 132
        try:
            self.query_one("#ai-modal-dialog").set_class(compact_box, "-compact")
            max_title = 20 if compact_w else (26 if med_w else 44)
            raw_t = self.note.title or self.note.id
            short_t = truncate_cells(raw_t, max_title)
            prefix = "◆ AI" if compact_w else "◆ Schemarin AI Workbench"
            self.query_one("#ai-modal-title", Static).update(Text(f"{prefix} · {short_t}"))
        except Exception:
            pass

        label_map = {
            "#btn-ai-reanalyze": ("Re-run" if compact_w or med_w else "Re-analyze"),
            "#btn-ai-fallback": ("Heur" if compact_w else "Heuristics"),
            "#btn-ai-profile": ("Prof" if compact_w else "Profile"),
            "#btn-ai-preview-diff": ("Diff" if med_w else "Preview Diff"),
            "#btn-ai-preview-links": ("Diff" if med_w else "Preview Diff"),
            "#btn-ai-rescan": ("Scan" if compact_w else "Re-scan Vault"),
            "#btn-ai-vault-refactor": ("Refactor" if compact_w else "Vault Refactor"),
            "#btn-ai-regen": ("Regen" if compact_w else "Regenerate"),
            "#btn-ai-open-editor": ("Edit" if compact_w else "Open in Editor"),
            "#btn-ai-approve": ("Save" if compact_w else "Approve & Save"),
            "#btn-ai-discard": (
                ("Clear" if compact_w else "Clear Q&A")
                if self._draft_mode == "qa"
                else ("Drop" if compact_w else "Discard")
            ),
            "#btn-ai-draft": ("Ask" if self._draft_mode == "qa" else "Draft"),
            "#btn-ai-edit-rev": ("Edit" if compact_w else (f"Open {self._selected_rev_id} in Editor" if self._selected_rev_id else "Open in Editor")),
            "#btn-ai-rollback": ("Rollback" if compact_w else (f"Rollback to {self._selected_rev_id}" if self._selected_rev_id else "Rollback")),
            "#btn-ai-close": "Close",
        }
        for sel, lbl in label_map.items():
            try:
                btn = self.query_one(sel, Button)
                if str(btn.label) != lbl:
                    btn.label = lbl
                    btn.refresh(layout=True)
            except Exception:
                pass
        try:
            self.query_one("#pill-mode-edit", _ActionChip).update("Edit" if compact_w else "Edit Note")
            self.query_one("#pill-mode-qa", _ActionChip).update("Q&A")
        except Exception:
            pass
        self._refresh_tab_labels()
        self._update_apply_button_count()

    def _pal_and_dark(self) -> tuple[dict[str, str], bool]:
        app = getattr(self, "_app", None)
        if app is not None and hasattr(app, "pal"):
            dark = getattr(getattr(app, "current_theme", None), "dark", True)
            return app.pal, bool(dark)
        try:
            return self.app.pal, bool(self.app.current_theme.dark)
        except Exception:
            return PALETTES[True], True

    @property
    def pal(self) -> dict[str, str]:
        return self._pal_and_dark()[0]

    def _render_instant_local_panels(self) -> None:
        """Populate local note state, pre-draft markdown, cross-vault check, and history immediately (0 ms)."""
        broken_n = len(self.vault.broken_links(self.note.id)) if self.vault else 0
        tags_s = " ".join(f"#{t}" for t in sorted(self.note.tags)) or "(none)"
        state_str = (
            f"Type: {self.note.type}  ·  Gov: {self.note.governance or 'active'}  ·  Tags: {tags_s}\n"
            f"Claims: {len(self.note.claims)}  ·  Links: {len(self.note.links)} ({broken_n} broken)\n"
            f"File: {self.note.file or self.note.id}"
        )
        try:
            self.query_one("#ai-state-card", Static).update(Text(state_str))
        except Exception:
            pass

        # Pre-draft Tab 2 view shows saved note so user isn't prompting blindly
        if self._draft is None:
            self._render_tab2_view()

        # Instant Cross-Vault local audit (without waiting for LLM)
        if compute_local_cross_vault_audit is not None:
            local_audit = compute_local_cross_vault_audit(self.note, self.vault)
            self._render_cross_vault(local_audit)

        # Instant Tab 4 Revision History
        self._reload_history_panel()

    def _render_cross_vault(self, audit: CrossVaultAudit) -> None:
        pal, _ = self._pal_and_dark()
        broken_txt = Text()
        if audit.broken_links:
            for bt, sug in audit.broken_links.items():
                broken_txt.append("[X] Broken Link: ", style=f"bold {pal['error']}")
                broken_txt.append(f"[[{bt}]]", style="bold")
                if sug:
                    broken_txt.append(" → closest match: ")
                    broken_txt.append(f"[[{sug}]]\n", style=pal["accent"])
                else:
                    broken_txt.append(" (no close match)\n", style=pal["muted"])
        else:
            broken_txt.append("No broken links in this note.", style=pal["accent"])

        tens_txt = Text()
        if audit.potential_conflicts:
            for c_desc in audit.potential_conflicts:
                tens_txt.append("[!] Tension: ", style=f"bold {pal['warn']}")
                tens_txt.append(f"{c_desc}\n")
        else:
            tens_txt.append("No claim or graph conflicts detected.", style=pal["muted"])

        ready_txt = Text()
        passed = sum(1 for ok, _ in audit.readiness_checks if ok)
        total = len(audit.readiness_checks)
        for ok, msg in audit.readiness_checks:
            ready_txt.append("[OK] " if ok else "[X] ", style=pal["accent"] if ok else pal["error"])
            ready_txt.append(f"{msg}\n")

        try:
            self.query_one("#ai-audit-broken", Static).update(broken_txt)
            self.query_one("#ai-audit-tensions", Static).update(tens_txt)
            self.query_one("#ai-audit-ready-hdr", Static).update(
                f"STAGING & HEALTH READINESS ({passed}/{total})"
            )
            self.query_one("#ai-audit-readiness", Static).update(ready_txt or "Ready.")

            issues_cnt = len(audit.broken_links) + len(audit.potential_conflicts)
            self._refresh_tab_labels()

            # Build Tab 3 selectable fixes & links
            vl = self.query_one("#ai-vault-checklist", VaultSelectionList)
            vl.clear_options()
            self._vault_tick_items.clear()
            opts: list[Selection] = []
            for bt, sug in audit.broken_links.items():
                if sug:
                    key = f"fix:{bt}->{sug}"
                    self._vault_tick_items[key] = {"kind": "fix", "old": bt, "new": sug}
                    lbl = Text.assemble(("Fix  · ", f"bold {pal['warn']}"), f"[[{bt}]] → [[{sug}]]")
                    opts.append(Selection(lbl, key, True))
            for sl in audit.suggested_links:
                key = f"vlink:{sl.target}"
                self._vault_tick_items[key] = {"kind": "link", "link": sl}
                lbl = Text.assemble(
                    ("Link · ", f"bold {pal['accent']}"),
                    f"→ [[{sl.target}]] ({sl.relation}, {sl.weight:.2f})",
                )
                opts.append(Selection(lbl, key, True))
            if opts:
                vl.add_options(opts)
                self._vault_checklist_populated = True
            else:
                vl.add_option(Selection(Text("No missing links or repairs suggested", style=pal["muted"]), "noop", False, disabled=True))
                self._vault_checklist_populated = False
            self._update_apply_button_count()
        except Exception:
            pass

    def _reload_history_panel(self, create_baseline: bool | None = None) -> None:
        try:
            do_baseline = (self.active_tab == 4) if create_baseline is None else create_baseline
            self._revisions = (
                ensure_baseline_revision(self.vault, self.note)
                if do_baseline
                else list_revisions(self.vault, self.note.id)
            )
            lv = self.query_one("#ai-hist-list", ListView)
            lv.clear()
            self.query_one("#ai-hist-hdr", Static).update(
                f"REVISION SNAPSHOTS · {self.note.id} ({len(self._revisions)})"
            )
            self._refresh_tab_labels()
            for i, rec in enumerate(self._revisions):
                tag = "  [Current]" if i == 0 else ""
                lv.append(ListItem(Label(Text(f"{rec.rev_id} · {rec.timestamp[5:16]} · {rec.reason}{tag}"))))
            if self._revisions:
                # Default highlight: previous snapshot if at least 2 exist so diff is meaningful right away
                pick = 1 if len(self._revisions) > 1 else 0
                lv.index = pick
                self._show_history_index(pick)
            else:
                self._selected_rev_id = ""
                self.query_one("#btn-ai-rollback", Button).disabled = True
                self.query_one("#btn-ai-edit-rev", Button).disabled = True
        except Exception:
            pass

    def _show_history_index(self, idx: int) -> None:
        if not (0 <= idx < len(self._revisions)):
            return
        rec = self._revisions[idx]
        self._selected_rev_id = rec.rev_id
        pal, dark = self._pal_and_dark()
        cur_md = _current_note_text(self.vault, self.note)
        rows, added, removed = compute_unified_diff(
            cur_md,
            rec.content,
            old_label=f"current ({self.note.id})",
            new_label=f"{rec.rev_id} ({rec.reason})",
        )
        try:
            self.query_one("#ai-hist-meta-card", Static).update(
                f"Snapshot: {rec.rev_id} · Reason: {rec.reason}\n"
                f"Saved at: {rec.timestamp} · Diff: +{added} / -{removed} lines"
            )
            self.query_one("#ai-hist-diff-hdr", Static).update(
                f"FULL DIFF PREVIEW · Restore {rec.rev_id} vs Current"
            )
            compact_w, _, _ = self._viewport_flags()
            self.query_one("#ai-hist-diff-view", Static).update(_format_diff_renderable(rows, pal, dark))
            self.query_one("#btn-ai-rollback", Button).label = (
                "Rollback" if compact_w else f"Rollback to {rec.rev_id}"
            )
            self.query_one("#btn-ai-edit-rev", Button).label = (
                "Edit" if compact_w else f"Open {rec.rev_id} in Editor"
            )
            is_identical = (added == 0 and removed == 0)
            self.query_one("#btn-ai-rollback", Button).disabled = is_identical
        except Exception:
            pass

    def _sync_tab_chrome(self) -> None:
        try:
            self.query_one("#ai-tab-switcher", ContentSwitcher).current = f"ai-pane-{self.active_tab}"
            for i in range(1, 5):
                chip = self.query_one(f"#ai-tab-{i}", _ActionChip)
                chip.set_class(i == self.active_tab, "-active")
        except Exception:
            pass

        tab_buttons = {
            1: {"#btn-ai-reanalyze", "#btn-ai-fallback", "#btn-ai-profile", "#btn-ai-preview-diff", "#btn-ai-apply-all", "#btn-ai-close"},
            2: {"#btn-ai-regen", "#btn-ai-open-editor", "#btn-ai-approve", "#btn-ai-discard", "#btn-ai-close"},
            3: {"#btn-ai-rescan", "#btn-ai-vault-refactor", "#btn-ai-profile", "#btn-ai-preview-links", "#btn-ai-apply-links", "#btn-ai-close"},
            4: {"#btn-ai-edit-rev", "#btn-ai-rollback", "#btn-ai-close"},
        }
        all_btns = {
            "#btn-ai-reanalyze", "#btn-ai-fallback", "#btn-ai-profile", "#btn-ai-regen",
            "#btn-ai-open-editor", "#btn-ai-rescan", "#btn-ai-vault-refactor", "#btn-ai-preview-diff",
            "#btn-ai-apply-all", "#btn-ai-approve", "#btn-ai-discard", "#btn-ai-preview-links",
            "#btn-ai-apply-links", "#btn-ai-edit-rev", "#btn-ai-rollback", "#btn-ai-close",
        }
        visible = tab_buttons.get(self.active_tab, set())
        for sel in all_btns:
            try:
                self.query_one(sel, Button).display = sel in visible
            except Exception:
                pass

        self._focus_active_tab_widget()

    def _focus_active_tab_widget(self) -> None:
        target_map = {
            1: "#ai-checklist",
            2: "#btn-ai-approve" if (self._draft and self._draft.mode == "edit" and self._draft.proposed_markdown) else "#ai-prompt-input",
            3: "#ai-vault-checklist",
            4: "#ai-hist-list",
        }
        sel = target_map.get(self.active_tab)
        if sel:
            try:
                self.query_one(sel).focus()
            except Exception:
                pass

    def action_switch_tab(self, tab_index: int) -> None:
        self.active_tab = max(1, min(4, int(tab_index)))
        if self.active_tab == 1 and not self._analysis_started:
            self._refresh_header_and_run()
        elif self.active_tab == 4:
            self._reload_history_panel()
        self._sync_tab_chrome()

    def action_escape_or_close(self) -> None:
        try:
            if isinstance(self.focused, Input):
                self.set_focus(None)
                return
        except Exception:
            pass
        self.dismiss(None)

    def _set_draft_mode(self, mode: str) -> None:
        self._draft_mode = "qa" if mode == "qa" else "edit"
        self._last_draft_err = None
        if self._draft_mode == "edit":
            self._draft = self._edit_draft
        try:
            self.query_one("#pill-mode-edit", _ActionChip).set_class(self._draft_mode == "edit", "-active")
            self.query_one("#pill-mode-qa", _ActionChip).set_class(self._draft_mode == "qa", "-active")
            inp = self.query_one("#ai-prompt-input", Input)
            inp.placeholder = (
                "Ask a question about this note or linked vault notes..."
                if self._draft_mode == "qa"
                else "Describe edits to draft for this note..."
            )
            btn_draft = self.query_one("#btn-ai-draft", Button)
            btn_draft.label = "Ask" if self._draft_mode == "qa" else "Draft"
            btn_draft.refresh(layout=True)
        except Exception:
            pass
        self._render_tab2_view()

    def _read_note_disk_text(self) -> str | None:
        if self.vault and self.vault.root and self.note.file:
            p = Path(self.note.file)
            if not p.is_absolute():
                p = self.vault.root / p
            if p.exists():
                try:
                    return p.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    return None
        return None

    def _render_tab2_view(self) -> None:
        pal, dark = self._pal_and_dark()
        try:
            compact_w, _, _ = self._viewport_flags()
            strip = self.query_one("#ai-approval-strip", Static)
            view = self.query_one("#ai-diff-view", Static)
            has_pending_edit = bool(self._edit_draft and self._edit_draft.proposed_markdown)
            btn_discard = self.query_one("#btn-ai-discard", Button)

            if self._draft_mode == "qa":
                self.query_one("#btn-ai-approve", Button).disabled = True
                self.query_one("#btn-ai-open-editor", Button).disabled = True
                btn_discard.label = "Clear" if compact_w else "Clear Q&A"
                btn_discard.disabled = not bool(self._qa_history)
                btn_discard.refresh(layout=True)
                self.query_one("#btn-ai-regen", Button).disabled = not bool(self._qa_history)

                if self._last_draft_err:
                    strip.display = True
                    strip.set_class(False, "-info")
                    strip.set_class(True, "-error")
                    strip.update(Text(f"[ERR] {self._last_draft_err}", no_wrap=True, overflow="ellipsis"))
                    self._refresh_tab_labels()
                    err_txt = Text()
                    err_txt.append("Live model request failed:\n", style=f"bold {pal['error']}")
                    err_txt.append(f"{self._last_draft_err}\n\n", style=pal["error"])
                    err_txt.append("Check the Model ID, API key, or endpoint in 'Profile'.", style=pal["muted"])
                    view.update(err_txt)
                    return

                if not self._qa_history:
                    strip.display = False
                    self._refresh_tab_labels()
                    cur_md = render_note_markdown(self.note, base_text=self._read_note_disk_text())
                    preview = Text()
                    preview.append("CURRENT SAVED NOTE (Reference before asking Q&A)\n\n", style=f"bold {pal['muted']}")
                    preview.append(cur_md)
                    view.update(preview)
                    return

                strip.display = True
                strip.set_class(False, "-error")
                strip.set_class(True, "-info")
                turn_count = len(self._qa_history)
                strip.update(
                    f"Q&A ({turn_count} turns · Read-only)"
                    if compact_w
                    else f"Q&A CONVERSATION ({turn_count} turn(s) · Read-only · note has not been modified)"
                )
                self._refresh_tab_labels()
                ans_txt = Text()
                if self._draft and self._draft.mode == "qa" and isinstance(self._draft.raw_response, dict) and self._draft.raw_response.get("error"):
                    ans_txt.append(f"[Fallback to Heuristics: {self._draft.raw_response['error']}]\n\n", style=pal["warn"])
                for idx, (q_s, a_s) in enumerate(self._qa_history, 1):
                    if idx > 1:
                        ans_txt.append("\n" + ("─" * 48) + "\n\n", style=pal["muted"])
                    ans_txt.append(f"Q{idx}: {q_s}\n\n", style=f"bold {pal['primary']}")
                    if a_s:
                        ans_txt.append_text(render_markdown_to_rich(a_s, pal))
                    else:
                        ans_txt.append("(No answer generated)", style=pal["muted"])
                view.update(ans_txt)
                try:
                    self.call_after_refresh(lambda: self.query_one("#ai-diff-scroll").scroll_end(animate=False))
                except Exception:
                    pass
                return

            # Edit Note mode
            btn_discard.label = "Drop" if compact_w else "Discard"
            btn_discard.refresh(layout=True)
            self.query_one("#btn-ai-approve", Button).disabled = not has_pending_edit
            self.query_one("#btn-ai-open-editor", Button).disabled = not has_pending_edit
            btn_discard.disabled = not has_pending_edit
            self.query_one("#btn-ai-regen", Button).disabled = not has_pending_edit

            if self._last_draft_err:
                strip.display = True
                strip.set_class(False, "-info")
                strip.set_class(True, "-error")
                strip.update(Text(f"[ERR] {self._last_draft_err}", no_wrap=True, overflow="ellipsis"))
                self._refresh_tab_labels()
                err_txt = Text()
                err_txt.append("Live model request failed:\n", style=f"bold {pal['error']}")
                err_txt.append(f"{self._last_draft_err}\n\n", style=pal["error"])
                err_txt.append("Check the Model ID, API key, or endpoint in 'Profile'.", style=pal["muted"])
                view.update(err_txt)
                return

            edit_draft = self._edit_draft
            if edit_draft is None or not edit_draft.proposed_markdown:
                strip.display = False
                strip.set_class(False, "-error")
                self._refresh_tab_labels()
                cur_md = render_note_markdown(self.note, base_text=self._read_note_disk_text())
                preview = Text()
                preview.append("CURRENT SAVED NOTE (Reference before prompting)\n\n", style=f"bold {pal['muted']}")
                preview.append(cur_md)
                view.update(preview)
                return

            # Edit Draft with Diff Preview & Mandatory Approval
            base_md = render_note_markdown(self.note, base_text=self._read_note_disk_text())
            rows, added, removed = compute_unified_diff(
                base_md,
                edit_draft.proposed_markdown,
                old_label=f"saved: {self.note.file or self.note.id}",
                new_label="draft: AI Proposed Edit",
            )
            strip.display = True
            strip.set_class(False, "-info")
            strip.set_class(False, "-error")
            strip.update(
                Text(
                    f"[!] PENDING APPROVAL — Not saved yet  [+{added}/-{removed}]"
                    if compact_w
                    else f"[!] PENDING APPROVAL — Review diff vs saved note. Nothing saved yet.  [+{added} / -{removed} lines]",
                    style=pal["warn"],
                )
            )
            self._refresh_tab_labels()
            diff_txt = _format_diff_renderable(rows, pal, dark)
            if edit_draft.rationale:
                hdr = Text()
                hdr.append(f"Rationale: {edit_draft.rationale}\n\n", style=f"italic {pal['muted']}")
                hdr.append_text(diff_txt)
                view.update(hdr)
            else:
                view.update(diff_txt)
        except Exception:
            pass

    @staticmethod
    def _format_worker_error(cfg: AIConfig | None, exc: Exception) -> str:
        if _extract_http_error_detail is not None and isinstance(exc, urllib.error.HTTPError):
            detail = _extract_http_error_detail(exc)
        else:
            detail = str(exc)
        model_name = (getattr(cfg, "model", "") or "").strip() or "(unset)"
        return f"Cannot reach model '{model_name}': {detail}"

    def _model_display_summary(self) -> tuple[str, str]:
        vroot = self.vault.root if self.vault else None
        if resolve_active_profile_info is not None and describe_ai_mode is not None:
            cfg, _pid, prof_name = resolve_active_profile_info(vault_path=vroot)
            mode, short = describe_ai_mode(cfg, prof_name)
            return mode, short
        if resolve_ai_config is not None:
            cfg = resolve_ai_config(vault_path=vroot)
            return ("cloud" if cfg.api_key else "offline"), (cfg.model or "offline")
        return "offline", "heuristics"

    def _refresh_header_and_run(self, force_refresh: bool = False) -> None:
        self._analysis_started = True
        self._analysis_gen += 1
        gen = self._analysis_gen
        _mode, short = self._model_display_summary()
        try:
            self.query_one("#ai-modal-status", Static).update(
                Text(f"● Analyzing... · ◆ {short}", style="italic")
            )
        except Exception:
            pass
        self._fetch_ai_analysis(force_refresh=force_refresh, gen=gen)

    @work(thread=True)
    def _fetch_ai_analysis(self, force_heuristic: bool = False, force_refresh: bool = False, gen: int | None = None) -> None:
        eff_gen = self._analysis_gen if gen is None else gen
        cfg = None
        resolve_fn = _app_attr("resolve_ai_config", resolve_ai_config)
        assistant_cls = _app_attr("AIAssistant", AIAssistant)
        try:
            vroot = self.vault.root if self.vault else None
            if resolve_fn is not None and assistant_cls is not None:
                cfg = resolve_fn(vault_path=vroot)
                assistant = assistant_cls(cfg)
                result = assistant.analyze_note(
                    self.note,
                    self.vault,
                    force_heuristic=force_heuristic,
                    force_refresh=force_refresh,
                )
            else:
                h = LocalHeuristicAssistant()
                result = h.analyze_note(self.note, self.vault)
            _safe_call_from_thread(self, self._on_unified_analysis_success, result, eff_gen)
        except Exception as exc:
            err_msg = self._format_worker_error(cfg, exc)
            _safe_call_from_thread(self, self._on_analysis_error, err_msg, eff_gen)

    def _on_unified_analysis_success(self, result: AIAnalysisResult, gen: int | None = None) -> None:
        if gen is not None and (not getattr(self, "is_mounted", False) or gen != self._analysis_gen):
            return
        self._analysis = result
        fallback_err = (
            result.summary.raw_response.get("error")
            if (result.is_fallback and isinstance(result.summary.raw_response, dict))
            else None
        )
        self._on_analysis_success(result.summary, result.organization, fallback_error=fallback_err)
        if result.cross_vault is not None:
            self._render_cross_vault(result.cross_vault)
        _mode, short = self._model_display_summary()
        cache_tag = "● Cached" if result.from_cache else ("○ Heuristics" if result.is_fallback else "● Live LLM")
        eff = self.note.effective_confidence()
        conf_str = f"conf {eff:.2f}" if eff is not None else ""
        gov_str = (self.note.governance or "active").title()
        try:
            status_st = self.pal["accent"] if not result.is_fallback else self.pal["warn"]
            err_hint = f" ({fallback_err})" if fallback_err else ""
            self.query_one("#ai-modal-status", Static).update(
                Text(f"{cache_tag} · ◆ {short}{err_hint}  |  {gov_str} {conf_str}".strip(), style=status_st)
            )
        except Exception:
            pass

    def _on_analysis_success(self, summary: AISummary, org: AIOrganization, fallback_error: str | None = None) -> None:
        self._summary = summary
        self._org = org
        pal, _ = self._pal_and_dark()

        sum_text = Text()
        if fallback_error:
            sum_text.append(f"[Fallback to Heuristics: {fallback_error}]\n\n", style=pal["warn"])
        sum_text.append(summary.summary or "Note summary.")
        kp_text = Text()
        if summary.key_points:
            for i, pt in enumerate(summary.key_points):
                if i:
                    kp_text.append("\n")
                kp_text.append(f"• {pt}")
        else:
            kp_text.append(f"• Epistemic stance: {summary.epistemic_status}")

        try:
            self.query_one("#ai-summary-content", Static).update(sum_text)
            self.query_one("#ai-keypoints-content", Static).update(kp_text)
        except Exception:
            pass

        # Populate Tab 1 VaultSelectionList checkboxes (using Rich Text to prevent [Tag] markup stripping)
        try:
            cl = self.query_one("#ai-checklist", VaultSelectionList)
            cl.clear_options()
            self._tick_items.clear()
            options: list[Selection] = []

            if org.recommended_type and org.recommended_type != self.note.type:
                key = f"type:{org.recommended_type}"
                self._tick_items[key] = {"kind": "type", "value": org.recommended_type}
                lbl = Text.assemble(
                    ("Type  · ", f"bold {pal['primary']}"),
                    f"{org.recommended_type}  (frontmatter only; keeps ID & filename)",
                )
                options.append(Selection(lbl, key, True))

            for tag in org.recommended_tags:
                clean = tag.lstrip("#").strip()
                if clean and clean not in self.note.tags:
                    key = f"tag:{clean}"
                    self._tick_items[key] = {"kind": "tag", "value": clean}
                    lbl = Text.assemble(("Tag   · ", f"bold {pal['accent']}"), f"#{clean}")
                    options.append(Selection(lbl, key, True))

            existing_cids = {c.id for c in self.note.claims}
            for idx, c in enumerate(org.extracted_claims):
                if c.id not in existing_cids:
                    key = f"claim:{idx}:{c.id}"
                    self._tick_items[key] = {"kind": "claim", "value": c}
                    lbl = Text.assemble(("Claim · ", f"bold {pal['warn']}"), f"{c.text}")
                    options.append(Selection(lbl, key, True))

            for sl in org.suggested_links:
                if sl.target and sl.target != self.note.id and sl.target not in self.note.links:
                    key = f"link:{sl.target}"
                    self._tick_items[key] = {"kind": "link", "value": sl}
                    lbl = Text.assemble(
                        ("Link  · ", f"bold {pal['accent']}"),
                        f"→ [[{sl.target}]] ({sl.relation}, {sl.weight:.2f})",
                    )
                    options.append(Selection(lbl, key, True))

            if options:
                cl.add_options(options)
                self._checklist_populated = True
            else:
                cl.add_option(Selection(Text("Note tags, type, claims & links already up to date", style=pal["muted"]), "noop", False, disabled=True))
                self._checklist_populated = False
            self._update_apply_button_count()
        except Exception:
            pass

    def _update_apply_button_count(self) -> None:
        compact_w, _, w = self._viewport_flags()
        med_w = w < 128
        try:
            cl = self.query_one("#ai-checklist", VaultSelectionList)
            cnt = sum(1 for k in cl.selected if k in self._tick_items)
            self.query_one("#ai-org-content", Static).update(
                f"SUGGESTED UPDATES · Tick items to apply ({cnt}/{len(self._tick_items)} selected)"
            )
            if compact_w:
                lbl_apply = f"Apply [{cnt}]" if self._tick_items else "Apply"
            elif med_w:
                lbl_apply = f"Apply [{cnt}]" if self._tick_items else "Apply"
            else:
                lbl_apply = f"Apply Selected [{cnt}]" if self._tick_items else "Apply Selected"
            self.query_one("#btn-ai-apply-all", Button).label = lbl_apply
            self.query_one("#btn-ai-apply-all", Button).disabled = not bool(self._checklist_populated)
            self.query_one("#btn-ai-preview-diff", Button).disabled = not bool(self._checklist_populated)
        except Exception:
            pass
        try:
            vl = self.query_one("#ai-vault-checklist", VaultSelectionList)
            vcnt = sum(1 for k in vl.selected if k in self._vault_tick_items)
            if compact_w:
                lbl_fix = f"Fix [{vcnt}]" if self._vault_tick_items else "Fix"
            else:
                lbl_fix = f"Apply Fixes [{vcnt}]" if self._vault_tick_items else "Apply Fixes"
            self.query_one("#btn-ai-apply-links", Button).label = lbl_fix
            self.query_one("#btn-ai-apply-links", Button).disabled = not bool(self._vault_checklist_populated)
            self.query_one("#btn-ai-preview-links", Button).disabled = not bool(self._vault_checklist_populated)
        except Exception:
            pass

    def on_selection_list_selected_changed(self, _event: SelectionList.SelectedChanged) -> None:
        self._update_apply_button_count()

    def _on_analysis_error(self, err_msg: str, gen: int | None = None) -> None:
        if gen is not None and (not getattr(self, "is_mounted", False) or gen != self._analysis_gen):
            return
        _mode, short = self._model_display_summary()
        try:
            self.query_one("#ai-modal-status", Static).update(
                Text(f"● Analyze failed · ◆ {short}", style=f"bold {self.pal['error']}", no_wrap=True, overflow="ellipsis")
            )
            self.query_one("#ai-summary-content", Static).update(
                Text(
                    f"AI Workbench error:\n{err_msg}\n\nClick 'Heuristics' to run offline analysis, or 'Profile' to switch models.",
                    style=self.pal["error"],
                )
            )
            self.query_one("#ai-keypoints-content", Static).update(
                Text("• Live model analysis failed — offline Heuristics available on demand.", style=self.pal["muted"])
            )
        except Exception:
            pass

    def _on_draft_error(self, err_msg: str, gen: int | None = None) -> None:
        if gen is not None and (not getattr(self, "is_mounted", False) or gen != self._draft_gen):
            return
        self._last_draft_err = err_msg
        _mode, short = self._model_display_summary()
        try:
            self.query_one("#btn-ai-draft", Button).disabled = False
            self.query_one("#ai-modal-status", Static).update(
                Text(f"● Draft failed · ◆ {short}", style=f"bold {self.pal['error']}", no_wrap=True, overflow="ellipsis")
            )
        except Exception:
            pass
        self._render_tab2_view()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        if event.input.id == "ai-prompt-input":
            self._start_draft_from_input()

    def _start_draft_from_input(self, override_inst: str | None = None) -> None:
        try:
            inst = override_inst if override_inst is not None else self.query_one("#ai-prompt-input", Input).value.strip()
        except Exception:
            inst = ""
        if not inst:
            self.notify("Enter an edit instruction or question first.", severity="warning")
            return
        self._last_draft_err = None
        self._draft_gen += 1
        gen = self._draft_gen
        disk_text = self._read_note_disk_text()
        try:
            self.query_one("#btn-ai-draft", Button).disabled = True
            self.query_one("#ai-modal-status", Static).update(Text("Generating draft...", style=f"italic {self.pal['warn']}"))
        except Exception:
            pass
        self._run_draft_worker(inst, self._draft_mode, list(self._qa_history), gen, disk_text)

    @work(thread=True)
    def _run_draft_worker(
        self,
        instruction: str,
        mode: str,
        qa_history: list[tuple[str, str]],
        gen: int | None = None,
        base_text: str | None = None,
    ) -> None:
        eff_gen = self._draft_gen if gen is None else gen
        cfg = None
        resolve_fn = _app_attr("resolve_ai_config", resolve_ai_config)
        assistant_cls = _app_attr("AIAssistant", AIAssistant)
        try:
            vroot = self.vault.root if self.vault else None
            if resolve_fn is not None and assistant_cls is not None:
                cfg = resolve_fn(vault_path=vroot)
                assistant = assistant_cls(cfg)
                draft = assistant.draft_note_edit(
                    self.note,
                    instruction,
                    self.vault,
                    mode=mode,
                    history=qa_history if mode == "qa" else None,
                    base_text=base_text,
                )
            else:
                draft = LocalHeuristicAssistant().draft_note_edit(
                    self.note,
                    instruction,
                    self.vault,
                    mode=mode,
                    history=qa_history if mode == "qa" else None,
                    base_text=base_text,
                )
            _safe_call_from_thread(self, self._on_draft_ready, draft, eff_gen)
        except Exception as exc:
            err_msg = self._format_worker_error(cfg, exc)
            _safe_call_from_thread(self, self._on_draft_error, err_msg, eff_gen)

    def _on_draft_ready(self, draft: AINoteDraft, gen: int | None = None) -> None:
        if gen is not None and (not getattr(self, "is_mounted", False) or gen != self._draft_gen):
            return
        self._last_draft_err = None
        self._draft = draft
        if draft.mode == "edit":
            self._edit_draft = draft
        elif draft.mode == "qa" and (draft.instruction or draft.answer):
            self._qa_history.append((draft.instruction, draft.answer))
            try:
                self.query_one("#ai-prompt-input", Input).value = ""
            except Exception:
                pass
        try:
            self.query_one("#btn-ai-draft", Button).disabled = False
        except Exception:
            pass
        _mode, short = self._model_display_summary()
        kind = "Heuristics" if draft.is_fallback else "Live LLM"
        try:
            status_st = self.pal["warn"] if draft.mode == "edit" or draft.is_fallback else self.pal["accent"]
            self.query_one("#ai-modal-status", Static).update(
                Text(f"Draft ready [{kind}] · ◆ {short}", style=status_st)
            )
        except Exception:
            pass
        self._render_tab2_view()
        self._sync_tab_chrome()

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        if event.list_view.id == "ai-hist-list" and event.list_view.index is not None:
            self._show_history_index(event.list_view.index)

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.list_view.id == "ai-hist-list" and event.list_view.index is not None:
            self._show_history_index(event.list_view.index)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "btn-ai-close":
            self.dismiss(None)
        elif bid == "btn-ai-apply-tags":
            self.action_apply_tags()
        elif bid == "btn-ai-apply-all":
            self.action_apply_all()
        elif bid == "btn-ai-apply-links":
            self._apply_selected_vault_fixes()
        elif bid in ("btn-ai-preview-diff", "btn-ai-preview-links"):
            self.action_preview_diff()
        elif bid == "btn-ai-fallback":
            self.action_run_heuristic()
        elif bid in ("btn-ai-reanalyze", "btn-ai-rescan"):
            self.action_reanalyze()
        elif bid == "btn-ai-vault-refactor":
            app = self.app
            self.dismiss(None)
            app.call_later(lambda: app.action_open_refactor(initial_tab=2))
        elif bid == "btn-ai-profile":
            self.action_open_profiles()
        elif bid == "btn-ai-draft":
            self._start_draft_from_input()
        elif bid == "btn-ai-regen":
            regen_inst: str | None = None
            try:
                cur_inp = self.query_one("#ai-prompt-input", Input).value.strip()
                if not cur_inp:
                    if self._draft_mode == "qa" and self._qa_history:
                        regen_inst = self._qa_history[-1][0]
                    elif self._draft_mode == "edit" and self._edit_draft and self._edit_draft.instruction:
                        regen_inst = self._edit_draft.instruction
            except Exception:
                pass
            self._start_draft_from_input(override_inst=regen_inst)
        elif bid == "btn-ai-approve":
            self._approve_and_save_draft()
        elif bid == "btn-ai-discard":
            self._discard_draft()
        elif bid == "btn-ai-open-editor":
            self._open_draft_in_editor()
        elif bid == "btn-ai-rollback":
            self._rollback_selected_revision()
        elif bid == "btn-ai-edit-rev":
            self._open_selected_revision_in_editor()
        elif bid == "btn-ai-open-trash":
            self.action_open_recycle_bin()

    def action_open_profiles(self) -> None:
        def _after_profile(changed: bool | None) -> None:
            if changed:
                clear_fn = _app_attr("clear_analysis_cache", clear_analysis_cache)
                if callable(clear_fn):
                    clear_fn()
                try:
                    for footer in self.app.query("VaultFooter"):
                        if hasattr(footer, "refresh_ai_badge"):
                            footer.refresh_ai_badge()
                except Exception:
                    pass
                if self.active_tab == 1:
                    self._refresh_header_and_run(force_refresh=True)
                else:
                    _mode, short = self._model_display_summary()
                    try:
                        self.query_one("#ai-modal-status", Static).update(
                            Text(f"Ready · ◆ {short}", style=self.pal["muted"])
                        )
                    except Exception:
                        pass

        self.app.push_screen(AIProfileModal(vault=self.vault), _after_profile)

    def action_open_recycle_bin(self) -> None:
        def _after_trash(changed: bool | None) -> None:
            self._apply_responsive_labels()
            if changed:
                self._refresh_vault_views()

        self.app.push_screen(RecycleBinModal(vault=self.vault), _after_trash)

    def action_reanalyze(self) -> None:
        clear_fn = _app_attr("clear_analysis_cache", clear_analysis_cache)
        if clear_fn is not None:
            clear_fn(self.note.id)
        self._refresh_header_and_run(force_refresh=True)

    def action_run_heuristic(self) -> None:
        self._analysis_gen += 1
        gen = self._analysis_gen
        try:
            self.query_one("#ai-modal-status", Static).update(Text("Running local heuristics...", style=f"italic {self.pal['warn']}"))
        except Exception:
            pass
        self._fetch_ai_analysis(force_heuristic=True, force_refresh=True, gen=gen)

    def action_apply_tags(self) -> None:
        if not self._org or not self._org.recommended_tags:
            self.notify("No tags recommended to apply", severity="warning")
            return
        snapshot_note(self.vault, self.note, reason="pre_ai_tags")
        self.note.tags.update(self._org.recommended_tags)
        self._save_note_to_disk()
        self.notify(f"Applied tags: #{' #'.join(self._org.recommended_tags)}")
        self.dismiss(None)

    def _clone_note(self) -> Note:
        return Note(
            id=self.note.id,
            title=self.note.title,
            body=self.note.body,
            tags=set(self.note.tags),
            links={k: Link(v.target, v.relation, v.weight) for k, v in self.note.links.items()},
            folder=self.note.folder,
            mtime=self.note.mtime,
            type=self.note.type,
            confidence=self.note.confidence,
            valence=self.note.valence,
            half_life=self.note.half_life,
            governance=self.note.governance,
            commit=self.note.commit,
            claims=[Claim(c.id, c.text, c.status, c.confidence, c.source) for c in self.note.claims],
            file=self.note.file,
            pinned=self.note.pinned,
            created=self.note.created,
            created_explicit=self.note.created_explicit,
        )

    @staticmethod
    def _rewrite_base_text_frontmatter_fixes(
        base_text: str | None,
        fixes: list[tuple[str, str]],
    ) -> str | None:
        if not base_text or not fixes or _split_frontmatter_and_body is None or _rewrite_frontmatter_links is None:
            return base_text
        text_lf = base_text.replace("\r\n", "\n")
        open_f, fm_body, close_f, body_lf = _split_frontmatter_and_body(text_lf)
        if open_f is None:
            return base_text
        changed = False
        for old_t, new_t in fixes:
            fm_body, cnt = _rewrite_frontmatter_links(
                fm_body, old_t, new_t, preserve_folder_prefix=False
            )
            if cnt:
                changed = True
        return f"{open_f}{fm_body}{close_f}{body_lf}" if changed else base_text

    def _apply_tick_payloads_to_note(
        self,
        target: Note,
        keys: list[str],
        store: dict[str, dict[str, Any]],
    ) -> list[tuple[str, str]]:
        existing_cids = {c.id for c in target.claims}
        applied_fixes: list[tuple[str, str]] = []
        for key in keys:
            payload = store.get(key)
            if not payload:
                continue
            kind = payload["kind"]
            if kind == "type":
                # Update frontmatter type only — keep note ID and filename immutable
                target.type = str(payload["value"])
            elif kind == "tag":
                target.tags.add(str(payload["value"]))
            elif kind == "claim":
                c = payload["value"]
                if c.id not in existing_cids:
                    target.claims.append(Claim(c.id, c.text, c.status, c.confidence, c.source))
                    existing_cids.add(c.id)
            elif kind == "link":
                sl = payload["value"] if "value" in payload else payload["link"]
                if sl.target != target.id and sl.target not in target.links:
                    target.links[sl.target] = Link(sl.target, sl.relation, sl.weight)
            elif kind == "fix":
                old_t = str(payload["old"])
                new_t = str(payload["new"])
                applied_fixes.append((old_t, new_t))
                if _rewrite_body_wikilinks is not None:
                    target.body, _ = _rewrite_body_wikilinks(
                        target.body, old_t, new_t, preserve_folder_prefix=False
                    )
                else:
                    target.body = re.sub(
                        rf"\[\[{re.escape(old_t)}([#|][^\]]+)?\]\]",
                        rf"[[{new_t}\1]]",
                        target.body,
                        flags=re.IGNORECASE,
                    )
                if old_t in target.links:
                    old_link = target.links.pop(old_t)
                    target.links.setdefault(new_t, Link(new_t, old_link.relation, old_link.weight))
        return applied_fixes

    def action_preview_diff(self) -> None:
        clone = self._clone_note()
        applied_fixes: list[tuple[str, str]] = []
        if self.active_tab == 3:
            if not self._vault_checklist_populated:
                self.notify("No cross-vault fixes ready to preview", severity="warning")
                return
            vl = self.query_one("#ai-vault-checklist", VaultSelectionList)
            keys = list(vl.selected)
            applied_fixes = self._apply_tick_payloads_to_note(clone, keys, self._vault_tick_items)
            rationale = "Previewing ticked Cross-Vault link repairs before saving."
        else:
            if getattr(self, "is_mounted", False) and not self._checklist_populated:
                self.notify("No pending updates to preview", severity="warning")
                return
            if not self._org:
                self.notify("No analysis ready to preview", severity="warning")
                return
            if self._checklist_populated:
                try:
                    cl = self.query_one("#ai-checklist", VaultSelectionList)
                    applied_fixes = self._apply_tick_payloads_to_note(clone, list(cl.selected), self._tick_items)
                except Exception:
                    pass
            else:
                if self._org.recommended_type and self._org.recommended_type != "note":
                    clone.type = self._org.recommended_type
                clone.tags.update(self._org.recommended_tags)
                existing_cids = {c.id for c in clone.claims}
                for c in self._org.extracted_claims:
                    if c.id not in existing_cids:
                        clone.claims.append(c)
            rationale = "Previewing ticked Workbench updates before saving."

        eff_base = self._rewrite_base_text_frontmatter_fixes(self._read_note_disk_text(), applied_fixes)
        proposed_md = render_note_markdown(clone, base_text=eff_base)
        self._edit_draft = AINoteDraft(
            note_id=self.note.id,
            mode="edit",
            instruction="Workbench Ticked Updates",
            answer="",
            proposed_markdown=proposed_md,
            rationale=rationale,
            is_fallback=True,
        )
        self._draft = self._edit_draft
        self.active_tab = 2
        self._set_draft_mode("edit")
        self._sync_tab_chrome()

    def action_apply_all(self) -> None:
        # Handle Tab 3 shortcut 'a' cleanly when invoked from Cross-Vault
        if getattr(self, "active_tab", 1) == 3:
            self._apply_selected_vault_fixes()
            return

        if getattr(self, "is_mounted", False) and not self._checklist_populated:
            self.notify("No pending updates to apply", severity="warning")
            return

        if getattr(self, "is_mounted", False) and self._checklist_populated:
            cl = self.query_one("#ai-checklist", VaultSelectionList)
            keys = [k for k in cl.selected if k in self._tick_items]
            if not keys:
                self.notify("No items ticked to apply", severity="warning")
                return
            snapshot_note(self.vault, self.note, reason="pre_ai_apply")
            self._apply_tick_payloads_to_note(self.note, keys, self._tick_items)
            self._save_note_to_disk()
            self.notify(f"Applied {len(keys)} selected update(s) (snapshot saved in History)")
            self.dismiss(None)
            return

        if not self._org:
            self.notify("No analysis ready to apply", severity="warning")
            return
        snapshot_note(self.vault, self.note, reason="pre_ai_apply")
        if self._org.recommended_type and self._org.recommended_type != "note":
            self.note.type = self._org.recommended_type
        if self._org.recommended_tags:
            self.note.tags.update(self._org.recommended_tags)
        if self._org.extracted_claims:
            existing_cids = {c.id for c in self.note.claims}
            for c in self._org.extracted_claims:
                if c.id not in existing_cids:
                    self.note.claims.append(c)
        for sl in getattr(self._org, "suggested_links", []) or []:
            if sl.target and sl.target != self.note.id and sl.target not in self.note.links:
                self.note.links[sl.target] = Link(sl.target, sl.relation, sl.weight)
        self._save_note_to_disk()
        self.notify("Applied typology, tags, claims, and links to note")
        self.dismiss(None)

    def _apply_selected_vault_fixes(self) -> None:
        if not self._vault_checklist_populated:
            self.notify("No vault fixes available", severity="warning")
            return
        vl = self.query_one("#ai-vault-checklist", VaultSelectionList)
        keys = [k for k in vl.selected if k in self._vault_tick_items]
        if not keys:
            self.notify("No fixes ticked to apply", severity="warning")
            return
        snapshot_note(self.vault, self.note, reason="pre_cross_vault_fix")
        applied_fixes = self._apply_tick_payloads_to_note(self.note, keys, self._vault_tick_items)
        eff_base = self._rewrite_base_text_frontmatter_fixes(self._read_note_disk_text(), applied_fixes)
        self._save_note_to_disk(raw_markdown=render_note_markdown(self.note, base_text=eff_base))
        self.notify(f"Applied {len(keys)} cross-vault update(s)")
        self.dismiss(None)

    def _approve_and_save_draft(self) -> None:
        if not self._draft or self._draft.mode != "edit" or not self._draft.proposed_markdown:
            self.notify("No pending edit draft to approve", severity="warning")
            return
        orig_id = self.note.id
        proposed = self._draft.proposed_markdown
        if _enforce_frontmatter_id is not None:
            proposed = _enforce_frontmatter_id(proposed, orig_id, fallback_note=self.note)
        snapshot_note(self.vault, self.note, reason="pre_ai_edit")
        parsed = parse_note_content(
            proposed,
            orig_id,
            file_rel=self.note.file,
            mtime=time.time(),
            existing=None,
            created=float(self.note.created or 0.0),
        )
        parsed.id = orig_id
        parsed.folder = self.note.folder
        if not parsed.governance and self.note.governance:
            parsed.governance = self.note.governance
        if not parsed.commit and self.note.commit:
            parsed.commit = self.note.commit
        self.note = parsed
        self._save_note_to_disk(raw_markdown=proposed)
        self._edit_draft = None
        self._draft = None
        self.notify(f"Approved & saved AI edit to “{self.note.id}” (snapshot kept in History)")
        self.dismiss(None)

    def _discard_draft(self) -> None:
        self._last_draft_err = None
        if self._draft_mode == "qa":
            self._qa_history.clear()
            if self._draft and self._draft.mode == "qa":
                self._draft = None
            self._render_tab2_view()
            self._sync_tab_chrome()
            self.notify("Q&A conversation cleared")
            return
        self._edit_draft = None
        self._draft = None
        self._render_tab2_view()
        self._sync_tab_chrome()
        self.notify("Draft discarded — saved note unchanged")

    def _open_draft_in_editor(self) -> None:
        if not self._draft or not self._draft.proposed_markdown:
            return
        proposed = self._draft.proposed_markdown
        try:
            app = self.app
            self.dismiss(None)
            if hasattr(app, "open_note_editor_with_draft"):
                app.call_later(
                    lambda: app.open_note_editor_with_draft(self.note, proposed, label="AI Draft")
                )
        except Exception:
            pass

    def _rollback_selected_revision(self) -> None:
        if not self._selected_rev_id:
            return
        target_rev = self._selected_rev_id
        try:
            restored = rollback_note_revision(self.vault, self.note, target_rev)
            self.note = restored
            self._draft = None
            self._edit_draft = None
            self._refresh_vault_views()
            self._render_instant_local_panels()
            self._apply_responsive_labels()
            self.notify(f"Rolled back “{self.note.id}” to {target_rev} (prior state backed up)")
        except Exception as exc:
            self.notify(f"Rollback failed: {exc}", severity="error")

    def _open_selected_revision_in_editor(self) -> None:
        rec = next((r for r in self._revisions if r.rev_id == self._selected_rev_id), None)
        if not rec:
            return
        rev_id = rec.rev_id
        rev_content = rec.content
        try:
            app = self.app
            self.dismiss(None)
            if hasattr(app, "open_note_editor_with_draft"):
                app.call_later(
                    lambda: app.open_note_editor_with_draft(self.note, rev_content, label=f"Revision {rev_id}")
                )
        except Exception:
            pass

    def _refresh_vault_views(self) -> None:
        if not self.vault:
            return
        try:
            app = self.app
            if hasattr(app, "_sync_scan_mtime"):
                app._sync_scan_mtime()
            if hasattr(app, "query_one"):
                app.query_one(GraphView).set_vault(self.vault)
            if hasattr(app, "_rebuild_all"):
                app._rebuild_all()
            if hasattr(app, "_show_note") and getattr(app, "current", None) == self.note.id:
                app._show_note(self.note)
        except Exception:
            pass

    def _save_note_to_disk(self, raw_markdown: str | None = None) -> None:
        text = (
            raw_markdown
            if raw_markdown is not None
            else render_note_markdown(self.note, base_text=self._read_note_disk_text())
        )
        p = Path(self.note.file) if self.note.file else None
        if p and not p.is_absolute() and self.vault and self.vault.root:
            p = self.vault.root / p
        if p and p.exists():
            try:
                _atomic_write_text(p, text)
                self.note.mtime = p.stat().st_mtime
            except OSError as err:
                self.notify(f"Failed to write note: {err}", severity="error")
        if self.vault:
            self.vault.update_note(self.note)
            self._refresh_vault_views()


class InsertTableModal(ModalScreen[str | None]):
    """Compact popup dialog for inserting a GFM Markdown table of custom dimensions."""

    ALLOW_SELECT = False
    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
    ]

    @property
    def pal(self) -> dict[str, str]:
        app = getattr(self, "_app", None)
        if app is not None and hasattr(app, "pal"):
            return app.pal
        try:
            return self.app.pal
        except Exception:
            return PALETTES[True]

    def compose(self) -> ComposeResult:
        with Vertical(id="insert-table-dialog"):
            yield Static("Insert Markdown Table", id="tbl-modal-title")
            with Horizontal(id="tbl-inputs-row"):
                with Vertical(classes="modal-half-col"):
                    yield Static("Rows (2–20)", classes="modal-label")
                    yield Input(value="3", placeholder="3", id="tbl-rows")
                with Vertical(classes="modal-half-col"):
                    yield Static("Columns (1–12)", classes="modal-label")
                    yield Input(value="3", placeholder="3", id="tbl-cols")
            yield Static("", id="tbl-preview")
            with Horizontal(id="tbl-buttons"):
                yield Button("Cancel", id="btn-tbl-cancel")
                yield Button("Insert Table", variant="primary", id="btn-tbl-insert")

    def on_key(self, event: events.Key) -> None:
        _handle_spatial_nav_key(self, event)

    def on_mount(self) -> None:
        self._update_preview()
        try:
            self.query_one("#tbl-rows", Input).focus()
        except Exception:
            pass

    def _parse_dims(self) -> tuple[int | None, int | None, str | None]:
        raw_r = self.query_one("#tbl-rows", Input).value.strip()
        raw_c = self.query_one("#tbl-cols", Input).value.strip()
        try:
            r = int(raw_r)
            c = int(raw_c)
        except ValueError:
            return None, None, "Enter whole numbers for Rows (2–20) and Columns (1–12)."
        if not (2 <= r <= 20):
            return None, None, "Rows must be between 2 and 20 (includes header row)."
        if not (1 <= c <= 12):
            return None, None, "Columns must be between 1 and 12."
        return r, c, None

    def _update_preview(self) -> None:
        pal = self.pal
        try:
            prev = self.query_one("#tbl-preview", Static)
        except Exception:
            return
        r, c, err = self._parse_dims()
        if err or r is None or c is None:
            prev.update(Text(err or "Invalid dimensions", style=pal["warn"]))
            return
        sample = build_markdown_table(r, c).splitlines()
        hdr_line = sample[0] if sample else ""
        data_rows = r - 1
        out = Text()
        out.append(f"{r} rows ({data_rows} data) × {c} cols\n", style=f"bold {pal['accent']}")
        out.append(truncate_cells(hdr_line, 44), style=pal["muted"])
        prev.update(out)

    def on_input_changed(self, event: Input.Changed) -> None:
        self._update_preview()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        self._submit()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-tbl-cancel":
            self.action_cancel()
        elif event.button.id == "btn-tbl-insert":
            self._submit()

    def _submit(self) -> None:
        r, c, err = self._parse_dims()
        if err or r is None or c is None:
            self.notify(err or "Invalid table dimensions", severity="warning")
            return
        self.dismiss(build_markdown_table(r, c))

    def action_cancel(self) -> None:
        self.dismiss(None)


_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".bmp")


class InsertLinkModal(ModalScreen[str | None]):
    """Popup dialog for inserting OKF wikilinks [[id]] or Markdown links/images [text](url)."""

    ALLOW_SELECT = False
    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
    ]

    def __init__(self, vault: Vault | None, initial_text: str = "") -> None:
        super().__init__()
        self.vault = vault
        self._initial_text = initial_text
        self._mode: str = "wiki"
        self._img_user_override: bool = False

    @property
    def pal(self) -> dict[str, str]:
        app = getattr(self, "_app", None)
        if app is not None and hasattr(app, "pal"):
            return app.pal
        try:
            return self.app.pal
        except Exception:
            return PALETTES[True]

    def compose(self) -> ComposeResult:
        note_options: list[tuple[str, str]] = []
        if self.vault and self.vault.notes:
            for nid in sorted(self.vault.notes):
                n = self.vault.notes[nid]
                label = f"{nid} — {truncate_cells(n.title, 32)}"
                note_options.append((label, nid))
        with Vertical(id="insert-link-dialog"):
            yield Static("Insert Link / Image", id="link-modal-title")
            with Horizontal(id="link-mode-bar"):
                yield _ActionChip(
                    "Note Link [[...]]",
                    id="btn-link-mode-wiki",
                    classes="ai-mode-pill -active",
                    on_activate=lambda: self._set_mode("wiki"),
                )
                yield _ActionChip(
                    "URL / File / Image",
                    id="btn-link-mode-url",
                    classes="ai-mode-pill",
                    on_activate=lambda: self._set_mode("url"),
                )
            with VaultVerticalScroll(id="link-modal-scroll"):
                with Vertical(id="link-pane-wiki"):
                    yield Static("Target Note (Vault)", classes="modal-label")
                    yield VaultSelect[str](
                        note_options,
                        prompt="Select note from vault...",
                        allow_blank=True,
                        id="link-wiki-select",
                    )
                    yield Static("Target Note ID", classes="modal-label")
                    yield Input(placeholder="e.g. con_graph_theory", id="link-wiki-target")
                    with Horizontal(id="link-wiki-meta-row"):
                        with Vertical(classes="modal-half-col"):
                            yield Static("Relation", classes="modal-label")
                            yield Input(value="related", placeholder="supports / extends / related", id="link-wiki-rel")
                        with Vertical(classes="modal-half-col"):
                            yield Static("Weight (0.0–1.0)", classes="modal-label")
                            yield Input(value="1.00", placeholder="0.80", id="link-wiki-weight")
                    yield Static("Alias (optional)", classes="modal-label")
                    yield Input(value=self._initial_text, placeholder="Display label", id="link-wiki-alias")

                url_pane = Vertical(id="link-pane-url")
                url_pane.display = False
                assets = list_vault_assets(self.vault)
                with url_pane:
                    if assets:
                        yield Static("Vault File / Image (optional)", classes="modal-label")
                        yield VaultSelect[str](
                            [(truncate_cells(p, 52), p) for p in assets],
                            prompt="Select file from vault...",
                            allow_blank=True,
                            id="link-url-select",
                        )
                    else:
                        yield Static(
                            "Tip: place images/PDFs in assets/ to pick them here",
                            id="link-url-asset-hint",
                            classes="ai-mini-hint",
                        )
                    with Horizontal(id="link-url-inputs-row"):
                        with Vertical(classes="modal-half-col"):
                            yield Static("Display Text / Alt", classes="modal-label")
                            yield Input(value=self._initial_text, placeholder="Link text or image alt", id="link-url-text")
                        with Vertical(classes="modal-half-col"):
                            yield Static("URL or Vault Path", classes="modal-label")
                            yield Input(placeholder="https://... or assets/diagram.png", id="link-url-href")
                    yield VaultCheckbox(Text("Insert as Image  ![alt](path)"), id="link-url-image")
            yield Static("", id="link-preview")
            with Horizontal(id="link-buttons"):
                yield Button("Cancel", id="btn-link-cancel")
                yield Button("Insert Link", variant="primary", id="btn-link-insert")

    def on_key(self, event: events.Key) -> None:
        _handle_spatial_nav_key(self, event)

    def on_mount(self) -> None:
        self._update_preview()
        try:
            self.query_one("#link-wiki-target", Input).focus()
        except Exception:
            pass

    def _set_mode(self, mode: str) -> None:
        self._mode = "url" if mode == "url" else "wiki"
        try:
            is_wiki = self._mode == "wiki"
            self.query_one("#link-pane-wiki").display = is_wiki
            self.query_one("#link-pane-url").display = not is_wiki
            self.query_one("#btn-link-mode-wiki").set_class(is_wiki, "-active")
            self.query_one("#btn-link-mode-url").set_class(not is_wiki, "-active")
            self._update_preview()
            focus_id = "#link-wiki-target" if is_wiki else "#link-url-href"
            self.query_one(focus_id, Input).focus()
        except Exception:
            pass

    def _selected_wiki_id(self) -> str:
        raw_input = self.query_one("#link-wiki-target", Input).value.strip()
        if raw_input:
            return raw_input
        try:
            sel = self.query_one("#link-wiki-select", Select)
            if not sel.is_blank() and sel.value is not None and sel.value != Select.NULL:
                return str(sel.value).strip()
        except Exception:
            pass
        return ""

    def _build_output(self) -> tuple[str | None, str | None]:
        if self._mode == "wiki":
            tgt = self._selected_wiki_id()
            if not tgt:
                return None, "Select a target note or enter a Note ID."
            rel = self.query_one("#link-wiki-rel", Input).value.strip()
            wt_raw = self.query_one("#link-wiki-weight", Input).value.strip()
            wt: float | None = None
            if wt_raw:
                try:
                    wt = float(wt_raw)
                except ValueError:
                    return None, "Weight must be a number between 0.0 and 1.0."
                if not (0.0 <= wt <= 1.0):
                    return None, "Weight must be between 0.0 and 1.0."
            alias = self.query_one("#link-wiki-alias", Input).value.strip()
            return format_okf_wikilink(tgt, alias=alias, relation=rel, weight=wt), None
        href = self.query_one("#link-url-href", Input).value.strip()
        if not href:
            return None, "Enter a URL or vault-relative file path."
        label = self.query_one("#link-url-text", Input).value.strip()
        as_img = bool(self.query_one("#link-url-image", Checkbox).value)
        return format_markdown_link(label, href, as_image=as_img), None

    def _update_preview(self) -> None:
        pal = self.pal
        try:
            prev = self.query_one("#link-preview", Static)
        except Exception:
            return
        res, err = self._build_output()
        if err or res is None:
            prev.update(Text(f"Preview: {err or 'incomplete'}", style=pal["warn"], no_wrap=True, overflow="ellipsis"))
        else:
            prev.update(
                Text.assemble(
                    ("Preview: ", pal["muted"]),
                    (truncate_cells(res, 50), f"bold {pal['accent']}"),
                )
            )

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "link-wiki-select":
            if not event.select.is_blank() and event.value is not None and event.value != Select.NULL:
                try:
                    self.query_one("#link-wiki-target", Input).value = str(event.value)
                except Exception:
                    pass
            self._update_preview()
        elif event.select.id == "link-url-select":
            if not event.select.is_blank() and event.value is not None and event.value != Select.NULL:
                picked = str(event.value)
                self._img_user_override = False
                try:
                    self.query_one("#link-url-href", Input).value = picked
                    txt_inp = self.query_one("#link-url-text", Input)
                    if not txt_inp.value.strip():
                        txt_inp.value = Path(picked).stem
                    clean = picked.split("#", 1)[0].split("?", 1)[0].lower()
                    cb = self.query_one("#link-url-image", Checkbox)
                    with cb.prevent(Checkbox.Changed):
                        cb.value = clean.endswith(_IMAGE_EXTS)
                except Exception:
                    pass
            self._update_preview()

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "link-url-href" and not self._img_user_override:
            clean = event.value.strip().split("#", 1)[0].split("?", 1)[0].lower()
            is_img = clean.endswith(_IMAGE_EXTS)
            try:
                cb = self.query_one("#link-url-image", Checkbox)
                with cb.prevent(Checkbox.Changed):
                    cb.value = is_img
            except Exception:
                pass
        self._update_preview()

    def on_checkbox_changed(self, event: Checkbox.Changed) -> None:
        if event.checkbox.id == "link-url-image":
            self._img_user_override = True
            self._update_preview()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        self._submit()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-link-cancel":
            self.action_cancel()
        elif event.button.id == "btn-link-insert":
            self._submit()

    def _submit(self) -> None:
        res, err = self._build_output()
        if err or res is None:
            self.notify(err or "Please complete the required fields.", severity="warning")
            return
        self.dismiss(res)

    def action_cancel(self) -> None:
        self.dismiss(None)


class InsertClaimModal(ModalScreen[str | None]):
    """Popup dialog for authoring a structured OKF inline claim bullet."""

    ALLOW_SELECT = False
    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
    ]

    def __init__(
        self,
        suggested_id: str = "c1",
        initial_statement: str = "",
        source_options: list[tuple[str, str]] | None = None,
    ) -> None:
        super().__init__()
        self._suggested_id = suggested_id or "c1"
        self._initial_statement = initial_statement
        del source_options

    @property
    def pal(self) -> dict[str, str]:
        app = getattr(self, "_app", None)
        if app is not None and hasattr(app, "pal"):
            return app.pal
        try:
            return self.app.pal
        except Exception:
            return PALETTES[True]

    def compose(self) -> ComposeResult:
        with Vertical(id="insert-claim-dialog"):
            yield Static("Insert OKF Semantic Claim", id="claim-modal-title")
            with VaultVerticalScroll(id="claim-modal-scroll"):
                with Horizontal(id="claim-top-row"):
                    with Vertical(classes="modal-half-col"):
                        yield Static("Claim ID", classes="modal-label")
                        yield Input(value=self._suggested_id, placeholder="c1", id="claim-id")
                    with Vertical(classes="modal-half-col"):
                        yield Static("Status", classes="modal-label")
                        yield VaultSelect[str](
                            [(st, st) for st in _VALID_CLAIM_STATUSES],
                            value="active",
                            allow_blank=False,
                            id="claim-status",
                        )
                yield Static("Statement", classes="modal-label")
                yield Input(
                    value=self._initial_statement,
                    placeholder="Concise, verifiable atomic claim statement...",
                    id="claim-statement",
                )
                with Horizontal(id="claim-meta-row"):
                    with Vertical(classes="modal-half-col"):
                        yield Static("Confidence (0.0–1.0)", classes="modal-label")
                        yield Input(value="0.85", placeholder="0.85", id="claim-conf")
                    with Vertical(classes="modal-half-col"):
                        yield Static("Source (optional)", classes="modal-label")
                        yield Input(placeholder="e.g. ep_source_id", id="claim-source")
            yield Static("", id="claim-preview")
            with Horizontal(id="claim-buttons"):
                yield Button("Cancel", id="btn-claim-cancel")
                yield Button("Insert Claim", variant="primary", id="btn-claim-insert")

    def on_key(self, event: events.Key) -> None:
        _handle_spatial_nav_key(self, event)

    def on_mount(self) -> None:
        self._update_preview()
        try:
            self.query_one("#claim-statement", Input).focus()
        except Exception:
            pass

    def _build_output(self) -> tuple[str | None, str | None]:
        cid = self.query_one("#claim-id", Input).value.strip() or self._suggested_id
        stmt = self.query_one("#claim-statement", Input).value.strip()
        if not stmt:
            return None, "Enter a claim statement."
        conf_raw = self.query_one("#claim-conf", Input).value.strip() or "0.85"
        try:
            conf = float(conf_raw)
        except ValueError:
            return None, "Confidence must be a number between 0.0 and 1.0."
        if not (0.0 <= conf <= 1.0):
            return None, "Confidence must be between 0.0 and 1.0."
        sel = self.query_one("#claim-status", Select)
        st = (
            str(sel.value).strip()
            if (not sel.is_blank() and sel.value is not None and sel.value != Select.NULL)
            else "active"
        )
        src = self.query_one("#claim-source", Input).value.strip()
        return format_okf_claim_line(cid, stmt, status=st, confidence=conf, source=src), None

    def _update_preview(self) -> None:
        pal = self.pal
        try:
            prev = self.query_one("#claim-preview", Static)
        except Exception:
            return
        res, err = self._build_output()
        if err or res is None:
            prev.update(Text(f"Preview: {err or 'enter statement'}", style=pal["warn"], no_wrap=True, overflow="ellipsis"))
        else:
            prev.update(
                Text.assemble(
                    ("Preview: ", pal["muted"]),
                    (truncate_cells(res, 50), f"bold {pal['accent']}"),
                )
            )

    def on_input_changed(self, event: Input.Changed) -> None:
        self._update_preview()

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "claim-status":
            self._update_preview()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        self._submit()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-claim-cancel":
            self.action_cancel()
        elif event.button.id == "btn-claim-insert":
            self._submit()

    def _submit(self) -> None:
        res, err = self._build_output()
        if err or res is None:
            self.notify(err or "Complete the claim statement.", severity="warning")
            try:
                if "Confidence" in (err or ""):
                    self.query_one("#claim-conf", Input).focus()
                else:
                    self.query_one("#claim-statement", Input).focus()
            except Exception:
                pass
            return
        self.dismiss(res)

    def action_cancel(self) -> None:
        self.dismiss(None)


class DayActivityModal(ModalScreen[str | None]):
    """Popup listing all notes modified on a selected calendar date."""

    ALLOW_SELECT = False
    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
    ]

    def __init__(self, target_date: date, items: list[DayActivityItem], vault: Vault | None = None) -> None:
        super().__init__()
        self._target_date = target_date
        self._items = list(items)
        self.vault = vault

    @property
    def pal(self) -> dict[str, str]:
        app = getattr(self, "_app", None)
        if app is not None and hasattr(app, "pal"):
            return app.pal
        try:
            return self.app.pal
        except Exception:
            return PALETTES[True]

    def compose(self) -> ComposeResult:
        n = len(self._items)
        hdr = f"Activity · {self._target_date.isoformat()} ({n} note{'s' if n != 1 else ''})"
        with Vertical(id="day-activity-dialog"):
            yield Static(Text(hdr), id="day-activity-title")
            yield VaultOptionList(id="day-activity-list")
            with Horizontal(id="day-activity-buttons"):
                yield Button("Close", id="btn-day-close")
                yield Button("Open Note", variant="primary", id="btn-day-open")

    def on_key(self, event: events.Key) -> None:
        _handle_spatial_nav_key(self, event)

    def on_mount(self) -> None:
        pal = self.pal
        ol = self.query_one("#day-activity-list", OptionList)
        ol.clear_options()
        first_valid: int | None = None
        for idx, item in enumerate(self._items):
            note_obj = self.vault.notes.get(item.note_id) if self.vault else None
            glyph = TYPES.get(note_obj.type, TYPES["note"])[1] if note_obj else "·"
            meta_suffix = f"  {item.time_hhmm} · {item.reason}"
            if not item.exists_in_vault:
                meta_suffix += " [deleted]"
            # Budget total cell width (~52 cells inside 80x24 modal list) so items never wrap lines.
            rem_meta = max(12, 52 - 3 - display_width(meta_suffix))
            id_disp = truncate_cells(item.note_id, min(20, rem_meta))
            rem_title = rem_meta - display_width(id_disp) - 2
            row = Text(no_wrap=True, overflow="ellipsis")
            row.append(f" {glyph} ", pal["primary"] if item.exists_in_vault else pal["muted"])
            row.append(id_disp, pal["accent"] if item.exists_in_vault else pal["muted"])
            if item.title and item.title != item.note_id and rem_title >= 6:
                row.append(f"  {truncate_cells(item.title, rem_title)}", pal["fg"] if item.exists_in_vault else pal["muted"])
            row.append(meta_suffix, pal["muted"])
            opt_id = item.note_id if item.exists_in_vault else f"_deleted_{idx}_{item.note_id}"
            ol.add_option(Option(row, id=opt_id, disabled=not item.exists_in_vault))
            if item.exists_in_vault and first_valid is None:
                first_valid = idx

        try:
            open_btn = self.query_one("#btn-day-open", Button)
            open_btn.disabled = first_valid is None
        except Exception:
            pass
        if first_valid is not None:
            ol.highlighted = first_valid
            ol.focus()
        else:
            try:
                self.query_one("#btn-day-close", Button).focus()
            except Exception:
                pass

    def _open_selected(self) -> None:
        ol = self.query_one("#day-activity-list", OptionList)
        if ol.option_count <= 0 or ol.highlighted is None:
            return
        opt = ol.get_option_at_index(ol.highlighted)
        if opt.id and not str(opt.id).startswith("_deleted_") and not opt.disabled:
            self.dismiss(str(opt.id))

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        if event.option_id and not str(event.option_id).startswith("_deleted_"):
            self.dismiss(str(event.option_id))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-day-close":
            self.action_cancel()
        elif event.button.id == "btn-day-open":
            self._open_selected()

    def action_cancel(self) -> None:
        self.dismiss(None)

