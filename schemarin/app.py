#!python3.12
"""app.py — Vault: TUI knowledge base แบบ Obsidian + OKF metadata"""
from __future__ import annotations

import calendar
import functools
import json
import math
try:
    from schemarin.monkey_patches import (
        VaultCheckbox, VaultDataTable, VaultOptionList, VaultSelect, VaultSelectionList, VaultTree, VaultVerticalScroll,
    )
except ImportError:
    from monkey_patches import (
        VaultCheckbox, VaultDataTable, VaultOptionList, VaultSelect, VaultSelectionList, VaultTree, VaultVerticalScroll,
    )
import os
import random
import re
import shlex
import subprocess
import sys
import time
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
import urllib.error
from urllib.parse import unquote
import webbrowser

from rich.cells import cell_len
from rich.console import Group, RenderableType
from rich.style import Style
from rich.table import Table
from rich.text import Text
from textual import events, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.command import DiscoveryHit, Hit, Hits, Provider
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.reactive import reactive
from textual.screen import ModalScreen, Screen
from textual.theme import Theme
from textual.widget import Widget
from textual.widgets import (
    Button, Checkbox, ContentSwitcher, DataTable, Footer, Input, Label, ListItem, ListView,
    Markdown, OptionList, Select, SelectionList, Static, TextArea, Tree,
)
from textual.widgets._footer import FooterKey
from textual.widgets.option_list import Option
from textual.widgets.selection_list import Selection
from textual.widgets.text_area import Selection as TextSelection

try:
    from schemarin.graph import BRAILLE, BRAILLE_CHARS, PALETTES, GraphView
    from schemarin.history import (
        DayActivityItem, RevisionRecord, TrashItem, _atomic_write_text, _mem_trash_store, collect_vault_daily_activity,
        compute_activity_streak, compute_unified_diff, empty_trash, ensure_baseline_revision,
        get_earliest_revision_timestamp, list_revisions, list_trash, move_note_to_trash,
        purge_trash_item, restore_trash_item, rollback_note_revision, snapshot_note, trash_count,
    )
    from schemarin.model import (
        BUILT_IN_SANDBOX_IDS, STAGING, TAG, TYPES, VAULT_TEMPLATES, WIKILINK, Claim, Link, Note, Vault,
        VaultProfile, create_vault_from_template, delete_vault_profile, demo_vault, dump_note_markdown,
        ensure_diary_vault, ensure_guide_vault, export_html, export_mermaid, export_svg, group_meta,
        load_vault, load_vault_profiles_store, migrate_vault_frontmatter, normalize_nfc, parse_note_content,
        render_note_markdown, reset_guide_vault, reset_sandbox_vault, save_vault_profiles_store,
        set_active_vault_profile, slugify_vault_id, split_markdown_code_segments, upsert_vault_profile,
    )
    from schemarin.text_utils import (
        display_width, pad_cells, truncate_cells, truncate_rich_text, wrap_multilingual_text,
    )
except ImportError:
    from graph import BRAILLE, BRAILLE_CHARS, PALETTES, GraphView
    from history import (
        DayActivityItem, RevisionRecord, TrashItem, _atomic_write_text, _mem_trash_store, collect_vault_daily_activity,
        compute_activity_streak, compute_unified_diff, empty_trash, ensure_baseline_revision,
        get_earliest_revision_timestamp, list_revisions, list_trash, move_note_to_trash,
        purge_trash_item, restore_trash_item, rollback_note_revision, snapshot_note, trash_count,
    )
    from model import (
        BUILT_IN_SANDBOX_IDS, STAGING, TAG, TYPES, VAULT_TEMPLATES, WIKILINK, Claim, Link, Note, Vault,
        VaultProfile, create_vault_from_template, delete_vault_profile, demo_vault, dump_note_markdown,
        ensure_diary_vault, ensure_guide_vault, export_html, export_mermaid, export_svg, group_meta,
        load_vault, load_vault_profiles_store, migrate_vault_frontmatter, normalize_nfc, parse_note_content,
        render_note_markdown, reset_guide_vault, reset_sandbox_vault, save_vault_profiles_store,
        set_active_vault_profile, slugify_vault_id, split_markdown_code_segments, upsert_vault_profile,
    )
    from text_utils import (
        display_width, pad_cells, truncate_cells, truncate_rich_text, wrap_multilingual_text,
    )

try:
    from schemarin.ai import (
        AIAnalysisResult, AIAssistant, AIConfig, AINoteDraft, AIOrganization, AIProfile, AISummary,
        CrossVaultAudit, LocalHeuristicAssistant, PROVIDER_PRESETS, REASONING_EFFORT_OPTIONS,
        _enforce_frontmatter_id, _extract_http_error_detail, _resolve_provider_env_key, clear_analysis_cache,
        compute_local_cross_vault_audit, delete_profile, describe_ai_mode, fetch_provider_models,
        format_model_display_name, load_profiles_store, mask_api_key, normalize_reasoning_effort,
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
            format_model_display_name, load_profiles_store, mask_api_key, normalize_reasoning_effort,
            resolve_active_profile_info, resolve_ai_config, set_active_profile, slugify_profile_id,
            test_ai_connection, upsert_profile,
        )
    except ImportError:
        AIAnalysisResult = None
        AIAssistant = None
        AINoteDraft = None
        AIProfile = None
        CrossVaultAudit = None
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
        format_model_display_name = None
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
        execute_refactor_plan,
        has_refactor_undo,
        list_broken_link_targets,
        plan_redirect_broken_link,
        plan_rename_note_id,
        undo_last_refactor,
    )
except ImportError:
    try:
        from refactor import (
            RefactorPlan,
            execute_refactor_plan,
            has_refactor_undo,
            list_broken_link_targets,
            plan_redirect_broken_link,
            plan_rename_note_id,
            undo_last_refactor,
        )
    except ImportError:
        RefactorPlan = None
        execute_refactor_plan = None
        has_refactor_undo = None
        list_broken_link_targets = None
        plan_redirect_broken_link = None
        plan_rename_note_id = None
        undo_last_refactor = None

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

VAULT_DARK = Theme(
    name="vault-dark", dark=True,
    primary="#8B9CFF", secondary="#7A8194", accent="#7CE0C3",
    foreground="#E6E8EE", background="#0F1115", surface="#161921", panel="#252A35",
    error="#F07178", success="#7CE0C3", warning="#E5C07B",
)
VAULT_LIGHT = Theme(
    name="vault-light", dark=False,
    primary="#4F5BD5", secondary="#7A7D85", accent="#0E9F7E",
    foreground="#1C1D21", background="#FAFAF9", surface="#FFFFFF", panel="#E5E5E3",
    error="#D64550", success="#0E9F7E", warning="#B7791F",
)

PAGES = [("home", "Home"), ("notes", "Notes"), ("graph", "Graph"), ("tags", "Index")]
INDEX_TABS = [("tags", "Tags"), ("types", "Types"), ("relations", "Relations"), ("sources", "Sources (ep_)")]


def _make_pulse_palette(c_bright: tuple[int, int, int], c_dim: tuple[int, int, int], steps: int = 16) -> tuple[str, ...]:
    cols = []
    for i in range(steps):
        t = (1.0 + math.cos(2.0 * math.pi * i / steps)) / 2.0
        r = round(c_dim[0] + (c_bright[0] - c_dim[0]) * t)
        g = round(c_dim[1] + (c_bright[1] - c_dim[1]) * t)
        b = round(c_dim[2] + (c_bright[2] - c_dim[2]) * t)
        cols.append(f"#{r:02X}{g:02X}{b:02X}")
    return tuple(cols)


PULSE_PALETTES = {
    True: _make_pulse_palette((124, 224, 195), (37, 58, 56), 16),     # dark: #7CE0C3 ↔ #253A38
    False: _make_pulse_palette((14, 159, 126), (198, 223, 217), 16),  # light: #0E9F7E ↔ #C6DFD9
}

# Option A — Monochrome Mint heatmap progression: gray -> deep mint -> mid mint -> bright bold mint
ACTIVITY_HEATMAP_COLORS: dict[bool, tuple[str, str, str, str]] = {
    True: ("#7A8194", "#3B8A7A", "#63C5AC", "bold #A6F7E2"),
    False: ("#7A7D85", "#4D9E8A", "#128267", "bold #066650"),
}

_GUI_EDITOR_NAMES = frozenset({
    "code", "code.cmd", "code.exe", "code-insiders", "code-insiders.cmd",
    "cursor", "cursor.cmd", "cursor.exe", "windsurf", "windsurf.cmd",
    "subl", "subl.exe", "sublime_text", "sublime_text.exe",
    "notepad", "notepad.exe", "notepad++", "notepad++.exe",
    "zed", "obsidian", "typora", "gvim", "atom",
})


def _is_gui_editor_cmd(argv: list[str]) -> bool:
    """Return True when `argv` launches a GUI editor without waiting (`--wait`/`-w`)."""
    if not argv:
        return False
    args_low = {a.lower() for a in argv[1:]}
    if "--wait" in args_low or "-w" in args_low:
        return False
    exe_name = Path(argv[0]).name.lower()
    exe_stem = Path(argv[0]).stem.lower()
    return exe_name in _GUI_EDITOR_NAMES or exe_stem in _GUI_EDITOR_NAMES


def _launch_detached_external(target: Path | list[str]) -> None:
    """Launch an OS file association or GUI editor isolated from Schemarin's console/stderr."""
    if os.name == "nt":
        flags = (
            getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )
        cmd = ["explorer.exe", str(target)] if isinstance(target, Path) else list(target)
        subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            creationflags=flags,
        )
        return
    if sys.platform == "darwin":
        cmd = ["open", str(target)] if isinstance(target, Path) else list(target)
    else:
        cmd = ["xdg-open", str(target)] if isinstance(target, Path) else list(target)
    subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        start_new_session=True,
    )


# ══ Spatial Focus & Widgets & Modals ═══════════════════════════════════════════

try:
    from schemarin.modals import (
        AIAssistantModal,
        AIProfileModal,
        ConfirmActionModal,
        DayActivityModal,
        HelpModal,
        InsertClaimModal,
        InsertLinkModal,
        InsertTableModal,
        NewNoteModal,
        RecycleBinModal,
        RefactorModal,
        SemanticSearchModal,
        SettingsModal,
        VaultProfileModal,
        _ActionChip,
        _focused_chip_text,
        _format_diff_renderable,
        _handle_spatial_nav_key,
        _is_widget_effectively_visible,
        _move_focus_2d,
        apply_heading_prefix,
        build_markdown_table,
        find_text_matches,
        format_markdown_link,
        format_okf_claim_line,
        format_okf_wikilink,
        list_vault_assets,
        next_claim_id_from_text,
        toggle_inline_wrap,
    )
except ImportError:
    from modals import (
        AIAssistantModal,
        AIProfileModal,
        ConfirmActionModal,
        DayActivityModal,
        HelpModal,
        InsertClaimModal,
        InsertLinkModal,
        InsertTableModal,
        NewNoteModal,
        RecycleBinModal,
        RefactorModal,
        SemanticSearchModal,
        SettingsModal,
        VaultProfileModal,
        _ActionChip,
        _focused_chip_text,
        _format_diff_renderable,
        _handle_spatial_nav_key,
        _is_widget_effectively_visible,
        _move_focus_2d,
        apply_heading_prefix,
        build_markdown_table,
        find_text_matches,
        format_markdown_link,
        format_okf_claim_line,
        format_okf_wikilink,
        list_vault_assets,
        next_claim_id_from_text,
        toggle_inline_wrap,
    )


def _upsert_frontmatter_field(text: str, key: str, value: str) -> str:
    """Update or insert a scalar YAML key strictly inside frontmatter, preserving LF/CRLF."""
    eol = "\r\n" if "\r\n" in text else "\n"
    m = re.match(r"^(---[ \t]*\r?\n)([\s\S]*?)(\r?\n---[ \t]*(?:\r?\n|\Z))", text)
    if not m:
        body_sep = "" if (not text or text.startswith(("\n", "\r\n"))) else eol
        return f"---{eol}{key}: {value}{eol}---{eol}{body_sep}{text}"
    open_f, fm, close_f, rest = m.group(1), m.group(2), m.group(3), text[m.end():]
    key_re = re.compile(rf"(?m)^{re.escape(key)}:[ \t]*[^\r\n]*")
    if key_re.search(fm):
        fm = key_re.sub(f"{key}: {value}", fm, count=1)
    else:
        fm = f"{fm}{eol}{key}: {value}" if fm else f"{key}: {value}"
    return f"{open_f}{fm}{close_f}{rest}"


_PROVISIONAL_CLAIM_STATUSES = ("pending", "staging", "draft", "candidate")


def _rewrite_claim_statuses_in_text(
    text: str,
    target_status: str = "active",
    status_map: dict[str, str] | None = None,
    from_statuses: tuple[str, ...] = _PROVISIONAL_CLAIM_STATUSES,
) -> str:
    """Update YAML frontmatter `claims:` and inline body CLAIM_LINE status tokens."""
    line_re = re.compile(
        r"^([ \t]*[-*•][ \t]*\[(\w+)\][ \t]*.+?[ \t]*\()([^)\n]*)(\)[ \t]*)$",
        re.M,
    )

    def _repl(m: re.Match[str]) -> str:
        prefix, cid, parens_inner, suffix = m.group(1), m.group(2), m.group(3), m.group(4)
        desired = status_map.get(cid) if status_map is not None else target_status
        if not desired:
            return m.group(0)
        parts = [p.strip() for p in parens_inner.split(",")]
        replaced = False
        new_parts: list[str] = []
        for part in parts:
            if not replaced and ":" not in part and part:
                try:
                    float(part.split()[0])
                    is_num = True
                except (ValueError, IndexError):
                    is_num = False
                if not is_num:
                    if status_map is not None or part.lower() in from_statuses:
                        new_parts.append(desired)
                        replaced = True
                        continue
            new_parts.append(part)
        if not replaced:
            return m.group(0)
        return f"{prefix}{', '.join(new_parts)}{suffix}"

    fm_prefix = ""
    body_part = text
    m_fm = re.match(r"^(---[ \t]*\r?\n)([\s\S]*?)(^---[ \t]*(?:\r?\n|\Z))", text, re.M)
    if m_fm:
        fm_open, fm_body, fm_close = m_fm.group(1), m_fm.group(2), m_fm.group(3)
        body_part = text[m_fm.end():]
        fm_lines: list[str] = []
        in_claims = False
        cur_cid = ""
        for raw_ln in fm_body.splitlines(keepends=True):
            eol = "\r\n" if raw_ln.endswith("\r\n") else ("\n" if raw_ln.endswith("\n") else "")
            ln = raw_ln[:-len(eol)] if eol else raw_ln
            if re.match(r"^claims:[ \t]*(?:\[.*\])?[ \t]*$", ln):
                in_claims = True
                cur_cid = ""
                if "[" in ln and "status:" in ln:
                    def _flow_repl(sm: re.Match[str]) -> str:
                        old_st = sm.group(2)
                        if status_map is not None:
                            return sm.group(0)
                        if old_st.lower() in from_statuses:
                            return f"{sm.group(1)}{target_status}"
                        return sm.group(0)
                    ln = re.sub(r"(\bstatus:[ \t]*)([A-Za-z0-9_-]+)", _flow_repl, ln)
                fm_lines.append(ln + eol)
                continue
            if in_claims and ln.strip() and not ln[:1].isspace() and re.match(r"^[A-Za-z0-9_-]+:", ln):
                in_claims = False
                cur_cid = ""
            if in_claims:
                m_id = re.match(r"^[ \t]*-?[ \t]*id:[ \t]*['\"]?([A-Za-z0-9_-]+)['\"]?", ln)
                if m_id:
                    cur_cid = m_id.group(1)
                m_st = re.match(r"^([ \t]*-?[ \t]*status:[ \t]*)([A-Za-z0-9_-]+)(.*)$", ln)
                if m_st:
                    old_st = m_st.group(2)
                    desired = status_map.get(cur_cid) if (status_map is not None and cur_cid) else (
                        next(iter(status_map.values()), None) if (status_map is not None and len(status_map) == 1) else target_status
                    )
                    if desired and (status_map is not None or old_st.lower() in from_statuses):
                        ln = f"{m_st.group(1)}{desired}{m_st.group(3)}"
            fm_lines.append(ln + eol)
        fm_prefix = f"{fm_open}{''.join(fm_lines)}{fm_close}"

    rewritten_body = line_re.sub(_repl, body_part)
    return f"{fm_prefix}{rewritten_body}"


class LocalGraphView(Widget):
    ALLOW_SELECT = False
    current_note = reactive("")

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._top_neighbors: list[str] = []

    def render(self) -> Text:
        w = max(self.size.width, 24)
        h = max(self.size.height, 6)
        radar_h = max(min(h - 2, 5), 4)
        sub_w, sub_h = w * 2, radar_h * 4
        cx, cy = sub_w // 2, sub_h // 2

        app = getattr(self, "app", None)
        if not app or not self.current_note or self.current_note not in app.vault.notes:
            pal = app.pal if app else PALETTES[True]
            return Text("\n  (no note selected)", style=Style(color=pal["muted"]))

        pal = app.pal
        note = app.vault.notes[self.current_note]
        nb = list(app.vault.neighbors.get(note.id, []))
        if not nb:
            out = Text(justify="center")
            out.append(f"\n◆ {note.id}\n", style=f"bold {pal['accent']}")
            out.append("0 connections", style=pal["muted"])
            return out

        N = min(len(nb), 8)
        self._top_neighbors = sorted(nb, key=lambda n: -app.vault.weight(note.id, n))[:N]

        bits = [[0] * w for _ in range(radar_h)]
        rx = max(cx - 8, 4)
        ry = max(cy - 2, 3)

        for i, nid in enumerate(self._top_neighbors):
            ang = 2 * math.pi * i / N - math.pi / 2
            nx = int(cx + rx * math.cos(ang))
            ny = int(cy + ry * math.sin(ang))
            steps = max(abs(nx - cx), abs(ny - cy), 1)
            for s in range(steps + 1):
                px = int(cx + (nx - cx) * s / steps)
                py = int(cy + (ny - cy) * s / steps)
                if 0 <= px < sub_w and 0 <= py < sub_h:
                    bits[py >> 2][px >> 1] |= BRAILLE[py & 3][px & 1]
            if 0 <= nx < sub_w and 0 <= ny < sub_h:
                bits[ny >> 2][nx >> 1] |= BRAILLE[ny & 3][nx & 1]

        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                px, py = cx + dx, cy + dy
                if 0 <= px < sub_w and 0 <= py < sub_h:
                    bits[py >> 2][px >> 1] |= BRAILLE[py & 3][px & 1]

        out = Text()
        for r in range(radar_h):
            row_chars = "".join(BRAILLE_CHARS[bits[r][c]] for c in range(w))
            out.append(row_chars, style=pal["primary"])
            out.append("\n")

        top4 = self._top_neighbors[:4]
        for idx in range(0, len(top4), 2):
            n1 = top4[idx]
            t1 = app.vault.notes[n1].title if n1 in app.vault.notes else n1
            out.append(f" {idx+1}:", pal["accent"])
            out.append(pad_cells(t1, 12) + " ", pal["fg"])
            if idx + 1 < len(top4):
                n2 = top4[idx + 1]
                t2 = app.vault.notes[n2].title if n2 in app.vault.notes else n2
                out.append(f" {idx+2}:", pal["accent"])
                out.append(truncate_cells(t2, 12), pal["fg"])
            out.append("\n")
        return out

    def on_click(self, event: events.Click) -> None:
        if not self._top_neighbors or not hasattr(self, "app"):
            return
        w = max(self.size.width, 24)
        h = max(self.size.height, 6)
        radar_h = max(min(h - 2, 5), 4)
        sub_w, sub_h = w * 2, radar_h * 4
        cx, cy = sub_w // 2, sub_h // 2
        px, py = event.x * 2, event.y * 4
        dx, dy = px - cx, py - cy
        dist2 = dx * dx + dy * dy
        if dist2 < 12:
            return
        ang = (math.atan2(dy, dx) + math.pi / 2) % (2 * math.pi)
        idx = round(ang * len(self._top_neighbors) / (2 * math.pi)) % len(self._top_neighbors)
        target = self._top_neighbors[idx]
        self.app.open_note(target)


class IndexTable(VaultDataTable):
    BINDINGS = [
        Binding("enter", "select_cursor", "Open/Filter", key_display="⏎"),
    ]


class AIProfileBadge(Static, can_focus=True):
    """Focusable footer badge displaying the active AI model and runtime mode."""

    BINDINGS = [
        Binding("enter", "activate", "Open AI Profiles", show=False),
        Binding("space", "activate", "Open AI Profiles", show=False),
    ]

    def on_mount(self) -> None:
        self.tooltip = None

    def render(self) -> RenderableType:
        content = super().render()
        if self.has_focus:
            return _focused_chip_text(self, content)
        return content

    def on_focus(self, event: events.Focus) -> None:
        self.refresh()

    def on_blur(self, event: events.Blur) -> None:
        self.refresh()

    def action_activate(self) -> None:
        handler = getattr(self.app, "action_open_ai_profiles", None)
        if callable(handler):
            handler()

    def on_click(self, event: events.Click) -> None:
        event.stop()
        self.action_activate()


class PipelineBar(Static, can_focus=True):
    """Focusable Governance Pipeline supporting stacked vertical (desktop/half) & 1-line horizontal (compact) modes."""

    STAGES = ("staging", "candidate", "confirmed")
    BINDINGS = [
        Binding("enter", "activate", "Open Pipeline Stage", show=False),
        Binding("space", "activate", "Open Pipeline Stage", show=False),
    ]

    def __init__(self, **kwargs: Any) -> None:
        super().__init__("", **kwargs)
        self.selected_stage: str = "staging"
        self.orientation: str = "vertical"
        self._stage_spans: list[tuple[int, int, str]] = []
        self._stage_rows: list[tuple[int, int, int, str]] = []
        self._hover_stage: str | None = None

    def action_activate(self) -> None:
        handler = getattr(self.app, "action_open_pipeline_stage", None)
        if callable(handler):
            handler(self.selected_stage)

    def _refresh_stage_visual(self, focused: bool | None = None) -> None:
        updater = getattr(self.app, "_refresh_home_pipeline", None)
        if callable(updater):
            updater(focused=focused)

    def _stage_at(self, x: int, y: int) -> str | None:
        for row_y, x0, x1, st in self._stage_rows:
            if row_y == y and x0 <= x < x1:
                return st
        if y == 0:
            for x0, x1, st in self._stage_spans:
                if x0 <= x < x1:
                    return st
        return None

    def on_focus(self, event: events.Focus) -> None:
        self._refresh_stage_visual(True)

    def on_blur(self, event: events.Blur) -> None:
        self._hover_stage = None
        self._refresh_stage_visual(False)

    def on_mouse_move(self, event: events.MouseMove) -> None:
        hovered = self._stage_at(event.x, event.y)
        if hovered != self._hover_stage:
            self._hover_stage = hovered
            self._refresh_stage_visual()

    def on_leave(self, event: events.Leave) -> None:
        if self._hover_stage is not None:
            self._hover_stage = None
            self._refresh_stage_visual()

    def on_key(self, event: events.Key) -> None:
        mover = getattr(self.app, "_move_focus_2d", None)
        idx = self.STAGES.index(self.selected_stage) if self.selected_stage in self.STAGES else 0
        step_prev, step_next = ("up", "down") if self.orientation == "vertical" else ("left", "right")
        if event.key == step_prev:
            if idx > 0:
                self.selected_stage = self.STAGES[idx - 1]
                self._refresh_stage_visual()
                event.stop()
                event.prevent_default()
                return
            if callable(mover) and mover(event.key, from_widget=self):
                event.stop()
                event.prevent_default()
                return
        elif event.key == step_next:
            if idx < len(self.STAGES) - 1:
                self.selected_stage = self.STAGES[idx + 1]
                self._refresh_stage_visual()
                event.stop()
                event.prevent_default()
                return
            if callable(mover) and mover(event.key, from_widget=self):
                event.stop()
                event.prevent_default()
                return
        elif event.key in ("left", "right", "up", "down"):
            if callable(mover) and mover(event.key, from_widget=self):
                event.stop()
                event.prevent_default()
                return


class ActivityCalendar(Static, can_focus=True):
    """Interactive monthly heatmap calendar for browsing note edits by date."""

    BINDINGS = [
        Binding("enter", "activate", "Open Day Notes", show=False),
        Binding("space", "activate", "Open Day Notes", show=False),
    ]

    _CAL_OBJ = calendar.Calendar(firstweekday=0)

    def __init__(self, **kwargs: Any) -> None:
        today = date.today()
        super().__init__("", **kwargs)
        self.view_year: int = today.year
        self.view_month: int = today.month
        self.selected_day: date = today
        self.activity: dict[date, list[DayActivityItem]] = {}
        self._cell_hitboxes: dict[tuple[int, int], date] = {}

    def month_label(self) -> str:
        return date(self.view_year, self.view_month, 1).strftime("%b %Y")

    def is_current_month(self, today: date | None = None) -> bool:
        ref = today or date.today()
        return (self.view_year, self.view_month) >= (ref.year, ref.month)

    def _notify_day_changed(self) -> None:
        refresher = getattr(self.app, "_refresh_home_day", None)
        if callable(refresher):
            refresher()

    def set_activity(self, activity: dict[date, list[DayActivityItem]], today: date | None = None) -> None:
        self.activity = activity or {}
        ref = today or date.today()
        if (self.view_year, self.view_month) > (ref.year, ref.month):
            self.view_year, self.view_month = ref.year, ref.month
        if self.selected_day.year != self.view_year or self.selected_day.month != self.view_month:
            if (self.view_year, self.view_month) == (ref.year, ref.month):
                self.selected_day = ref
            else:
                self.selected_day = date(self.view_year, self.view_month, 1)
        self.refresh()
        self._notify_day_changed()

    def step_month(self, delta: int, today: date | None = None) -> None:
        ref = today or date.today()
        idx = self.view_year * 12 + (self.view_month - 1) + int(delta)
        max_idx = ref.year * 12 + (ref.month - 1)
        idx = min(idx, max_idx)
        ny, nm0 = divmod(idx, 12)
        nm = nm0 + 1
        if ny < 1970:
            return
        self.view_year, self.view_month = ny, nm
        if (ny, nm) == (ref.year, ref.month):
            self.selected_day = ref
        else:
            month_active = [d for d in self.activity if d.year == ny and d.month == nm and self.activity[d]]
            self.selected_day = max(month_active) if month_active else date(ny, nm, 1)
        self.refresh()
        self._notify_day_changed()

    def on_focus(self, event: events.Focus) -> None:
        self.refresh()

    def on_blur(self, event: events.Blur) -> None:
        self.refresh()

    def action_activate(self) -> None:
        handler = getattr(self.app, "action_open_day_activity", None)
        if callable(handler):
            handler(self.selected_day)

    def on_click(self, event: events.Click) -> None:
        col = event.x // 3
        hit = self._cell_hitboxes.get((event.y, col))
        self.focus()
        if hit is not None:
            self.selected_day = hit
            self.refresh()
            self._notify_day_changed()
            self.action_activate()
        event.stop()

    def on_key(self, event: events.Key) -> None:
        mover = getattr(self.app, "_move_focus_2d", None)
        if event.key == "left":
            prev_d = self.selected_day - timedelta(days=1)
            if self.selected_day.weekday() == 0 or prev_d.month != self.view_month:
                if callable(mover) and mover("left", from_widget=self):
                    event.stop()
                    event.prevent_default()
                return
            self.selected_day = prev_d
            self.refresh()
            self._notify_day_changed()
            event.stop()
            event.prevent_default()
        elif event.key == "right":
            next_d = self.selected_day + timedelta(days=1)
            if self.selected_day.weekday() == 6 or next_d.month != self.view_month:
                if callable(mover) and mover("right", from_widget=self):
                    event.stop()
                    event.prevent_default()
                return
            self.selected_day = next_d
            self.refresh()
            self._notify_day_changed()
            event.stop()
            event.prevent_default()
        elif event.key == "up":
            prev_w = self.selected_day - timedelta(days=7)
            if prev_w.month != self.view_month:
                if callable(mover) and mover("up", from_widget=self):
                    event.stop()
                    event.prevent_default()
                return
            self.selected_day = prev_w
            self.refresh()
            self._notify_day_changed()
            event.stop()
            event.prevent_default()
        elif event.key == "down":
            next_w = self.selected_day + timedelta(days=7)
            if next_w.month != self.view_month:
                if callable(mover) and mover("down", from_widget=self):
                    event.stop()
                    event.prevent_default()
                return
            self.selected_day = next_w
            self.refresh()
            self._notify_day_changed()
            event.stop()
            event.prevent_default()

    def render(self) -> Text:
        app = getattr(self, "_app", None) or getattr(self, "app", None)
        pal = getattr(app, "pal", PALETTES[True])
        is_dark = bool(getattr(getattr(app, "current_theme", None), "dark", True))
        c0, c1, c2, c4 = ACTIVITY_HEATMAP_COLORS[is_dark]
        today = date.today()
        focused = bool(self.has_focus)
        weeks = self._CAL_OBJ.monthdatescalendar(self.view_year, self.view_month)
        hitboxes: dict[tuple[int, int], date] = {}

        out = Text(no_wrap=True)
        out.append("Mo Tu We Th Fr Sa Su", style=pal["muted"])
        out.append("\n")

        for w_idx, week in enumerate(weeks):
            row_y = 1 + w_idx
            for c_idx, d in enumerate(week):
                if d.month != self.view_month:
                    out.append(" · ", style=pal["edge"])
                    continue
                hitboxes[(row_y, c_idx)] = d
                cnt = len(self.activity.get(d, ()))
                if cnt <= 0:
                    st = c0
                elif cnt == 1:
                    st = c1
                elif cnt <= 3:
                    st = c2
                else:
                    st = c4
                if d == today:
                    st = f"underline {st}"
                is_sel = focused and d == self.selected_day
                if is_sel:
                    out.append(f"{d.day:2d}", style=f"bold {pal['accent']} on {pal['view']}")
                    out.append(" ")
                else:
                    out.append(f"{d.day:2d} ", style=st)
            out.append("\n")

        self._cell_hitboxes = hitboxes
        avail_w = max(int(getattr(self.size, "width", 26) or 26), 21)
        sel_cnt = len(self.activity.get(self.selected_day, ()))
        if sel_cnt > 0:
            suffix = ": Enter" if avail_w >= 26 else ""
            sel_msg = f"{self.selected_day.strftime('%b %d')} · {sel_cnt} note{'s' if sel_cnt != 1 else ''}{suffix}"
            out.append(truncate_cells(sel_msg, avail_w), style=pal["fg"] if focused else pal["accent"])
        else:
            sel_msg = f"{self.selected_day.strftime('%b %d')} · no edits"
            out.append(truncate_cells(sel_msg, avail_w), style=pal["muted"])
        out.append("\n")

        streak = compute_activity_streak(self.activity, today=today)
        if avail_w >= 30:
            out.append("Less ", style=pal["muted"])
            out.append("0 ", style=c0)
            out.append("1 ", style=c1)
            out.append("2 ", style=c2)
            out.append("4+ ", style=c4)
            streak_tail = f"More · {streak}d streak" if avail_w >= 35 else f"More · {streak}d"
            out.append(streak_tail, style=pal["muted"])
        else:
            out.append("0 ", style=c0)
            out.append("1 ", style=c1)
            out.append("2 ", style=c2)
            out.append("4+", style=c4)
            out.append(truncate_cells(f" · {streak}d streak", max(0, avail_w - 8)), style=pal["muted"])
        return out


class NoteBodyView(Markdown, can_focus=True):
    """Focusable Markdown body reader with Arrow Up/Down scrolling & intra-zone transition."""

    def on_key(self, event: events.Key) -> None:
        if event.key == "down":
            try:
                note_main = self.app.query_one("#note-main", VerticalScroll)
                if note_main.max_scroll_y > 0 and note_main.scroll_y < note_main.max_scroll_y - 0.5:
                    note_main.scroll_relative(y=3, animate=False)
                    event.stop()
                    event.prevent_default()
                    return
            except Exception:
                pass
            mover = getattr(self.app, "_move_focus_2d", None)
            if callable(mover) and mover("down", from_widget=self):
                event.stop()
                event.prevent_default()
        elif event.key == "up":
            try:
                note_main = self.app.query_one("#note-main", VerticalScroll)
                if note_main.max_scroll_y > 0 and note_main.scroll_y > 0.5:
                    note_main.scroll_relative(y=-3, animate=False)
                    event.stop()
                    event.prevent_default()
                    return
            except Exception:
                pass
            mover = getattr(self.app, "_move_focus_2d", None)
            if callable(mover) and mover("up", from_widget=self):
                event.stop()
                event.prevent_default()
        elif event.key in ("left", "right"):
            mover = getattr(self.app, "_move_focus_2d", None)
            if callable(mover) and mover(event.key, from_widget=self):
                event.stop()
                event.prevent_default()


class FloatingPaneToggle(Static, can_focus=True):
    """Floating top-edge HUD pill button to collapse or expand sidebars and panes."""

    BINDINGS = [
        Binding("enter", "activate", "Toggle Pane", show=False),
        Binding("space", "activate", "Toggle Pane", show=False),
    ]

    def __init__(self, label: str, target_action: str, **kwargs: Any) -> None:
        super().__init__(label, **kwargs)
        self.target_action = target_action
        self.tooltip = None

    def on_mouse_down(self, event: events.MouseDown) -> None:
        self.add_class("-pressed")

    def on_mouse_up(self, event: events.MouseUp) -> None:
        self.remove_class("-pressed")

    def on_leave(self, event: events.Leave) -> None:
        self.remove_class("-pressed")

    def action_activate(self) -> None:
        handler = getattr(self.app, f"action_{self.target_action}", None)
        if callable(handler):
            handler()

    def on_click(self, event: events.Click) -> None:
        self.remove_class("-pressed")
        event.stop()
        self.action_activate()


class VaultFooter(Footer):
    """Footer displaying focusable basic-key action chips on left and AI/Help on right."""

    DEFAULT_CSS = """
    VaultFooter {
        layout: horizontal;
        dock: bottom;
        height: 1;
        background: $background;
        overflow: hidden hidden;
    }
    #footer-left {
        width: auto;
        height: 1;
    }
    #footer-right {
        dock: right;
        width: auto;
        height: 1;
    }
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs.setdefault("show_command_palette", False)
        super().__init__(*args, **kwargs)

    def _layout_profile(self, width: int | None = None) -> tuple[int, bool, str, str]:
        w = width or self.size.width or getattr(self.app.size, "width", 120) or 120
        if w >= 112:
            return 24, False, "AI Workbench", "Help"
        if w >= 98:
            return 18, False, "AI", "Help"
        return 14, True, "AI", "Help"

    def _compute_badge_state(self, max_len: int) -> tuple[str, str, str]:
        mode = "offline"
        short_label = "no model"
        prof_name = "Auto (Env / Vault)"
        model_name = "no model"
        if resolve_active_profile_info is not None and describe_ai_mode is not None:
            try:
                vault = getattr(self.app, "vault", None)
                vroot = vault.root if vault else None
                cfg, _pid, prof_name = resolve_active_profile_info(vault_path=vroot)
                mode, short_label = describe_ai_mode(cfg, prof_name)
                model_name = cfg.model or "no model"
            except Exception:
                mode, short_label = "offline", "no model"
        if len(short_label) > max_len:
            short_label = short_label[: max(1, max_len - 1)] + "…"
        glyph = "○" if mode == "offline" else "●"
        fallback_note = " (offline heuristic fallback active)" if mode == "offline" else ""
        tooltip = (
            f"AI Mode: {mode}{fallback_note} · Profile: {prof_name} · Model: {model_name}\n"
            "Click or press Enter/Space to configure provider, models & API key"
        )
        return mode, f"{glyph} {short_label}", tooltip

    def _apply_badge_state(self, badge: AIProfileBadge, mode: str, text_str: str, tooltip: str) -> None:
        badge.set_class(mode == "cloud", "-mode-cloud")
        badge.set_class(mode == "local", "-mode-local")
        badge.set_class(mode == "offline", "-mode-offline")
        badge.update(text_str)
        badge.tooltip = None

    def _call_app(self, action_name: str) -> None:
        fn = getattr(self.app, f"action_{action_name}", None)
        if callable(fn):
            fn()

    def compose(self) -> ComposeResult:
        max_len, compact, ai_desc, help_desc = self._layout_profile()
        mode, badge_text, _tip = self._compute_badge_state(max_len)
        badge = AIProfileBadge(badge_text, id="footer-ai-badge")
        badge.add_class(f"-mode-{mode}")
        badge.tooltip = None

        with Horizontal(id="footer-left"):
            yield _ActionChip("+ New" if compact else "+ New Note", id="footer-btn-new", classes="footer-chip", on_activate=lambda: self._call_app("new_note"))
            yield _ActionChip("Reload", id="footer-btn-reload", classes="footer-chip", on_activate=lambda: self._call_app("reload"))
            yield _ActionChip("Quit", id="footer-btn-quit", classes="footer-chip", on_activate=lambda: self._call_app("quit"))

        with Horizontal(id="footer-right"):
            yield badge
            yield _ActionChip(ai_desc, id="footer-btn-ai", classes="footer-chip", on_activate=lambda: self._call_app("ai_assistant"))
            yield _ActionChip(help_desc, id="footer-btn-help", classes="footer-chip", on_activate=lambda: self._call_app("help"))
            yield _ActionChip("Settings", id="footer-btn-settings", classes="footer-chip", on_activate=lambda: self._call_app("open_settings"))

    async def recompose(self) -> None:
        self.refresh_ai_badge()

    def bindings_changed(self, screen: Screen) -> None:
        self._bindings_ready = True
        self.refresh_ai_badge()

    def refresh_ai_badge(self, width: int | None = None) -> None:
        max_len, compact, ai_desc, help_desc = self._layout_profile(width)
        mode, badge_text, badge_tip = self._compute_badge_state(max_len)
        try:
            badge = self.query_one("#footer-ai-badge", AIProfileBadge)
            self._apply_badge_state(badge, mode, badge_text, badge_tip)
        except Exception:
            pass
        try:
            new_chip = self.query_one("#footer-btn-new", _ActionChip)
            new_chip.update("+ New" if compact else "+ New Note")
        except Exception:
            pass
        try:
            ai_chip = self.query_one("#footer-btn-ai", _ActionChip)
            ai_chip.update(ai_desc)
            ai_chip.disabled = bool(getattr(self.app, "editing_note", False))
            ai_chip.set_class(ai_chip.disabled, "-disabled")
        except Exception:
            pass
        try:
            help_chip = self.query_one("#footer-btn-help", _ActionChip)
            help_chip.update(help_desc)
        except Exception:
            pass

    def on_resize(self, event: events.Resize) -> None:
        self.refresh_ai_badge(event.size.width)
        cb = getattr(self.app, "_on_viewport_resize", None)
        if callable(cb):
            app_h = int(getattr(getattr(self.app, "size", None), "height", 0) or 0) or None
            cb(event.size.width, app_h)


class GraphToolbarChip(_ActionChip):
    """Compact icon button inside the floating Synapse Graph HUD toolbar."""

    def __init__(self, renderable: Any = "", *, on_activate: Any = None, tip: str | None = None, **kwargs: Any) -> None:
        super().__init__(renderable, on_activate=on_activate, **kwargs)
        self.tooltip = tip


class VaultCommands(Provider):
    async def discover(self) -> Hits:
        app: VaultApp = self.app
        yield DiscoveryHit("Action: Switch to Home", functools.partial(app.action_page, "home"), help="Overview, stats, and search")
        yield DiscoveryHit("Action: Switch to Notes", functools.partial(app.action_page, "notes"), help="Notes reading & editing")
        yield DiscoveryHit("Action: Switch to Graph", functools.partial(app.action_page, "graph"), help="Interactive 2D graph view")
        yield DiscoveryHit("Action: Switch to Index", functools.partial(app.action_page, "tags"), help="Knowledge index (Tags/Types/Relations/Sources)")
        yield DiscoveryHit("Action: New Note", app.action_new_note, help="Create a new note")
        yield DiscoveryHit("Action: Vault Profiles & Templates", app.action_open_vault_profiles, help="Switch vaults, create from template, or Reset Sandbox")
        yield DiscoveryHit("Action: Validate Schemarin (Lint)", app.action_validate_vault, help="Lint consistency, broken links & conflicts")
        yield DiscoveryHit("Action: Export Subgraph", app.action_export_subgraph, help="Export current neighborhood to Mermaid markdown")
        yield DiscoveryHit("Action: Export Graph (SVG)", app.action_export_svg, help="Export 2D vector graph to export_graph.svg")
        yield DiscoveryHit("Action: Export Interactive Graph (HTML)", app.action_export_html, help="Export standalone interactive HTML graph")
        yield DiscoveryHit("Action: Migrate Plain Notes (OKF)", app.action_migrate_vault, help="Add OKF YAML frontmatter to plain Markdown notes")
        yield DiscoveryHit("Action: Toggle Theme", app.action_toggle_theme, help="Toggle dark / light theme")
        yield DiscoveryHit("Action: Reload Schemarin", app.action_reload, help="Reload all notes from disk")
        yield DiscoveryHit("Action: Toggle Left Sidebar", app.action_toggle_left_sidebar, help="Zen mode: hide/show file tree")
        yield DiscoveryHit("Action: Toggle Right Sidebar", app.action_toggle_right_sidebar, help="Zen mode: hide/show backlinks")
        yield DiscoveryHit("Action: Fit Graph", app.action_fit_graph, help="Auto-fit graph camera")
        yield DiscoveryHit("Action: Re-layout Graph", app.action_relayout_graph, help="Re-run force simulation")
        yield DiscoveryHit("Action: Cycle Graph Color", app.action_cycle_graph_color, help="Cycle graph coloring: type/conf/val/gov")
        yield DiscoveryHit("Action: Show Navigation Guide", app.action_help, help="Show basic-key navigation & workspace guide")
        yield DiscoveryHit("Action: AI Workbench", app.action_ai_assistant, help="AI Workbench: analyze, draft diff, cross-vault, history")
        yield DiscoveryHit("Action: Note Revision History & Rollback", app.action_open_note_history, help="Inspect revisions & rollback current note")
        yield DiscoveryHit("Action: Vault Recycle Bin", app.action_open_recycle_bin, help="Restore or purge deleted & rejected notes")
        yield DiscoveryHit("Action: Move Note to Recycle Bin", app.action_delete_note, help="Soft-delete active note to .schemarin/trash/")
        yield DiscoveryHit("Action: Configure AI Profiles", app.action_open_ai_profiles, help="Manage AI provider presets, endpoints, models & API key profiles")

        for note in sorted(app.vault.notes.values(), key=lambda n: -n.mtime)[:8]:
            yield DiscoveryHit(
                f"Note: {note.title}",
                functools.partial(app.open_note, note.id),
                help=f"{note.id} · {note.type} · #{' #'.join(sorted(note.tags)[:3])}",
            )

        yield DiscoveryHit("Action: Quit Application", app.action_quit, help="Quit Schemarin application")

    async def search(self, query: str) -> Hits:
        matcher = self.matcher(query)
        app: VaultApp = self.app

        actions = [
            ("Switch to Home", "Overview, stats, and search", functools.partial(app.action_page, "home")),
            ("Switch to Notes", "Notes reading & editing", functools.partial(app.action_page, "notes")),
            ("Switch to Graph", "Interactive 2D graph view", functools.partial(app.action_page, "graph")),
            ("Switch to Index", "Knowledge index (Tags/Types/Relations/Sources)", functools.partial(app.action_page, "tags")),
            ("New Note", "Create a new note with modal dialog", app.action_new_note),
            ("Vault Profiles & Templates", "Switch vaults, create from template, or Reset Sandbox", app.action_open_vault_profiles),
            ("Edit Note (in-app)", "Edit current note markdown", app.action_edit),
            ("External Editor", "Open current note in external editor", app.action_external_edit),
            ("Toggle Pinned", "Pin / unpin note in Home overview", app.action_toggle_pinned),
            ("Toggle Theme", "Toggle dark / light appearance", app.action_toggle_theme),
            ("Reload Schemarin", "Reload all markdown notes from workspace", app.action_reload),
            ("Validate Schemarin (Lint)", "Detect broken links, conflicts and anomalies", app.action_validate_vault),
            ("Export Subgraph", "Export local graph as Mermaid Markdown", app.action_export_subgraph),
            ("Export Graph (SVG)", "Export 2D vector graph to export_graph.svg", app.action_export_svg),
            ("Export Interactive Graph (HTML)", "Export standalone interactive HTML graph", app.action_export_html),
            ("Migrate Plain Notes (OKF)", "Add OKF YAML frontmatter to plain Markdown notes", app.action_migrate_vault),
            ("Cycle Graph Color", "Cycle graph node colors (type/conf/val/gov)", app.action_cycle_graph_color),
            ("Toggle Graph Focus", "Focus subgraph around selected node", app.action_toggle_graph_focus),
            ("Toggle Graph Minimap", "Toggle minimap overlay in graph view", app.action_toggle_graph_minimap),
            ("Fit Graph", "Auto-fit graph camera to visible nodes", app.action_fit_graph),
            ("Re-layout Graph", "Re-run Barnes-Hut force simulation", app.action_relayout_graph),
            ("Approve Staging Note", "Promote staging note to active notes", app.action_approve_staging),
            ("Reject Staging Note", "Move staging note to .schemarin/trash/", app.action_reject_staging),
            ("Undo Governance", "Revert last staging approval or rejection", app.action_undo_governance),
            ("Go Back", "Navigate back in note history", app.action_nav_back),
            ("Go Forward", "Navigate forward in note history", app.action_nav_forward),
            ("Toggle Left Sidebar", "Hide or show file tree sidebar", app.action_toggle_left_sidebar),
            ("Toggle Right Sidebar", "Hide or show backlinks sidebar", app.action_toggle_right_sidebar),
            ("Navigation Guide", "Show basic-key navigation & workspace guide", app.action_help),
            ("Settings & Theme", "Open Settings dialog (theme, AI profiles, vaults, trash)", app.action_open_settings),
            ("AI Workbench", "AI Workbench: analyze, draft diff, cross-vault, history", app.action_ai_assistant),
            ("Cross-Vault Refactor (Rename ID / Fix Links)", "Safely rename note ID or bulk redirect broken links with undo", app.action_open_refactor),
            ("Undo Last Cross-Vault Refactor", "Revert most recent batch rename/redirect transaction", app.action_undo_refactor),
            ("Semantic / Hybrid Search", "Search with opt-in embeddings & RRF ranking or sync index", app.action_open_semantic_search),
            ("Note Revision History & Rollback", "Inspect revisions & rollback current note", app.action_open_note_history),
            ("Vault Recycle Bin", "Restore or purge deleted & rejected notes", app.action_open_recycle_bin),
            ("Move Note to Recycle Bin", "Soft-delete active note to .schemarin/trash/", app.action_delete_note),
            ("AI Provider & Profiles", "Configure AI provider presets, models, endpoints & API key profiles", app.action_open_ai_profiles),
        ]

        for name, help_text, action in actions:
            score = matcher.match(f"{name} {help_text}")
            if score > 0:
                yield Hit(score, matcher.highlight(f"Action: {name}"), action, help=help_text)

        matched_ids: set[str] = set()
        for note in app.vault.notes.values():
            haystack = f"{note.title} {note.id} {' '.join(note.tags)}"
            score = matcher.match(haystack)
            if score > 0:
                matched_ids.add(note.id)
                tags_preview = f" · #{' #'.join(sorted(note.tags)[:3])}" if note.tags else ""
                help_str = f"{note.id} · {note.type}{tags_preview}"
                yield Hit(score, matcher.highlight(f"Note: {note.title}"), functools.partial(app.open_note, note.id), help=help_str)

        for hit in app.vault.search(query, limit=15):
            if hit.note.id not in matched_ids:
                note = hit.note
                snip_str = f" · “{truncate_cells(hit.snippet, 40)}”" if hit.snippet else ""
                help_str = f"{note.id} · {note.type}{snip_str}"
                yield Hit(0.5, Text(f"Note: {note.title}"), functools.partial(app.open_note, note.id), help=help_str)

        quit_score = matcher.match("Quit Application Exit Close")
        if quit_score > 0:
            yield Hit(quit_score, matcher.highlight("Action: Quit Application"), app.action_quit, help="Quit Schemarin application")


class VaultApp(App):
    ALLOW_SELECT = False
    TOOLTIP_DELAY = 0.25
    CSS_PATH = "vault.tcss"
    TITLE = "Schemarin"

    COMMANDS = {VaultCommands}

    BINDINGS = [
        Binding("escape", "unfocus", "Unfocus", show=False),
    ]

    page = reactive("home")
    editing_note = reactive(False)
    previewing_note = reactive(False)
    index_tab = reactive("tags")

    def __init__(self, vault: Vault, git_autocommit: bool = False) -> None:
        super().__init__()
        self.vault = vault
        self.git_autocommit = git_autocommit
        self.current: str | None = None
        self._gov_undo_stack: list[dict] = []
        self._nav_history: list[str] = []
        self._nav_index: int = -1
        self._is_navigating_history: bool = False
        self._edit_start_mtime: float | None = None
        self._pulse_step: int = 0
        self._active_vault_profile_id: str | None = None
        self._user_toggled_right_sidebar: bool = False
        self._last_zone_focus: dict[str, Widget] = {}
        self._last_scan_mtime: float = 0.0
        self._last_scan_count: int = 0
        self._auto_reload_started: bool = False
        self._heading_picker_open: bool = False
        self._editor_last_selection: tuple[tuple[int, int], tuple[int, int]] | None = None
        self._editor_saved_cursor: tuple[int, int] = (0, 0)
        self._editor_saved_scroll_y: float = 0.0
        self._edit_initial_text: str = ""
        self._last_dirty_flag: bool = False
        self._find_bar_open: bool = False
        self._find_case_sensitive: bool = False
        self._find_matches: list[tuple[tuple[int, int], tuple[int, int]]] = []
        self._find_index: int = -1
        self._last_viewport_w: int = 0
        self._last_viewport_h: int = 0
        self._home_last_right_col_id: str = "home-pinned"

    # ── compose ──────────────────────────────────────────────────────────────
    def compose(self) -> ComposeResult:
        with Horizontal(id="topbar"):
            yield Static(id="brand")
            yield _ActionChip("▾ Vault", id="topbar-vault", on_activate=self.action_open_vault_profiles)
            with Horizontal(id="topbar-tabs"):
                for key, label in PAGES:
                    yield _ActionChip(
                        label,
                        id=f"tab-{key}",
                        classes="topbar-tab" + (" -active" if key == "home" else ""),
                        on_activate=lambda k=key: self.action_page(k),
                    )
            yield _ActionChip(id="topbar-trash", on_activate=self.action_open_recycle_bin)

        with ContentSwitcher(initial="home"):
            with VaultVerticalScroll(id="home"):
                with Horizontal(id="home-body"):
                    with Vertical(id="home-shell"):
                        yield Static(id="greeting")
                        yield Input(placeholder="⌕  Search or open a note…", id="home-search")
                        yield VaultOptionList(id="home-search-results")
                        with Horizontal(id="home-status"):
                            with Vertical(classes="col"):
                                yield Static("Governance pipeline", classes="section", id="sec-pipeline")
                                yield PipelineBar(id="home-pipeline")
                            with Vertical(classes="col col-last"):
                                yield Static("Needs attention", classes="section", id="sec-attention")
                                yield VaultOptionList(id="home-attention")
                        with Horizontal(id="home-cols"):
                            with Vertical(classes="col"):
                                yield Static("Recent", classes="section", id="sec-recent")
                                yield VaultOptionList(id="recent")
                            with Vertical(classes="col col-last"):
                                yield Static("Pinned", classes="section", id="sec-pinned")
                                yield VaultOptionList(id="home-pinned")
                    with Vertical(id="home-rail"):
                        with Vertical(classes="rail-block", id="home-stats-block"):
                            yield Static("Stats", classes="section", id="sec-stats-home")
                            yield Static(id="stats")
                        with Vertical(classes="rail-block", id="home-activity-block"):
                            with Horizontal(id="home-activity-header"):
                                yield Static("Activity", id="sec-activity")
                                btn_cprev = _ActionChip("◂", id="btn-cal-prev", classes="action-chip cal-nav-chip", on_activate=lambda: self.action_step_calendar(-1))
                                btn_cprev.tooltip = "Previous month"
                                yield btn_cprev
                                yield Static("", id="home-activity-month")
                                btn_cnext = _ActionChip("▸", id="btn-cal-next", classes="action-chip cal-nav-chip", on_activate=lambda: self.action_step_calendar(1))
                                btn_cnext.tooltip = "Next month"
                                yield btn_cnext
                            yield ActivityCalendar(id="home-activity")
                        with Vertical(classes="rail-block", id="home-day-block"):
                            yield Static("", classes="section", id="sec-home-day")
                            yield VaultOptionList(id="home-day")

            with Horizontal(id="notes"):
                yield VaultTree("Schemarin", id="file-tree")
                with VaultVerticalScroll(id="note-main"):
                    with Horizontal(id="note-actions-bar"):
                        yield _ActionChip("◂", id="btn-note-back", classes="action-chip", on_activate=self.action_nav_back)
                        yield _ActionChip("▸", id="btn-note-forward", classes="action-chip", on_activate=self.action_nav_forward)
                        yield _ActionChip("+ New", id="btn-note-new", classes="action-chip", on_activate=self.action_new_note)
                        yield _ActionChip("Edit", id="btn-note-edit", classes="action-chip", on_activate=self.action_edit)
                        yield _ActionChip("Ext", id="btn-note-ext-edit", classes="action-chip", on_activate=self.action_external_edit)
                        yield _ActionChip("Pin", id="btn-note-pin", classes="action-chip", on_activate=self.action_toggle_pinned)
                        yield _ActionChip("AI", id="btn-note-ai", classes="action-chip", on_activate=self.action_ai_assistant)
                        yield _ActionChip("Hist", id="btn-note-history", classes="action-chip", on_activate=self.action_open_note_history)
                        yield _ActionChip("Del", id="btn-note-delete", classes="action-chip -danger", on_activate=self.action_delete_note)
                    sbar = Horizontal(id="staging-queue-bar")
                    sbar.display = False
                    with sbar:
                        yield Static("◌ Queue (0/0)", id="staging-queue-status")
                        yield _ActionChip("◂ Prev", id="btn-stage-prev", classes="action-chip", on_activate=self.action_prev_staging)
                        yield _ActionChip("Approve", id="btn-stage-approve", classes="action-chip -approve", on_activate=self.action_approve_staging)
                        yield _ActionChip("Reject", id="btn-stage-reject", classes="action-chip -danger", on_activate=self.action_reject_staging)
                        yield _ActionChip("Undo", id="btn-stage-undo", classes="action-chip", on_activate=self.action_undo_governance)
                        yield _ActionChip("Next ▸", id="btn-stage-next", classes="action-chip", on_activate=self.action_next_staging)
                    with Horizontal(id="note-body-header"):
                        yield Static("File", id="note-editing-badge", classes="-file")
                        yield Static("—", id="sec-body")
                        for lbl, cid, handler, tip in (
                            ("◂", "btn-editor-undo", self.action_editor_undo, "Undo edit"),
                            ("▸", "btn-editor-redo", self.action_editor_redo, "Redo edit"),
                            ("⌕", "btn-editor-find", self.action_toggle_editor_find, "Find & Replace"),
                        ):
                            hbtn = _ActionChip(lbl, id=cid, classes="action-chip editor-hdr-chip", on_activate=handler)
                            hbtn.display = False
                            hbtn.tooltip = tip
                            yield hbtn
                        btn_prev_top = _ActionChip(
                            "Preview",
                            id="btn-editor-preview-top",
                            classes="action-chip",
                            on_activate=self.action_toggle_editor_preview,
                        )
                        btn_prev_top.display = False
                        btn_prev_top.tooltip = "Toggle live preview of unsaved draft"
                        yield btn_prev_top
                    fbar = Horizontal(id="editor-format-bar")
                    fbar.display = False
                    with fbar:
                        for lbl, cid, handler, tip in (
                            ("B", "btn-fmt-bold", self.action_fmt_bold, "Bold (**text**)"),
                            ("I", "btn-fmt-italic", self.action_fmt_italic, "Italic (*text*)"),
                            ("H#", "btn-fmt-heading", self.action_fmt_toggle_headings, "Heading level (H1–H6)"),
                        ):
                            chip = _ActionChip(lbl, id=cid, classes="action-chip fmt-chip", on_activate=handler)
                            chip.tooltip = tip
                            yield chip
                        hgrp = Horizontal(id="editor-heading-group")
                        hgrp.display = False
                        with hgrp:
                            for lvl in range(1, 7):
                                hchip = _ActionChip(
                                    f"H{lvl}",
                                    id=f"btn-fmt-h{lvl}",
                                    classes="action-chip fmt-chip fmt-h-chip",
                                    on_activate=functools.partial(self.action_fmt_heading, lvl),
                                )
                                hchip.tooltip = f"Heading level {lvl} ({'#' * lvl})"
                                yield hchip
                            hclose = _ActionChip(
                                "×",
                                id="btn-fmt-h-close",
                                classes="action-chip fmt-chip fmt-h-close",
                                on_activate=self.action_fmt_close_headings,
                            )
                            hclose.tooltip = "Collapse heading options"
                            yield hclose
                        for lbl, cid, handler, tip in (
                            ("Link", "btn-fmt-link", self.action_fmt_link, "Insert OKF wikilink, URL, or image"),
                            ("List", "btn-fmt-list", self.action_fmt_list, "Toggle bullet list (- )"),
                            ("Code", "btn-fmt-code", self.action_fmt_code, "Inline or fenced code block"),
                            ("Quote", "btn-fmt-quote", self.action_fmt_quote, "Toggle blockquote (> )"),
                            ("HR", "btn-fmt-hr", self.action_fmt_hr, "Insert horizontal rule (---)"),
                            ("Table", "btn-fmt-table", self.action_fmt_table, "Insert Markdown table (Rows × Cols)"),
                            ("+Claim", "btn-fmt-claim", self.action_fmt_claim, "Insert OKF semantic claim"),
                        ):
                            chip = _ActionChip(lbl, id=cid, classes="action-chip fmt-chip", on_activate=handler)
                            chip.tooltip = tip
                            yield chip
                    find_bar = Vertical(id="editor-find-bar")
                    find_bar.display = False
                    with find_bar:
                        with Horizontal(id="editor-find-row"):
                            yield Input(placeholder="Find...", id="editor-find-input")
                            yield Static("0/0", id="editor-find-count")
                            for lbl, cid, handler, cls_extra in (
                                ("◂", "btn-find-prev", lambda: self.action_find_step(-1), ""),
                                ("▸", "btn-find-next", lambda: self.action_find_step(1), ""),
                                ("Aa", "btn-find-case", self.action_find_toggle_case, ""),
                                ("×", "btn-find-close", self.action_close_editor_find, " fmt-h-close"),
                            ):
                                yield _ActionChip(lbl, id=cid, classes=f"action-chip find-chip{cls_extra}", on_activate=handler)
                        with Horizontal(id="editor-replace-row"):
                            yield Input(placeholder="Replace with...", id="editor-replace-input")
                            yield _ActionChip("Replace", id="btn-find-replace", classes="action-chip find-chip", on_activate=self.action_find_replace_one)
                            yield _ActionChip("All", id="btn-find-replace-all", classes="action-chip find-chip", on_activate=self.action_find_replace_all)
                    yield NoteBodyView("", id="note-body", open_links=False)
                    yield TextArea(id="note-editor", language="markdown", tab_behavior="focus")
                    yield Static("Semantic claims", classes="section", id="sec-claims")
                    yield Static(id="note-claims")
                    ebar = Horizontal(id="editor-actions-bar")
                    ebar.display = False
                    with ebar:
                        yield _ActionChip("Open External", id="btn-editor-ext-edit", classes="action-chip", on_activate=self.action_external_edit)
                        btn_prev_bot = _ActionChip(
                            "Preview",
                            id="btn-editor-preview-bottom",
                            classes="action-chip",
                            on_activate=self.action_toggle_editor_preview,
                        )
                        btn_prev_bot.display = False
                        btn_prev_bot.tooltip = "Toggle live preview of unsaved draft"
                        yield btn_prev_bot
                        yield Static("", id="editor-bar-spacer")
                        yield _ActionChip("Save", id="btn-editor-save", classes="action-chip -approve", on_activate=self.action_save_note)
                        yield _ActionChip("Cancel", id="btn-editor-cancel", classes="action-chip -danger", on_activate=self.action_cancel_edit)
                with VaultVerticalScroll(id="note-side"):
                    yield Static("Info", classes="section", id="sec-note-meta")
                    yield Static("Select a note from the left sidebar", id="note-meta")
                    yield Static("Graph links", classes="section", id="sec-links")
                    yield VaultOptionList(id="note-links")
                    yield Static("Backlinks", classes="section", id="sec-backlinks")
                    yield VaultOptionList(id="note-back")
                    yield Static("Stats", classes="section", id="sec-stats")
                    yield Static(id="note-side-info")
                    yield Static("Tags", classes="section", id="sec-tags")
                    yield Static(id="note-tags")
                yield FloatingPaneToggle("◂ Files", "toggle_left_sidebar", id="btn-flow-notes-left", classes="floating-pane-toggle")
                yield FloatingPaneToggle("Info ▸", "toggle_right_sidebar", id="btn-flow-notes-right", classes="floating-pane-toggle")

            with Horizontal(id="graph"):
                with VaultVerticalScroll(id="graph-side"):
                    yield Static("FILTER", classes="section")
                    yield Input(placeholder="⌕ search…", id="graph-search")
                    yield VaultCheckbox("Orphans", True, id="opt-orphans")
                    yield VaultCheckbox("Labels", True, id="opt-labels")
                    yield VaultCheckbox("Weights", True, id="opt-weights")
                    yield Static("Tags", classes="section")
                    yield VaultSelectionList(id="tag-filter")
                    yield _ActionChip("Clear Tags", id="btn-clear-tags", classes="action-chip side-chip", on_activate=self.action_clear_tags)
                    yield Static("Display", classes="section", id="sec-graph-display")
                    yield _ActionChip("Color: type", id="btn-graph-color", classes="action-chip side-chip", on_activate=self.action_cycle_graph_color)
                    yield _ActionChip("Focus: off", id="btn-graph-focus", classes="action-chip side-chip", on_activate=self.action_toggle_graph_focus)
                    with Horizontal(id="graph-depth-row", classes="graph-stepper-row"):
                        yield Static("Depth", id="lbl-graph-depth", classes="graph-stepper-label")
                        yield _ActionChip("−", id="btn-graph-depth-dec", classes="action-chip graph-step-btn", on_activate=lambda: self.action_graph_depth(-1))
                        yield Static("2", id="graph-depth-val", classes="graph-stepper-val")
                        yield _ActionChip("+", id="btn-graph-depth-inc", classes="action-chip graph-step-btn", on_activate=lambda: self.action_graph_depth(1))
                    with Horizontal(id="graph-weight-row", classes="graph-stepper-row"):
                        yield Static("Min weight", id="lbl-graph-weight", classes="graph-stepper-label")
                        yield _ActionChip("−", id="btn-graph-weight-dec", classes="action-chip graph-step-btn", on_activate=lambda: self.action_graph_weight(-0.1))
                        yield Static("0.0", id="graph-weight-val", classes="graph-stepper-val")
                        yield _ActionChip("+", id="btn-graph-weight-inc", classes="action-chip graph-step-btn", on_activate=lambda: self.action_graph_weight(0.1))
                    yield _ActionChip("Minimap: on", id="btn-graph-minimap", classes="action-chip side-chip", on_activate=self.action_toggle_graph_minimap)
                    yield Static(id="graph-info")
                with Vertical(id="graph-main"):
                    yield GraphView(self.vault, id="graph-view")
                yield FloatingPaneToggle("◂ Filters", "toggle_graph_sidebar", id="btn-flow-graph-side", classes="floating-pane-toggle")
                with Vertical(id="graph-toolbar"):
                    yield GraphToolbarChip("⛶", id="btn-gv-fit", on_activate=self.action_fit_graph, tip="Fit graph")
                    yield Static("───", classes="graph-hud-sep")
                    yield GraphToolbarChip("◎", id="btn-gv-dive", on_activate=self.action_dive_graph, tip="Dive & center on selected node")
                    yield Static("───", classes="graph-hud-sep")
                    yield GraphToolbarChip("⟳", id="btn-gv-layout", on_activate=self.action_relayout_graph, tip="Re-layout graph")
                    yield Static("───", classes="graph-hud-sep")
                    yield GraphToolbarChip("+", id="btn-gv-zoom-in", on_activate=lambda: self.action_zoom_graph(1.25), tip="Zoom in")
                    yield Static("───", classes="graph-hud-sep")
                    yield GraphToolbarChip("−", id="btn-gv-zoom-out", on_activate=lambda: self.action_zoom_graph(0.8), tip="Zoom out")

            with Horizontal(id="tags"):
                with Vertical(id="index-table-box"):
                    with Horizontal(id="index-tabs"):
                        for tkey, tlbl in INDEX_TABS:
                            yield _ActionChip(
                                tlbl,
                                id=f"idx-tab-{tkey}",
                                classes="index-tab-chip" + (" -active" if tkey == "tags" else ""),
                                on_activate=lambda k=tkey: self.action_select_index_tab(k),
                            )
                    yield IndexTable(id="tag-table", cursor_type="row")
                with Vertical(id="index-detail-box"):
                    yield Static("Detail", classes="section", id="sec-index-detail")
                    yield VaultOptionList(id="index-detail")
                yield FloatingPaneToggle("Detail ▸", "toggle_index_detail", id="btn-flow-index-detail", classes="floating-pane-toggle")

        yield VaultFooter()

    def on_mount(self) -> None:
        self.register_theme(VAULT_DARK)
        self.register_theme(VAULT_LIGHT)
        self.theme = "vault-dark"
        self._apply_responsive_chrome()
        self._rebuild_all()
        self.set_interval(0.12, self._tick_brand_pulse)
        self._ensure_auto_reload_timer()
        self.query_one("#recent").focus()
        self._schedule_toggle_reposition()

    def _on_viewport_resize(self, width: int, height: int | None = None) -> None:
        h = int(height) if height and height > 0 else (getattr(self.size, "height", 36) or 36)
        if not self.is_mounted or width <= 0 or (width == self._last_viewport_w and h == self._last_viewport_h):
            return
        prev_narrow = self._last_viewport_w > 0 and self._last_viewport_w < 105
        self._last_viewport_w = width
        self._last_viewport_h = h
        self._apply_responsive_chrome(width)
        self._update_note_action_bars(width)
        self._update_graph_action_bar()
        if (width < 105) != prev_narrow or self.page == "notes":
            self._build_tree(width)
        if self.page == "home":
            self._build_home(width, height=h)
        elif self.page == "notes" and self.current in self.vault.notes and not self.editing_note:
            try:
                self.query_one("#note-meta", Static).update(self._meta_text(self.vault.notes[self.current], width=width))
            except Exception:
                pass
        elif self.page == "tags":
            self.call_after_refresh(self._fit_index_table_columns)
        self._schedule_toggle_reposition()

    def on_resize(self, event: events.Resize) -> None:
        w = int(getattr(event.size, "width", 0) or 0) or (getattr(self.size, "width", 120) or 120)
        h = int(getattr(event.size, "height", 0) or 0) or (getattr(self.size, "height", 36) or 36)
        self._last_viewport_w = w
        self._last_viewport_h = h
        self._apply_responsive_chrome(w)
        self._render_topbar(w)
        self._update_note_action_bars(w)
        self._update_graph_action_bar()
        if self.page == "home":
            self._build_home(w, height=h)
        self._schedule_toggle_reposition()

    def _apply_responsive_chrome(self, width: int | None = None) -> None:
        w = int(width) if width and width > 0 else (getattr(self.size, "width", 120) or 120)
        narrow = w < 105
        half = 105 <= w < 118
        collapse_note_side = w < 118
        try:
            home_w = self.query_one("#home")
            home_w.set_class(narrow, "-narrow")
            home_w.set_class(half, "-half")
        except Exception:
            pass
        try:
            notes = self.query_one("#notes", Horizontal)
            notes.set_class(narrow, "-narrow")
            if not self._user_toggled_right_sidebar:
                self.query_one("#note-side").display = not collapse_note_side
        except Exception:
            pass
        self._render_topbar(w)
        self._refresh_home_pipeline(width=w)
        self._update_note_action_bars(w)
        self._update_graph_action_bar()

    def _rebuild_all(self) -> None:
        for fn in (
            self._build_home,
            self._build_tree,
            self._build_tags,
            self._build_tag_filter,
            self._render_topbar,
            self._update_graph_info,
            self._update_note_action_bars,
            self._update_graph_action_bar,
        ):
            try:
                fn()
            except Exception:
                pass
        if self.current in self.vault.notes:
            try:
                self._show_note(self.vault.notes[self.current])
            except Exception:
                pass
        if self.editing_note and self.previewing_note:
            try:
                self._render_editor_preview()
                self._update_note_body_header(self.vault.notes.get(self.current or ""))
            except Exception:
                pass

    def _build_tag_filter(self) -> None:
        try:
            sl = self.query_one("#tag-filter", SelectionList)
        except Exception:
            return
        pal = self.pal
        keep = set(sl.selected)                       # คง selection เดิมไว้ตอน reload / เปลี่ยน theme
        counts = Counter(t for n in self.vault.notes.values() for t in n.tags).most_common()
        sl.clear_options()
        sl.add_options([
            Selection(Text.assemble((f"#{tag}", pal["fg"]), (f"  {c}", pal["muted"])), tag, tag in keep)
            for tag, c in counts
        ])

    # ── small render helpers ─────────────────────────────────────────────────
    @property
    def pal(self) -> dict[str, str]:
        return PALETTES[self.current_theme.dark]

    def _glyph(self, note: Note) -> str:
        return TYPES.get(note.type, TYPES["note"])[1]

    def _bar(self, value: float, width: int, color: str) -> Text:
        filled = round(max(0.0, min(1.0, value)) * width)
        return Text.assemble(("━" * filled, color), ("─" * (width - filled), self.pal["edge"]))

    def _valence_bar(self, value: float, half: int = 5) -> Text:
        pal = self.pal
        n = round(min(1.0, abs(value)) * half)
        left = ("─" * (half - n) + "━" * n) if value < 0 else "─" * half
        right = ("━" * n + "─" * (half - n)) if value > 0 else "─" * half
        return Text.assemble(
            (left, pal["error"] if value < 0 else pal["edge"]), ("┼", pal["muted"]),
            (right, pal["accent"] if value > 0 else pal["edge"]),
        )

    def _status_color(self, status: str) -> str:
        s = status.lower()
        if s in ("confirmed", "active", "approved"):
            return self.pal["accent"]
        if s in ("staging", "pending", "draft", "disputed"):
            return self.pal["warn"]
        if s in ("rejected", "deprecated", "retracted", "superseded"):
            return self.pal["error"]
        return self.pal["muted"]

    # ── top bar / home ───────────────────────────────────────────────────────
    def _tick_brand_pulse(self) -> None:
        self._pulse_step = (self._pulse_step + 1) % 16
        self._render_brand()

    def _get_active_vault_label(self) -> str:
        try:
            _active, vaults = load_vault_profiles_store()
            if self._active_vault_profile_id and self._active_vault_profile_id in vaults:
                return vaults[self._active_vault_profile_id].name
            if self.vault.root:
                resolved = self.vault.root.resolve()
                for vid, p in vaults.items():
                    try:
                        if p.path and Path(p.path).expanduser().resolve() == resolved:
                            self._active_vault_profile_id = vid
                            return p.name
                    except Exception:
                        pass
        except Exception:
            pass
        if self.vault.root:
            return self.vault.root.name or str(self.vault.root)
        return "Demo Vault"

    def action_open_vault_profiles(self) -> None:
        if self._has_unsaved_editor_changes():
            self.notify("Save or cancel unsaved note edits before switching vaults.", severity="warning")
            return
        self.push_screen(
            VaultProfileModal(),
            lambda changed: (self._render_topbar(), self._build_home()) if changed else None,
        )

    def switch_vault(self, new_vault: Vault, profile_id: str | None = None) -> None:
        self.vault = new_vault
        if profile_id is not None:
            self._active_vault_profile_id = profile_id
        else:
            self._active_vault_profile_id = None
            self._get_active_vault_label()

        self._set_heading_picker_open(False)
        self._set_find_bar_open(False, refocus_editor=False)
        self._edit_initial_text = ""
        self._last_dirty_flag = False
        if self.previewing_note:
            self.previewing_note = False
        if self.editing_note:
            self.editing_note = False
        self._nav_history = []
        self._nav_index = -1
        self._gov_undo_stack.clear()
        if callable(clear_analysis_cache):
            try:
                clear_analysis_cache()
            except Exception:
                pass

        pinned = sorted(n.id for n in new_vault.notes.values() if n.pinned)
        if pinned:
            self.current = pinned[0]
        elif new_vault.notes:
            self.current = next(iter(sorted(new_vault.notes)), None)
        else:
            self.current = None

        try:
            self.query_one(GraphView).set_vault(self.vault, reset=True)
        except Exception:
            pass
        try:
            self.query_one(LocalGraphView).current_note = self.current or ""
        except Exception:
            pass
        try:
            self.query_one("#home-search", Input).value = ""
            res = self.query_one("#home-search-results", OptionList)
            res.clear_options()
            res.display = False
        except Exception:
            pass

        if self.current is None:
            self._clear_note_panel()
        self._ensure_auto_reload_timer()
        self._sync_scan_mtime()
        self._rebuild_all()
        self.notify(f"Switched to “{self._get_active_vault_label()}” ({len(self.vault.notes)} notes)")

    def _render_brand(self) -> None:
        pal = self.pal
        pulse_cols = PULSE_PALETTES[self.current_theme.dark]
        dot_col = pulse_cols[self._pulse_step % len(pulse_cols)]
        brand = Text.assemble(
            ("● ", f"bold {dot_col}"),
            ("Schemarin", f"bold {pal['accent']}"),
        )
        try:
            self.query_one("#brand", Static).update(brand)
        except Exception:
            pass

    def _render_topbar(self, width: int | None = None) -> None:
        pal = self.pal
        self._render_brand()

        w = int(width) if width and width > 0 else (getattr(self.size, "width", 120) or 120)
        vlabel = self._get_active_vault_label()
        max_len = 14 if w < 105 else 28
        if len(vlabel) > max_len:
            vlabel = vlabel[: max_len - 1] + "…"
        try:
            self.query_one("#topbar-vault", _ActionChip).update(
                Text.assemble(("▾ ", pal["accent"]), (vlabel, f"bold {pal['fg']}"))
            )
        except Exception:
            pass

        for key, label in PAGES:
            try:
                chip = self.query_one(f"#tab-{key}", _ActionChip)
                active = key == self.page
                chip.set_class(active, "-active")
                chip.update(Text(label, f"bold {pal['accent']}" if active else pal["muted"]))
            except Exception:
                pass

        try:
            count = trash_count(self.vault)
            tb_trash = self.query_one("#topbar-trash", _ActionChip)
            if count == 0:
                tb_trash.update(Text("Trash (0)", pal["muted"]))
            else:
                tb_trash.update(Text.assemble(("Trash", f"bold {pal['warn']}"), (f" ({count})", f"bold {pal['accent']}")))
        except Exception:
            pass

    def _greeting_text(self) -> tuple[str, str]:
        hour = datetime.now().hour
        if 0 <= hour < 5:
            line1 = random.choice(["Hello, Night Owl.", "Quiet hours.", "Burning the midnight oil."])
            line2 = random.choice([
                "Late-night thoughts often make the deepest connections.",
                "The world is quiet. Perfect time to organize your mind.",
                "What ideas are keeping you inspired tonight?",
            ])
        elif 5 <= hour < 9:
            line1 = random.choice(["Rise and shine.", "Good early morning."])
            line2 = random.choice([
                "Fresh start. What ideas shall we map out today?",
                "Early hours, clear mind. Let's capture some thoughts.",
            ])
        elif 9 <= hour < 12:
            line1 = "Good morning."
            line2 = random.choice([
                "What are you thinking about today?",
                "Ready to explore and connect some knowledge?",
            ])
        elif 12 <= hour < 17:
            line1 = "Good afternoon."
            line2 = random.choice([
                "Deep in focus, or discovering something new?",
                "Connecting thoughts and expanding your knowledge base.",
            ])
        elif 17 <= hour < 21:
            line1 = "Good evening."
            line2 = random.choice([
                "A great time to review and consolidate today's findings.",
                "Synthesizing what you've learned today.",
            ])
        else:
            line1 = random.choice(["Hello, Night Owl.", "Winding down."])
            line2 = random.choice([
                "Capturing a few last thoughts before calling it a day?",
                "Reflecting on today's discoveries.",
                "Organizing thoughts before tomorrow.",
            ])
        return line1, line2

    @staticmethod
    def _format_rel_age(mtime: float, now_ts: float | None = None) -> str:
        """Format note modification timestamp into a concise compact relative age."""
        if not mtime or mtime <= 0:
            return ""
        now = time.time() if now_ts is None else now_ts
        diff = max(0, int(now - mtime))
        if diff < 60:
            return "now"
        if diff < 3600:
            return f"{diff // 60}m"
        if diff < 86400:
            return f"{diff // 3600}h"
        if diff < 7 * 86400:
            return f"{diff // 86400}d"
        return datetime.fromtimestamp(mtime).strftime("%b %d")

    @staticmethod
    def _format_meta_rel_age(ts: float, now_ts: float | None = None) -> str:
        """Format compact elapsed age without calendar month repetition for Notes Info."""
        if not ts or ts <= 0:
            return ""
        now = time.time() if now_ts is None else now_ts
        diff = max(0, int(now - ts))
        if diff < 60:
            return "now"
        if diff < 3600:
            return f"{diff // 60}m"
        if diff < 86400:
            return f"{diff // 3600}h"
        days = diff // 86400
        if days < 30:
            return f"{days}d"
        if days < 365:
            return f"{max(1, days // 30)}mo"
        return f"{max(1, days // 365)}y"

    def _resolve_note_created(self, note: Note) -> float:
        """Return explicit YAML creation timestamp or earliest fallback across OS stat, history index, and mtime."""
        if getattr(note, "created_explicit", False) and note.created > 0:
            return note.created
        cands = [
            ts
            for ts in (
                getattr(note, "created", 0.0),
                get_earliest_revision_timestamp(self.vault, note.id),
                note.mtime,
            )
            if ts and ts > 0
        ]
        return min(cands) if cands else 0.0

    def _build_home_note_label(
        self,
        prefix: str,
        prefix_col: str,
        note: Note,
        col_w: int,
        id_pad: int | None,
        show_age: bool,
        now_ts: float,
    ) -> tuple[Text, bool]:
        """Build a 1-line note row for Recent/Pinned with optional aligned titles and relative age."""
        pal = self.pal
        age = self._format_rel_age(note.mtime, now_ts) if show_age else ""
        if age:
            age_slot = max(4, display_width(age))
            left_budget = max(16, col_w - age_slot - 1)
        else:
            age_slot = 0
            left_budget = col_w

        raw_text = f"{prefix}{note.id}  {note.title}"
        left = Text(no_wrap=True)
        left.append(prefix, prefix_col)
        if id_pad and display_width(note.id) <= id_pad:
            left.append(pad_cells(note.id, id_pad) + "  ", pal["fg"])
        else:
            left.append(f"{note.id}  ", pal["fg"])
        left.append(note.title, pal["muted"])

        truncated = display_width(left.plain) > left_budget or display_width(raw_text) > left_budget
        left = truncate_rich_text(left, left_budget)
        if age:
            gap = max(1, left_budget - display_width(left.plain) + 1)
            left.append(" " * gap)
            left.append(f"{age:>{age_slot}}", pal["muted"])
        left.no_wrap = True
        left.overflow = "ellipsis"
        return left, truncated or display_width(note.id) > max(12, left_budget - 6)

    def _refresh_home_day(self, width: int | None = None, height: int | None = None) -> None:
        """Populate right-rail Selected Day Preview (#home-day-block) synced with ActivityCalendar."""
        try:
            day_block = self.query_one("#home-day-block")
            sec_day = self.query_one("#sec-home-day", Static)
            day_ol = self.query_one("#home-day", OptionList)
            cal = self.query_one("#home-activity", ActivityCalendar)
        except Exception:
            return

        win_w = int(width) if width and width > 0 else (getattr(self.size, "width", 120) or 120)
        app_h = int(getattr(getattr(self, "size", None), "height", 0) or 0) or 36
        win_h = int(height) if height and height > 4 else app_h
        min_h = 32 if (105 <= win_w < 118) else 28
        if win_w < 105 or win_h < min_h:
            day_block.display = False
            return

        day_block.display = True
        pal = self.pal
        sel_day = cal.selected_day
        items = list(cal.activity.get(sel_day, ()))
        cnt = len(items)
        if cnt > 0:
            sec_day.update(f"{sel_day.strftime('%b %d')} · {cnt} note{'s' if cnt != 1 else ''}")
        else:
            sec_day.update(sel_day.strftime("%b %d"))

        rail_w = 30 if (105 <= win_w < 118) else 36
        inner_w = max(20, rail_w - 4)
        day_ol.clear_options()
        if not items:
            day_ol.add_option(Option(Text(f"  No edits on {sel_day.strftime('%b %d')}", pal["muted"]), disabled=True))
            return

        for item in items:
            n = self.vault.notes.get(item.note_id)
            glyph = self._glyph(n) if n is not None else "·"
            lbl = Text(no_wrap=True, overflow="ellipsis")
            lbl.append(f"{glyph} ", pal["primary"] if item.exists_in_vault else pal["muted"])
            lbl.append(item.note_id, pal["fg"] if item.exists_in_vault else pal["muted"])
            rem = inner_w - display_width(lbl.plain)
            if rem >= 8 and item.title:
                lbl.append(f"  {item.title}", pal["muted"])
            raw_len = display_width(lbl.plain)
            lbl = truncate_rich_text(lbl, inner_w)
            opt_id = item.note_id if item.exists_in_vault else f"_missing::{item.note_id}"
            day_ol.add_option(Option(lbl, id=opt_id, disabled=not item.exists_in_vault))
            if raw_len > inner_w and item.exists_in_vault and hasattr(day_ol, "set_row_tooltip"):
                day_ol.set_row_tooltip(item.note_id, f"{item.note_id}\n{item.title}")
        day_ol.highlighted = 0

    def _refresh_home_pipeline(self, focused: bool | None = None, width: int | None = None) -> None:
        try:
            pb = self.query_one("#home-pipeline", PipelineBar)
        except Exception:
            return
        pal, v = self.pal, self.vault
        staging_count = sum(
            1 for n in v.notes.values()
            if n.governance in ("staging", "pending", "draft")
            or (n.group == STAGING and n.governance not in ("approved", "confirmed", "candidate"))
        )
        candidate_count = sum(1 for n in v.notes.values() if n.governance == "candidate")
        confirmed_count = sum(
            1 for n in v.notes.values()
            if n.governance in ("approved", "confirmed", "active") or (n.group != STAGING and not n.governance)
        )
        total_gov = max(1, staging_count + candidate_count + confirmed_count)

        is_focused = pb.has_focus if focused is None else focused
        sel_stage = pb.selected_stage if is_focused else None
        hover_stage = getattr(pb, "_hover_stage", None)
        panel_bg = getattr(getattr(self, "current_theme", None), "panel", None) or (
            "#252A35" if getattr(getattr(self, "current_theme", None), "dark", True) else "#E5E5E3"
        )
        win_w = int(width) if width and width > 0 else (getattr(self.size, "width", 120) or 120)
        narrow_pipe = win_w < 105
        pb.orientation = "horizontal" if narrow_pipe else "vertical"

        pipe = Text()
        spans: list[tuple[int, int, str]] = []
        rows: list[tuple[int, int, int, str]] = []
        stages = (
            ("staging", staging_count, pal["warn"]),
            ("candidate", candidate_count, pal["primary"]),
            ("confirmed", confirmed_count, pal["accent"]),
        )
        if narrow_pipe:
            bar_w = 5
            sep = " → "
            for idx, (stage_key, count, color) in enumerate(stages):
                if idx:
                    pipe.append(sep, pal["muted"])
                start_col = display_width(pipe.plain)
                is_sel = sel_stage == stage_key
                is_hot = is_sel or hover_stage == stage_key
                lbl_style = f"bold {color} on {panel_bg}" if is_hot else color
                num_style = f"bold {pal['fg']} on {panel_bg}" if is_hot else f"bold {pal['fg']}"
                pipe.append(f"{stage_key} ", lbl_style)
                pipe.append(f" {count:>2} ", num_style)
                pipe.append_text(self._bar(count / total_gov, bar_w, color))
                end_col = display_width(pipe.plain)
                spans.append((start_col, end_col, stage_key))
                rows.append((0, start_col, end_col, stage_key))
        else:
            rail_w = 30 if (105 <= win_w < 118) else 36
            col_w = max(26, ((win_w - rail_w - 4) - 2) // 2 - 2)
            bar_w = max(8, min(40, col_w - 18))
            for row_idx, (stage_key, count, color) in enumerate(stages):
                if row_idx:
                    pipe.append("\n")
                row_txt = Text()
                is_sel = sel_stage == stage_key
                is_hot = is_sel or hover_stage == stage_key
                if is_sel and is_focused:
                    row_txt.append("› ", f"bold {pal['accent']}")
                else:
                    row_txt.append("  ")
                lbl_style = f"bold {color} on {panel_bg}" if is_hot else color
                num_style = f"bold {pal['fg']} on {panel_bg}" if is_hot else f"bold {pal['fg']}"
                row_txt.append(f"{stage_key:>9} ", lbl_style)
                row_txt.append(f" {count:>2} ", num_style)
                row_txt.append(" ")
                row_txt.append_text(self._bar(count / total_gov, bar_w, color))
                pipe.append_text(row_txt)
                rows.append((row_idx, 0, display_width(row_txt.plain), stage_key))

        pb._stage_spans = spans
        pb._stage_rows = rows
        pb.update(pipe)

    def _build_home(self, width: int | None = None, height: int | None = None) -> None:
        try:
            greeting_widget = self.query_one("#greeting", Static)
        except Exception:
            return
        win_w = int(width) if width and width > 0 else (getattr(self.size, "width", 120) or 120)
        app_h = int(getattr(getattr(self, "size", None), "height", 0) or 0) or 36
        win_h = int(height) if height and height > 4 else app_h
        is_narrow = win_w < 105
        is_half = 105 <= win_w < 118
        rail_w = 30 if is_half else (36 if not is_narrow else 0)
        pal, v = self.pal, self.vault
        title, subtitle = self._greeting_text()
        greeting_widget.update(Text.assemble(
            (f"{title}\n", f"bold {pal['fg']}"),
            (subtitle, pal["muted"]),
        ))

        avg_w = sum(v.weights.values()) / len(v.weights) if v.weights else 0.0
        confs = [n.effective_confidence() for n in v.notes.values() if n.effective_confidence() is not None]
        avg_c = sum(confs) / len(confs) if confs else 0.0
        t_count = trash_count(v)

        stat_items = [
            (f"{len(v.notes):,}", "notes"),
            (f"{len(v.edges):,}", "links"),
            (f"{avg_w:.2f}", "avg weight"),
            (f"{avg_c:.2f}", "avg conf"),
            (f"{len(v.orphans)}", "orphans"),
            (f"{t_count}", "trash"),
        ]
        stats = Text()
        if is_half:
            for idx, (val, label) in enumerate(stat_items):
                stats.append(f"{val:>6}", f"bold {pal['fg']}")
                stats.append(f"  {label}", pal["muted"])
                if idx + 1 < len(stat_items):
                    stats.append("\n")
        else:
            for idx in range(0, len(stat_items), 2):
                v1, l1 = stat_items[idx]
                v2, l2 = stat_items[idx + 1]
                stats.append(f"{v1:>5}", f"bold {pal['fg']}")
                stats.append(f" {l1:<10} ", pal["muted"])
                stats.append(f"{v2:>5}", f"bold {pal['fg']}")
                stats.append(f" {l2}", pal["muted"])
                if idx + 2 < len(stat_items):
                    stats.append("\n")
        try:
            self.query_one("#stats", Static).update(stats)
        except Exception:
            pass

        # ── Governance pipeline ──────────────────────────────────────────────
        self._refresh_home_pipeline(width=win_w)

        # ── Needs attention ──────────────────────────────────────────────────
        attn_w = (win_w - 4) if is_narrow else max(26, ((win_w - rail_w - 4) - 2) // 2 - 2)
        try:
            attn_list = self.query_one("#home-attention", OptionList)
            attn_list.clear_options()
            staging_q = self._staging_queue()
            decaying = v.decaying_notes(threshold=0.50)
            broken = v.all_broken_links()
            conflicts = v.detect_conflicts()
            orphans = v.orphans

            def _add_attn(oid: str, glyph: str, glyph_col: str, cnt: int, label_txt: str, desc_txt: str) -> None:
                lbl = Text(no_wrap=True, overflow="ellipsis")
                lbl.append(glyph, glyph_col)
                lbl.append(f"{cnt:>2} ", f"bold {pal['fg']}")
                if attn_w >= 64:
                    lbl.append(pad_cells(label_txt, 16) + " ", f"bold {pal['fg']}")
                    lbl.append(pad_cells(desc_txt, max(8, attn_w - 31)) + " ", pal["muted"])
                    lbl.append("⏎ review", pal["accent"])
                elif attn_w >= 40:
                    lbl.append(pad_cells(label_txt, 16) + " ", f"bold {pal['fg']}")
                    lbl.append(truncate_cells(desc_txt, max(4, attn_w - 22)), pal["muted"])
                else:
                    lbl.append(truncate_cells(label_txt, max(8, attn_w - 6)), f"bold {pal['fg']}")
                attn_list.add_option(Option(lbl, id=oid))

            if decaying:
                _add_attn("attn:decay", "↓ ", pal["warn"], len(decaying), "decaying", "eff. confidence < 0.50")
            if broken:
                _add_attn("attn:broken", "× ", pal["error"], len(broken), "broken links", "target note missing")
            if conflicts:
                _add_attn("attn:conflicts", "≠ ", pal["warn"], len(conflicts), "conflicts", "claims contradict each other or cycle")
            if orphans:
                _add_attn("attn:orphans", "· ", pal["muted"], len(orphans), "orphans", "no links in or out")
            if staging_q:
                _add_attn("attn:staging", "◌ ", pal["warn"], len(staging_q), "staging review", "awaiting approve / reject")

            if not staging_q and not decaying and not broken and not conflicts and not orphans:
                lbl = Text.assemble(("[OK] ", pal["accent"]), ("All clear. Vault is healthy and consistent.", pal["muted"]))
                attn_list.add_option(Option(lbl, disabled=True))
            else:
                attn_list.highlighted = 0
        except Exception:
            pass

        # ── Recent & Pinned ──────────────────────────────────────────────────
        col_vis_w = max(20, win_w - 5) if is_narrow else max(22, ((win_w - rail_w - 4) - 2) // 2 - 3)
        show_age = col_vis_w >= 40
        now_ts = time.time()

        recent_notes = sorted(v.notes.values(), key=lambda n: -n.mtime)[:50]
        recent_id_pad = min(26, max((display_width(n.id) for n in recent_notes), default=0)) if col_vis_w >= 60 else None
        try:
            recent = self.query_one("#recent", OptionList)
            recent.clear_options()
            for note in recent_notes:
                label, need_tip = self._build_home_note_label(
                    f"{self._glyph(note)} ", pal["primary"], note, col_vis_w, recent_id_pad, show_age, now_ts,
                )
                recent.add_option(Option(label, id=note.id))
                if need_tip and hasattr(recent, "set_row_tooltip"):
                    recent.set_row_tooltip(note.id, f"{note.id}\n{note.title}")
            if recent.option_count > 0:
                recent.highlighted = 0
        except Exception:
            pass

        # ── Monthly Activity Calendar + Selected Day Preview ─────────────────
        activity = collect_vault_daily_activity(v)
        try:
            cal = self.query_one("#home-activity", ActivityCalendar)
            cal.set_activity(activity)
            self.query_one("#home-activity-month", Static).update(cal.month_label())
            self.query_one("#btn-cal-next", _ActionChip).disabled = cal.is_current_month()
        except Exception:
            pass
        self._refresh_home_day(width=win_w, height=win_h)

        # ── Pinned ───────────────────────────────────────────────────────────
        all_pinned = [n for n in v.notes.values() if n.pinned]
        pinned_notes = all_pinned[:50]
        pinned_id_pad = min(26, max((display_width(n.id) for n in pinned_notes), default=0)) if col_vis_w >= 60 else None
        try:
            self.query_one("#sec-pinned", Static).update(
                f"Pinned  {len(all_pinned)}" if len(all_pinned) > 8 else "Pinned"
            )
        except Exception:
            pass
        try:
            pinned_list = self.query_one("#home-pinned", OptionList)
            pinned_list.clear_options()
            if pinned_notes:
                for n in pinned_notes:
                    lbl, need_tip = self._build_home_note_label(
                        "★ ", pal["accent"], n, col_vis_w, pinned_id_pad, show_age, now_ts,
                    )
                    pinned_list.add_option(Option(lbl, id=n.id))
                    if need_tip and hasattr(pinned_list, "set_row_tooltip"):
                        pinned_list.set_row_tooltip(n.id, f"{n.id}\n{n.title}")
                pinned_list.highlighted = 0
            else:
                pinned_list.add_option(Option(Text("  No pinned notes yet", pal["muted"]), disabled=True))
                pinned_list.add_option(Option(Text("  Pin from a note's toolbar", pal["muted"]), disabled=True))
        except Exception:
            pass
        try:
            inp = self.query_one("#home-search", Input)
            if inp.value.strip():
                self._update_home_search(inp.value, width=win_w)
        except Exception:
            pass

    def _update_home_search(self, raw_query: str, width: int | None = None) -> None:
        try:
            ol = self.query_one("#home-search-results", OptionList)
        except Exception:
            return
        query = raw_query.strip().lower()
        ol.clear_options()
        if not query:
            ol.display = False
            return

        win_w = int(width) if width and width > 0 else (getattr(self.size, "width", 120) or 120)
        try:
            inp_w = self.query_one("#home-search", Input).region.width
        except Exception:
            inp_w = 0
        rail_w = 30 if (105 <= win_w < 118) else (36 if win_w >= 105 else 0)
        main_avail = max(36, win_w - rail_w - 4)
        fallback_w = min(96, main_avail)
        drop_w = inp_w if inp_w >= 58 else min(64, max(48, win_w - 4))
        ol.styles.width = drop_w
        inner_w = max(32, drop_w - 4)
        sep_pad = "  " if inner_w >= 64 else " "
        if inner_w >= 64:
            id_w = 24
            title_w = min(34, max(24, inner_w * 35 // 100))
            snip_w = max(14, inner_w - 2 - id_w - 1 - title_w - len(sep_pad))
        else:
            id_w = 21
            title_w = 18 if inner_w >= 58 else 17
            snip_w = 14

        pal, v = self.pal, self.vault
        hits = v.search(raw_query, limit=50, full_text_min_len=3)

        if not hits:
            lbl = Text("  No matching notes found", pal["muted"])
            ol.add_option(Option(lbl, id="_none", disabled=True))
        else:
            for hit in hits:
                n = hit.note
                lbl = Text(no_wrap=True, overflow="ellipsis")
                lbl.append(f"{self._glyph(n)} ", pal["primary"])
                lbl.append(pad_cells(n.id, id_w) + " ", f"bold {pal['fg']}")
                lbl.append(pad_cells(n.title, title_w) + sep_pad, pal["muted"])
                if hit.match_field in ("claim", "body") and hit.snippet:
                    snip_str = truncate_cells(f"“{hit.snippet}”", snip_w)
                    lbl.append(snip_str, pal["warn"])
                elif n.tags:
                    tags_str = truncate_cells(f"#{' #'.join(sorted(n.tags)[:2])}", snip_w)
                    lbl.append(tags_str, pal["accent"])
                ol.add_option(Option(lbl, id=n.id))
            ol.highlighted = 0
        ol.display = True

    # ── tree / index ─────────────────────────────────────────────────────────
    def _build_tree(self, width: int | None = None) -> None:
        try:
            tree = self.query_one("#file-tree", Tree)
        except Exception:
            return
        pal = self.pal
        if hasattr(tree, "clear_node_tooltips"):
            tree.clear_node_tooltips()
        tree.clear()
        tree.show_root = False
        tree.root.expand()
        win_w = int(width) if width and width > 0 else (getattr(self.size, "width", 120) or 120)
        avail_w = 14 if win_w < 105 else 24
        groups: dict[str, list[Note]] = {}
        for note in self.vault.notes.values():
            groups.setdefault(note.group, []).append(note)
        extra = sorted(k for k in groups if k not in TYPES and k != STAGING)
        for key in [*TYPES, *extra, STAGING]:
            notes = sorted(groups.get(key, []), key=lambda n: n.id)
            if not notes:
                continue
            name, glyph = group_meta(key)
            label = Text.assemble((f"{glyph} ", pal["primary"]), (name, f"bold {pal['fg']}"),
                                  (f"  {len(notes)}", pal["muted"]))
            branch = tree.root.add(label, expand=True)
            for note in notes:
                disp_id = truncate_cells(note.id, avail_w)
                branch.add_leaf(disp_id, data=note.id)
                if display_width(note.id) > avail_w and hasattr(tree, "set_node_tooltip"):
                    tree.set_node_tooltip(note.id, f"{note.id}\n{note.title}")
        if tree.last_line >= 0:
            tree.cursor_line = 0

    def _render_index_tabs(self) -> None:
        pal = self.pal
        for key, label in INDEX_TABS:
            try:
                chip = self.query_one(f"#idx-tab-{key}", _ActionChip)
                active = key == self.index_tab
                chip.set_class(active, "-active")
                chip.update(Text(label, f"bold {pal['accent']}" if active else pal["muted"]))
            except Exception:
                pass

    def _build_tags(self) -> None:
        self._build_index()

    def _build_index(self) -> None:
        self._render_index_tabs()
        try:
            table = self.query_one("#tag-table", DataTable)
            detail = self.query_one("#index-detail", OptionList)
        except Exception:
            return
        table.clear(columns=True)
        pal, v = self.pal, self.vault
        detail.clear_options()

        first_key = None
        expanded_detail_hidden = False
        try:
            expanded_detail_hidden = not self.query_one("#index-detail-box").display
        except Exception:
            pass
        co_limit = 4 if expanded_detail_hidden else 2

        if self.index_tab == "tags":
            counts = Counter(t for n in v.notes.values() for t in n.tags).most_common()
            rows_data = []
            has_any_co = False
            for tag, c in counts:
                matching_notes = [n for n in v.notes.values() if tag in n.tags]
                co = Counter(t for n in matching_notes for t in n.tags if t != tag).most_common(co_limit)
                if co:
                    has_any_co = True
                co_str = ", ".join(f"#{t} ({cnt})" for t, cnt in co) or "—"
                confs = [n.effective_confidence() for n in matching_notes if n.effective_confidence() is not None]
                avg_c = f"{sum(confs)/len(confs):.2f}" if confs else "—"
                rows_data.append((tag, str(c), co_str, avg_c))
                if first_key is None:
                    first_key = tag

            if has_any_co:
                table.add_columns("Tag", "Notes", "Co-occurring Tags", "Avg Conf")
                for tag, c_str, co_str, avg_c in rows_data:
                    table.add_row(f"#{tag}", c_str, co_str, avg_c, key=tag)
            else:
                table.add_columns("Tag", "Notes", "Avg Conf")
                for tag, c_str, _, avg_c in rows_data:
                    table.add_row(f"#{tag}", c_str, avg_c, key=tag)

        elif self.index_tab == "types":
            table.add_columns("Type", "Glyph", "Notes", "Hub Node", "Avg Conf")
            type_groups: dict[str, list[Note]] = {}
            for n in v.notes.values():
                type_groups.setdefault(n.type, []).append(n)
            all_types = sorted(set(list(TYPES.keys()) + list(type_groups.keys())))
            for t_key in all_types:
                notes = type_groups.get(t_key, [])
                glyph = TYPES.get(t_key, TYPES.get("note", ("", "·")))[1]
                hub_note = max(notes, key=lambda n: len(v.neighbors.get(n.id, ()))).id if notes else "—"
                confs = [n.effective_confidence() for n in notes if n.effective_confidence() is not None]
                avg_c = f"{sum(confs)/len(confs):.2f}" if confs else "—"
                table.add_row(t_key, glyph, str(len(notes)), hub_note, avg_c, key=t_key)
                if first_key is None and notes:
                    first_key = t_key

        elif self.index_tab == "relations":
            table.add_columns("Relation", "Links", "Avg Weight", "Common Pair Types")
            rel_links: dict[str, list[tuple[str, str, Link]]] = {}
            for note in v.notes.values():
                for target, link in note.links.items():
                    rel_links.setdefault(link.relation, []).append((note.id, target, link))
            for rel in sorted(rel_links.keys()):
                links = rel_links[rel]
                avg_w = sum(l.weight for _, _, l in links) / len(links) if links else 0.0
                pair_counts = Counter(
                    f"{v.notes[s].type}→{v.notes[t].type}"
                    for s, t, _ in links if s in v.notes and t in v.notes
                ).most_common(1)
                pair_str = pair_counts[0][0] if pair_counts else "—"
                table.add_row(rel, str(len(links)), f"{avg_w:.2f}", pair_str, key=rel)
                if first_key is None:
                    first_key = rel

        elif self.index_tab == "sources":
            table.add_columns("Source (ep_)", "Claims", "Notes", "Avg Conf")
            sources: dict[str, list[tuple[str, Claim]]] = {}
            for n in v.notes.values():
                for c in n.claims:
                    if c.source:
                        sources.setdefault(c.source, []).append((n.id, c))
            for src in sorted(sources.keys()):
                items = sources[src]
                claim_count = len(items)
                note_count = len(set(nid for nid, _ in items))
                confs = [c.confidence for _, c in items if c.confidence is not None]
                avg_c = f"{sum(confs)/len(confs):.2f}" if confs else "—"
                table.add_row(src, str(claim_count), str(note_count), avg_c, key=src)
                if first_key is None:
                    first_key = src

        if table._new_rows:
            table._update_dimensions(table._new_rows)
            table._new_rows.clear()
        table._clear_caches()
        table.refresh()
        self._fit_index_table_columns()
        self.call_after_refresh(self._fit_index_table_columns)

        if first_key:
            self._update_index_detail(first_key)
        if self.is_mounted:
            self.refresh_bindings()

    def _fit_index_table_columns(self) -> None:
        """Distribute available width across Index DataTable columns so content expands cleanly."""
        if not self.is_mounted:
            return
        try:
            table = self.query_one("#tag-table", DataTable)
            cols = list(table.columns.values())
            if not cols:
                return
            tbox = self.query_one("#index-table-box")
            dbox = self.query_one("#index-detail-box")
            tags_box = self.query_one("#tags")
            expanded = not dbox.display
            tags_w = tags_box.region.width or getattr(self.size, "width", 120) or 120

            if table.region.width > 0 and (
                (expanded and tbox.region.width >= max(1, tags_w - 2))
                or (not expanded and tbox.region.width > 0 and tbox.region.width < tags_w)
            ):
                avail = table.region.width
            elif expanded:
                avail = max(40, tags_w - 4)
            else:
                avail = max(36, (tags_w * 56 // 100) - 3)
            if table.show_vertical_scrollbar:
                avail = max(36, avail - 1)

            pad = 2 * getattr(table, "cell_padding", 1)
            naturals = [max(cell_len(col.label.plain), col.content_width) for col in cols]
            total_nat = sum(w + pad for w in naturals)
            extra = avail - total_nat

            if extra <= 0:
                for col, nat_w in zip(cols, naturals):
                    col.width = nat_w
                    col.auto_width = True
            else:
                elastic_labels = {"co-occurring tags", "hub node", "common pair types", "source (ep_)"}
                weights: list[int] = []
                for idx, col in enumerate(cols):
                    lbl_low = col.label.plain.strip().lower()
                    if lbl_low in elastic_labels:
                        weights.append(2)
                    elif idx == 0:
                        weights.append(1)
                    else:
                        weights.append(0)
                total_w = sum(weights) or len(cols)
                if sum(weights) == 0:
                    weights = [1] * len(cols)

                added = [extra * w // total_w for w in weights]
                rem = extra - sum(added)
                if rem > 0:
                    top_idx = max(range(len(weights)), key=lambda i: weights[i])
                    added[top_idx] += rem

                for col, nat_w, add_w in zip(cols, naturals, added):
                    col.auto_width = False
                    col.width = nat_w + add_w

            table._update_dimensions(list(table.rows.keys()))
            table._clear_caches()
            table.refresh(layout=True)
        except Exception:
            pass

    def _update_index_detail(self, key: str) -> None:
        try:
            detail = self.query_one("#index-detail", OptionList)
        except Exception:
            return
        detail.clear_options()
        pal, v = self.pal, self.vault
        if not key:
            return
        win_w = getattr(self.size, "width", 120) or 120
        max_w = (detail.size.width - 2) if detail.size.width > 0 else max(24, (win_w * 44 // 100) - 4)

        if self.index_tab == "tags":
            tag = normalize_nfc(key.lstrip("#"))
            notes = [n for n in v.notes.values() if tag in n.tags]
            for n in sorted(notes, key=lambda x: x.id):
                eff = n.effective_confidence()
                conf_str = f"eff {eff:.2f}" if eff is not None else ""
                lbl = Text.assemble(
                    (f"{self._glyph(n)} ", pal["primary"]),
                    (n.id, pal["fg"]),
                    (f"  {conf_str}" if conf_str else "", pal["accent"]),
                    (f"  {n.title}", pal["muted"]),
                    no_wrap=True,
                    overflow="ellipsis",
                )
                raw_len = display_width(lbl.plain)
                lbl = truncate_rich_text(lbl, max_w)
                detail.add_option(Option(lbl, id=n.id))
                if raw_len > max_w and hasattr(detail, "set_row_tooltip"):
                    detail.set_row_tooltip(n.id, f"{n.id}\n{n.title}")

        elif self.index_tab == "types":
            notes = [n for n in v.notes.values() if n.type == key]
            for n in sorted(notes, key=lambda x: x.id):
                lbl = Text.assemble(
                    (f"{self._glyph(n)} ", pal["primary"]),
                    (n.id, pal["fg"]),
                    (f"  {n.title}", pal["muted"]),
                    no_wrap=True,
                    overflow="ellipsis",
                )
                raw_len = display_width(lbl.plain)
                lbl = truncate_rich_text(lbl, max_w)
                detail.add_option(Option(lbl, id=n.id))
                if raw_len > max_w and hasattr(detail, "set_row_tooltip"):
                    detail.set_row_tooltip(n.id, f"{n.id}\n{n.title}")

        elif self.index_tab == "relations":
            links = [(n.id, t, l) for n in v.notes.values() for t, l in n.links.items() if l.relation == key]
            for idx, (src, tgt, l) in enumerate(sorted(links, key=lambda x: -x[2].weight)[:30]):
                mid_len = display_width(f" ─[{l.relation} {l.weight:.2f}]→ ")
                side_cap = max(16, (max_w - mid_len) // 2)
                src_s = truncate_cells(src, side_cap)
                tgt_s = truncate_cells(tgt, side_cap)
                lbl = Text.assemble(
                    (f"{src_s} ", pal["accent"]),
                    ("─[", pal["muted"]),
                    (l.relation, pal["warn"]),
                    (f" {l.weight:.2f}]→ ", pal["muted"]),
                    (tgt_s, pal["accent"]),
                    no_wrap=True,
                    overflow="ellipsis",
                )
                raw_len = display_width(lbl.plain)
                lbl = truncate_rich_text(lbl, max_w)
                opt_id = f"{src}::{idx}"
                detail.add_option(Option(lbl, id=opt_id))
                if (display_width(src) > side_cap or display_width(tgt) > side_cap or raw_len > max_w) and hasattr(detail, "set_row_tooltip"):
                    detail.set_row_tooltip(opt_id, f"{src} ─[{l.relation} {l.weight:.2f}]→ {tgt}")

        elif self.index_tab == "sources":
            opt_idx = 0
            for n in v.notes.values():
                for c in n.claims:
                    if c.source == key:
                        lbl = Text.assemble(
                            (f"[{c.id}] ", pal["warn"]),
                            (f"{n.id} ", pal["accent"]),
                            (f"({c.status})  ", pal["muted"]),
                            (c.text, pal["fg"]),
                            no_wrap=True,
                            overflow="ellipsis",
                        )
                        raw_len = display_width(lbl.plain)
                        lbl = truncate_rich_text(lbl, max_w)
                        opt_id = f"{n.id}::{opt_idx}"
                        detail.add_option(Option(lbl, id=opt_id))
                        if raw_len > max_w and hasattr(detail, "set_row_tooltip"):
                            detail.set_row_tooltip(opt_id, f"[{c.id}] {n.id} ({c.status})\n{c.text}")
                        opt_idx += 1

        if detail.option_count > 0:
            detail.highlighted = 0

    # ── note detail ──────────────────────────────────────────────────────────
    def _meta_text(self, note: Note, width: int | None = None) -> RenderableType:
        pal = self.pal
        dash = Text("—", pal["muted"])

        if note.confidence is None:
            conf = dash
        else:
            conf = self._bar(note.confidence, 6, pal["accent"]) + Text(f" {note.confidence:.2f}", pal["fg"])
            eff = note.effective_confidence()
            if eff is not None and abs(eff - note.confidence) >= 0.005:
                conf += Text(f" ({eff:.2f})", pal["muted"])

        half = Text(f"{note.half_life:g}d" if note.half_life else "—", pal["fg"])
        gov = Text(note.governance or "—", f"bold {self._status_color(note.governance)}")
        win_w = int(width) if width and width > 0 else (getattr(self.size, "width", 120) or 120)
        try:
            side_w = self.query_one("#note-meta", Static).content_size.width
        except Exception:
            side_w = 0
        if width is not None and ((width < 105 and side_w >= 26) or (width >= 105 and 0 < side_w <= 22)):
            side_w = 0
        if side_w <= 0:
            side_w = 20 if win_w < 105 else 32
        col2_w = max(10, side_w - 13)
        wrapped_title = wrap_multilingual_text(note.title, col2_w)
        if note.pinned:
            if display_width(f"{note.id} ★") <= col2_w:
                id_display = f"{note.id} ★"
            else:
                id_display = f"{note.id}\n★ Pinned"
        else:
            id_display = note.id

        rows: list[tuple[str, Text]] = [
            ("Note ID", Text(id_display, f"bold {pal['accent']}")),
            ("Title", Text(wrapped_title, f"bold {pal['fg']}")),
            ("Type", Text(f"{self._glyph(note)} {note.type}", pal["primary"])),
            ("Governance", gov),
            ("Confidence", conf),
            ("Half-life", half),
        ]
        if note.valence is not None:
            rows.append(("Valence", self._valence_bar(note.valence, half=4) + Text(f" {note.valence:+.2f}", pal["fg"])))
        else:
            tags_str = " ".join(f"#{t}" for t in sorted(note.tags))
            rows.append(("Tags", Text(tags_str, pal["primary"]) if tags_str else dash))
        rows.append(("Degree", Text(f"{len(note.links)} out · {len(self.vault.backlinks(note.id))} in", pal["fg"])))
        created_ts = self._resolve_note_created(note)
        created_val = (
            Text(datetime.fromtimestamp(created_ts).strftime("%Y-%m-%d"), pal["fg"])
            if created_ts > 0
            else dash
        )
        if note.mtime and note.mtime > 0:
            upd_date = datetime.fromtimestamp(note.mtime).strftime("%Y-%m-%d")
            rel_age = self._format_meta_rel_age(note.mtime)
            if rel_age and col2_w >= len(upd_date) + len(rel_age) + 3:
                updated_val = Text(upd_date, pal["fg"]) + Text(f" ({rel_age})", pal["muted"])
            else:
                updated_val = Text(upd_date, pal["fg"])
        else:
            updated_val = dash
        rows.append(("Created", created_val))
        rows.append(("Updated", updated_val))
        rows.append(("Commit", Text(note.commit or "—", pal["muted"])))

        grid = Table.grid(expand=True, padding=(0, 1, 0, 0))
        grid.add_column(style=pal["muted"], justify="left", width=11, no_wrap=True)
        grid.add_column(style=pal["fg"], ratio=1, no_wrap=False, overflow="fold")

        for lbl_s, val_t in rows:
            grid.add_row(lbl_s, val_t)

        if self._is_staging_note(note):
            banner = Text()
            banner.append("  [STAGING] ", f"bold {pal['warn']}")
            banner.append("Use Queue bar to Approve/Reject", pal["muted"])
            return Group(grid, banner)
        return grid

    def _claims_text(self, note: Note) -> Text:
        pal = self.pal
        out = Text()
        if not note.claims:
            return Text("  no claims", pal["muted"])
        for c in note.claims:
            active = c.status.lower() == "active"
            out.append(f" [{c.id}] ", f"bold {pal['warn']}")
            out.append(c.text + "\n", pal["fg"] if active else pal["muted"])
            out.append("      ")
            out.append(c.status, f"bold {self._status_color(c.status)}")
            if c.confidence is not None:
                out.append("  ·  conf ", pal["muted"])
                out.append_text(self._bar(c.confidence, 6, pal["accent"]))
                out.append(f" {c.confidence:.2f}", pal["fg"])
            if c.source:
                out.append(f"  ·  src {c.source}", pal["muted"])
            out.append("\n")
        return out

    def _link_row(self, arrow: str, target: str, link: Link, compact: bool = False) -> Text:
        pal = self.pal
        missing = target not in self.vault.notes
        if compact:
            name_w = 21
            out = Text(no_wrap=True, overflow="ellipsis")
            out.append(f"{arrow} ", pal["muted"])
            out.append(pad_cells(target, name_w), pal["error"] if missing else pal["accent"])
            if missing:
                out.append("  miss", pal["error"])
            else:
                out.append(f" {link.weight:>4.2f}", pal["fg"])
            return out
        name_w = 30
        out = Text(no_wrap=True, overflow="ellipsis")
        out.append(f" {arrow} ", pal["muted"])
        out.append(pad_cells(target, name_w), pal["error"] if missing else pal["accent"])
        out.append(pad_cells(link.relation, 16), pal["muted"])
        out.append_text(self._bar(link.weight, 10, pal["primary"]))
        out.append(f" {link.weight:.2f}", pal["fg"])
        if missing:
            out.append("  missing", pal["error"])
        return out

    def _stats_text(self, note: Note) -> Text:
        pal, v = self.pal, self.vault
        strength = sum(v.weight(note.id, n) for n in v.neighbors[note.id])
        outgoing = [l.weight for l in note.links.values()]
        out = Text()
        out.append(f"  strength   {strength:.2f}", pal["fg"])
        if outgoing:
            out.append(f"\n  avg out    {sum(outgoing) / len(outgoing):.2f}", pal["fg"])
            out.append(f"\n  strongest  {max(outgoing):.2f}", pal["fg"])
        return out

    def _tags_text(self, note: Note) -> Text:
        pal = self.pal
        if not note.tags:
            return Text("  —", style=pal["muted"])
        return Text("  " + "  ".join(f"#{t}" for t in sorted(note.tags)), style=pal["primary"])

    def _side_text(self, note: Note) -> Text:
        return self._stats_text(note)

    def action_step_calendar(self, delta: int) -> None:
        try:
            cal = self.query_one("#home-activity", ActivityCalendar)
            cal.step_month(delta)
            self.query_one("#home-activity-month", Static).update(cal.month_label())
            self.query_one("#btn-cal-next", _ActionChip).disabled = cal.is_current_month()
        except Exception:
            pass

    def action_open_day_activity(self, target_date: date) -> None:
        try:
            cal = self.query_one("#home-activity", ActivityCalendar)
            items = list(cal.activity.get(target_date, []))
        except Exception:
            items = list(collect_vault_daily_activity(self.vault).get(target_date, []))
        if not items:
            self.notify(f"No edited notes on {target_date.isoformat()}", severity="information")
            return
        self.push_screen(
            DayActivityModal(target_date, items, vault=self.vault),
            lambda nid: self.open_note(nid) if nid else None,
        )

    def _has_unsaved_editor_changes(self) -> bool:
        if not self.editing_note:
            return False
        try:
            ed = self.query_one("#note-editor", TextArea)
            return ed.text != self._edit_initial_text
        except Exception:
            return False

    def _note_header_text(self, note: Note | None) -> Text:
        pal = self.pal
        if note is None:
            return Text("—", style=pal["muted"])
        fpath = note.file or "(demo)"
        dirty = self._has_unsaved_editor_changes()
        try:
            sec_w = int(getattr(self.query_one("#sec-body", Static).size, "width", 0) or 0)
        except Exception:
            sec_w = 0
        if dirty:
            # Truncate path before appending '*' so the unsaved marker never clips off on narrow panes.
            max_path_w = max(10, (sec_w if sec_w > 0 else 28) - 2)
            disp_path = truncate_cells(fpath, max_path_w)
            return Text.assemble(
                (disp_path, f"bold {pal['fg']}"),
                (" *", f"bold {pal['warn']}"),
                no_wrap=True,
                overflow="ellipsis",
            )
        return Text(fpath, style=f"bold {pal['fg']}", no_wrap=True, overflow="ellipsis")

    def _update_note_body_header(self, note: Note | None) -> None:
        try:
            sec_b = self.query_one("#sec-body", Static)
            sec_b.update(self._note_header_text(note))
            fpath = (note.file or "(demo)") if note is not None else ""
            sec_b.tooltip = fpath if len(fpath) > 36 else None
        except Exception:
            pass
        try:
            ebadge = self.query_one("#note-editing-badge", Static)
            editing = bool(self.editing_note)
            previewing = bool(editing and self.previewing_note)
            lbl = "PREVIEW" if previewing else ("EDITING" if editing else "File")
            is_light = not self.current_theme.dark
            badge_fg = "#FFFFFF" if (previewing and is_light) else "#000000"
            ebadge.update(Text(lbl, style=f"bold {badge_fg}", no_wrap=True))
            ebadge.set_class(previewing, "-preview")
            ebadge.set_class(editing and not previewing, "-editing")
            ebadge.set_class(not editing, "-file")
            ebadge.display = True
        except Exception:
            pass

    def _prepare_markdown_body(self, raw_body: str) -> str:
        """Convert non-code OKF wikilinks into clickable Markdown links while keeping code verbatim."""
        body_parts: list[str] = []
        norm = (raw_body or "").replace("\r\n", "\n").replace("\r", "\n")
        for is_code, seg in split_markdown_code_segments(norm):
            if is_code:
                body_parts.append(seg)
            else:
                def _wiki_repl(m: re.Match[str]) -> str:
                    target = m.group(1).strip()
                    inner = m.group(0)[2:-2]
                    label = inner.split("|", 1)[1].strip() if "|" in inner else target
                    return f"[{label or target}](<wiki:{target}>)"

                body_parts.append(WIKILINK.sub(_wiki_repl, seg))
        return "".join(body_parts)

    def _show_note(self, note: Note) -> None:
        pal, v = self.pal, self.vault
        self.query_one("#note-meta", Static).update(self._meta_text(note))
        self._update_note_body_header(note)
        has_claims = bool(note.claims)
        show_claims = has_claims and ((not self.editing_note) or self.previewing_note)
        self.query_one("#sec-claims").display = show_claims
        self.query_one("#note-claims").display = show_claims
        if has_claims:
            self.query_one("#note-claims", Static).update(self._claims_text(note))

        narrow_side = (getattr(self.size, "width", 120) or 120) < 105
        link_tip_thresh = 14 if narrow_side else 21

        links = self.query_one("#note-links", OptionList)
        links.clear_options()
        for link in sorted(note.links.values(), key=lambda l: -l.weight):
            links.add_option(Option(self._link_row("→", link.target, link, compact=True), id=link.target))
            if len(link.target) > link_tip_thresh and hasattr(links, "set_row_tooltip"):
                tgt_note = v.notes.get(link.target)
                tgt_title = tgt_note.title if tgt_note else "(missing)"
                links.set_row_tooltip(link.target, f"{link.target}\n{tgt_title}\n→ {link.relation} · {link.weight:.2f}")
        if not note.links:
            links.add_option(Option(Text("  no outgoing links", pal["muted"]), disabled=True))
        else:
            links.highlighted = 0

        back = self.query_one("#note-back", OptionList)
        back.clear_options()
        for src, link in v.incoming(note.id):
            back.add_option(Option(self._link_row("←", src, link, compact=True), id=src))
            if len(src) > link_tip_thresh and hasattr(back, "set_row_tooltip"):
                src_note = v.notes.get(src)
                src_title = src_note.title if src_note else src
                back.set_row_tooltip(src, f"{src}\n{src_title}\n← {link.relation} · {link.weight:.2f}")
        if not v.incoming(note.id):
            back.add_option(Option(Text("  no backlinks", pal["muted"]), disabled=True))
        else:
            back.highlighted = 0

        body = self._prepare_markdown_body(note.body)
        self.query_one("#note-body", Markdown).update(body or "_empty_")
        try:
            self.query_one(LocalGraphView).current_note = note.id
        except Exception:
            pass
        self.query_one("#note-side-info", Static).update(self._stats_text(note))
        try:
            self.query_one("#note-tags", Static).update(self._tags_text(note))
        except Exception:
            pass
        try:
            self.query_one("#note-side", VerticalScroll).scroll_home(animate=False)
        except Exception:
            pass
        self._update_note_action_bars()
        self._update_graph_action_bar()
        if self.is_mounted:
            self.refresh_bindings()
            try:
                self.screen._refresh_layout()
            except Exception:
                pass

    @staticmethod
    def _is_staging_note(note: Note | None) -> bool:
        if note is None:
            return False
        gov = (note.governance or "").lower()
        return note.group == STAGING or gov in ("staging", "pending", "draft", "candidate")

    def _staging_queue(self) -> list[Note]:
        q = [n for n in self.vault.notes.values() if self._is_staging_note(n)]
        q.sort(key=lambda n: n.id)
        return q

    def _update_note_action_bars(self, width: int | None = None) -> None:
        w = int(width) if width and width > 0 else (getattr(self.size, "width", 120) or 120)
        try:
            tree_disp = bool(self.query_one("#file-tree").display)
        except Exception:
            tree_disp = True
        try:
            side_disp = bool(self.query_one("#note-side").display)
        except Exception:
            side_disp = not (w < 118)
        tree_w = (22 if w < 105 else 30) if tree_disp else 0
        side_w = (24 if w < 105 else 36) if side_disp else 0
        pad_w = 2 if w < 105 else 6
        avail_w = w - tree_w - side_w - pad_w
        compact_actions = avail_w < 78
        compact_stage = avail_w < 64
        has_note = self.current is not None and self.current in self.vault.notes
        cur_note = self.vault.notes.get(self.current or "") if has_note else None

        try:
            self.query_one("#note-actions-bar").display = not self.editing_note
        except Exception:
            pass
        try:
            self.query_one("#editor-format-bar").display = bool(self.editing_note and not self.previewing_note)
        except Exception:
            pass
        try:
            self.query_one("#editor-find-bar").display = bool(self.editing_note and not self.previewing_note and self._find_bar_open)
        except Exception:
            pass
        try:
            self.query_one("#editor-actions-bar").display = self.editing_note
        except Exception:
            pass

        show_ed_tools = bool(self.editing_note and not self.previewing_note)
        for cid in ("#btn-editor-undo", "#btn-editor-redo", "#btn-editor-find"):
            try:
                w = self.query_one(cid, _ActionChip)
                w.display = show_ed_tools
                if cid == "#btn-editor-find":
                    w.set_class(bool(self._find_bar_open), "-active")
            except Exception:
                pass

        compact_fmt = avail_w < 55
        try:
            for cid, full_lbl, short_lbl in (
                ("#btn-fmt-link", "Link", "Lnk"),
                ("#btn-fmt-list", "List", "•"),
                ("#btn-fmt-code", "Code", "</>"),
                ("#btn-fmt-quote", "Quote", ">"),
                ("#btn-fmt-hr", "HR", "—"),
                ("#btn-fmt-table", "Table", "Tbl"),
                ("#btn-fmt-claim", "+Claim", "Clm"),
            ):
                self.query_one(cid, _ActionChip).set_label(short_lbl if compact_fmt else full_lbl)
        except Exception:
            pass

        try:
            btn_ptop = self.query_one("#btn-editor-preview-top", _ActionChip)
            btn_pbot = self.query_one("#btn-editor-preview-bottom", _ActionChip)
            show_top = bool(self.editing_note and avail_w >= 48)
            show_bot = bool(self.editing_note and avail_w < 48)
            prev_lbl = "Edit" if self.previewing_note else ("Prev" if avail_w < 42 else "Preview")
            focused_cur = getattr(self, "focused", None)
            btn_ptop.set_label(prev_lbl)
            btn_pbot.set_label(prev_lbl)
            btn_ptop.set_class(bool(self.previewing_note), "-active")
            btn_pbot.set_class(bool(self.previewing_note), "-active")
            btn_ptop.display = show_top
            btn_pbot.display = show_bot
            if focused_cur is btn_ptop and not show_top and show_bot:
                btn_pbot.focus(scroll_visible=False)
            elif focused_cur is btn_pbot and not show_bot and show_top:
                btn_ptop.focus(scroll_visible=False)
        except Exception:
            pass

        try:
            btn_back = self.query_one("#btn-note-back", _ActionChip)
            btn_back.disabled = self._nav_index <= 0
            btn_fwd = self.query_one("#btn-note-forward", _ActionChip)
            btn_fwd.disabled = self._nav_index >= len(self._nav_history) - 1

            btn_edit = self.query_one("#btn-note-edit", _ActionChip)
            btn_edit.disabled = not has_note
            btn_edit.set_label("Edit")

            btn_ext = self.query_one("#btn-note-ext-edit", _ActionChip)
            btn_ext.disabled = not has_note
            btn_ext.set_label("Ext" if compact_actions else "External")

            btn_pin = self.query_one("#btn-note-pin", _ActionChip)
            btn_pin.disabled = not has_note
            is_pinned = bool(cur_note and cur_note.pinned)
            btn_pin.set_class(is_pinned, "-active")
            btn_pin.set_label(("Unpin" if compact_actions else "★ Unpin") if is_pinned else ("Pin" if compact_actions else "★ Pin"))

            btn_ai = self.query_one("#btn-note-ai", _ActionChip)
            btn_ai.disabled = not has_note
            btn_ai.set_label("AI" if compact_actions else "AI Workbench")

            btn_hist = self.query_one("#btn-note-history", _ActionChip)
            btn_hist.disabled = not has_note
            btn_hist.set_label("Hist" if compact_actions else "History")

            btn_del = self.query_one("#btn-note-delete", _ActionChip)
            btn_del.disabled = not has_note
            btn_del.set_label("Del" if compact_actions else "Delete")

            btn_ed_ext = self.query_one("#btn-editor-ext-edit", _ActionChip)
            btn_ed_ext.disabled = not has_note
            btn_ed_ext.set_label("Ext" if compact_actions else "Open External")
        except Exception:
            pass

        try:
            sbar = self.query_one("#staging-queue-bar")
            queue = self._staging_queue()
            undo_avail = bool(self._gov_undo_stack)
            in_staging = self._is_staging_note(cur_note)
            show_stage = (not self.editing_note) and in_staging
            had_stage_focus = bool(
                self.focused is not None
                and (self.focused is sbar or sbar in getattr(self.focused, "ancestors", ()))
            )
            sbar.display = show_stage
            if show_stage:
                pal = self.pal
                q_ids = [n.id for n in queue]
                in_q = self.current in q_ids
                pos = (q_ids.index(self.current) + 1) if in_q else 0
                status = self.query_one("#staging-queue-status", Static)
                if compact_stage:
                    status.update(Text.assemble(("◌ ", pal["warn"]), (f"{pos}/{len(queue)}", f"bold {pal['fg']}")))
                else:
                    status.update(
                        Text.assemble(
                            ("◌ Queue ", pal["warn"]),
                            (f"({pos}/{len(queue)})" if queue else "(0)", f"bold {pal['fg']}"),
                        )
                    )
                can_step = len(queue) > 1 or (len(queue) == 1 and not in_q)
                btn_prev = self.query_one("#btn-stage-prev", _ActionChip)
                btn_next = self.query_one("#btn-stage-next", _ActionChip)
                btn_prev.set_label("◂" if compact_stage else "◂ Prev")
                btn_next.set_label("▸" if compact_stage else "Next ▸")
                btn_prev.disabled = not can_step
                btn_next.disabled = not can_step

                self.query_one("#btn-stage-approve", _ActionChip).disabled = not in_staging
                self.query_one("#btn-stage-reject", _ActionChip).disabled = not in_staging
                self.query_one("#btn-stage-undo", _ActionChip).disabled = not undo_avail
                if had_stage_focus and getattr(self.focused, "disabled", False):
                    approve_btn = self.query_one("#btn-stage-approve", _ActionChip)
                    fallback = approve_btn if not approve_btn.disabled else self.query_one("#btn-note-edit", _ActionChip)
                    if not fallback.disabled:
                        fallback.focus(scroll_visible=False)
            elif had_stage_focus:
                edit_btn = self.query_one("#btn-note-edit", _ActionChip)
                fallback = edit_btn if not edit_btn.disabled else self.query_one("#btn-note-new", _ActionChip)
                fallback.focus(scroll_visible=False)
        except Exception:
            pass

    def _update_graph_action_bar(self) -> None:
        try:
            gv = self.query_one(GraphView)
            btn_color = self.query_one("#btn-graph-color", _ActionChip)
            btn_color.update(f"Color: {gv.color_by}")
            btn_color.set_class(gv.color_by != "type", "-active")

            btn_focus = self.query_one("#btn-graph-focus", _ActionChip)
            btn_focus.update(f"Focus: {'on' if gv.focus_mode else 'off'}")
            btn_focus.set_class(bool(gv.focus_mode), "-active")

            btn_d_dec = self.query_one("#btn-graph-depth-dec", _ActionChip)
            btn_d_inc = self.query_one("#btn-graph-depth-inc", _ActionChip)
            btn_d_dec.disabled = not gv.focus_mode
            btn_d_inc.disabled = not gv.focus_mode
            try:
                lbl_d = self.query_one("#lbl-graph-depth", Static)
                lbl_d.set_class(not gv.focus_mode, "-dim")
            except Exception:
                pass
            val_d = self.query_one("#graph-depth-val", Static)
            val_d.update(str(gv.depth))
            val_d.set_class(not gv.focus_mode, "-dim")
            val_d.set_class(bool(gv.focus_mode), "-active")

            val_wt = self.query_one("#graph-weight-val", Static)
            wt_clean = 0.0 if gv.min_weight == 0.0 else gv.min_weight
            val_wt.update(f"{wt_clean:.1f}")
            val_wt.set_class(bool(gv.min_weight > 0), "-active")

            btn_map = self.query_one("#btn-graph-minimap", _ActionChip)
            btn_map.update(f"Minimap: {'on' if gv.show_minimap else 'off'}")
            btn_map.set_class(bool(gv.show_minimap), "-active")
        except Exception:
            pass

    def _update_graph_info(self) -> None:
        try:
            g = self.query_one(GraphView)
            info_widget = self.query_one("#graph-info", Static)
        except Exception:
            return
        pal, v = self.pal, self.vault
        s = g.stats
        info = Text()

        vis, tot = s["visible"], s["total"]
        info.append("GRAPH\n", f"bold {pal['muted']}")
        info.append(f"  {vis:,} / {tot:,} nodes", f"bold {pal['fg']}")
        if g.show_debug:
            if s["settled"]:
                info.append(f" · [OK] {s['steps']} st · {s['elapsed']:.1f}s\n", pal["accent"])
            else:
                info.append(f" · ◌ {s['steps']} st · {s['step_ms']:.0f}ms\n", pal["warn"])
            rcol = pal["accent"] if s["render_ms"] < 50 else pal["warn"] if s["render_ms"] < 150 else pal["error"]
            info.append(f"  render {s['render_ms']:.0f} ms · {s['edges']} edges\n", rcol)
        else:
            info.append("\n")

        info.append("  ◆ ent  ● con  ▲ evt\n  ■ plc  ▸ prc  ◈ clm\n  ◇ src  ◎ qst  ○ not\n", pal["muted"])

        if g.selected in v.notes:
            note = v.notes[g.selected]
            side_w = max(16, (getattr(info_widget.size, "width", 26) or 26) - 2)
            info.append("Selected\n", f"bold {pal['muted']}")
            title_s = truncate_cells(note.title, max(10, side_w - 3))
            info.append(f"{self._glyph(note)} {title_s}\n", f"bold {pal['accent']}")
            info.append(f"  {truncate_cells(note.id, max(10, side_w - 2))}\n", pal["muted"])
            if note.confidence is not None:
                info.append("  conf ", pal["muted"])
                info.append_text(self._bar(note.confidence, 6, pal["accent"]))
                info.append(f" {note.confidence:.2f} · ", pal["fg"])
            else:
                info.append("  ", pal["muted"])
            info.append(f"{len(note.links)}↗ {len(v.backlinks(note.id))}↙\n", pal["muted"])

            info.append("Strongest links\n", f"bold {pal['muted']}")
            name_w = max(8, side_w - 8)
            for other in sorted(v.neighbors[note.id], key=lambda n: -v.weight(note.id, n))[:3]:
                link = v.link(note.id, other)
                info.append(f"  {pad_cells(other, name_w)} ", pal["fg"])
                info.append(f"{link.weight:.2f}\n", pal["primary"])
        info_widget.update(info)
        try:
            sel_tags = list(self.query_one("#tag-filter", SelectionList).selected)
            btn_clr = self.query_one("#btn-clear-tags", _ActionChip)
            btn_clr.disabled = not bool(sel_tags)
            btn_clr.update(f"Clear Tags ({len(sel_tags)})" if sel_tags else "Clear Tags")
        except Exception:
            pass
        self._update_graph_action_bar()

    def open_note(self, nid: str, force: bool = False) -> None:
        note = self.vault.notes.get(nid)
        if note is None:
            self.notify(f"ยังไม่มีโน้ต “{nid}”", severity="warning")
            return
        if not force and self._has_unsaved_editor_changes():
            cur_note = self.vault.notes.get(self.current or "")
            lbl = cur_note.title if cur_note else (self.current or "current note")

            def _confirm_switch(confirmed: bool | None) -> None:
                if confirmed:
                    self.open_note(nid, force=True)
                elif self.editing_note:
                    try:
                        target = self.query_one("#note-body") if self.previewing_note else self.query_one("#note-editor", TextArea)
                        target.focus()
                    except Exception:
                        pass

            self.push_screen(
                ConfirmActionModal(
                    title="Discard Unsaved Changes",
                    message=f"Discard unsaved edits in “{lbl}” and open “{note.title}”?",
                    confirm_label="Discard & Open",
                    confirm_variant="error",
                ),
                _confirm_switch,
            )
            return

        self._set_heading_picker_open(False)
        self._set_find_bar_open(False, refocus_editor=False)
        self._edit_initial_text = ""
        self._last_dirty_flag = False
        if self.previewing_note:
            self.previewing_note = False
        if self.editing_note:
            self.editing_note = False

        if not self._is_navigating_history:
            if 0 <= self._nav_index < len(self._nav_history):
                self._nav_history = self._nav_history[: self._nav_index + 1]
            if not self._nav_history or self._nav_history[-1] != nid:
                self._nav_history.append(nid)
                self._nav_index = len(self._nav_history) - 1

        self.current = nid
        self._show_note(note)
        try:
            self.query_one("#note-main", VerticalScroll).scroll_home(animate=False)
        except Exception:
            pass
        graph = self.query_one(GraphView)
        graph.anchor = graph.selected = nid
        if self.page == "notes":
            self._render_topbar()
        self.action_page("notes")

    # ── actions ──────────────────────────────────────────────────────────────
    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if not self.is_mounted:
            return action not in (
                "approve_staging", "reject_staging", "undo_governance", "toggle_pinned",
                "toggle_left_sidebar", "toggle_right_sidebar", "save_note", "external_edit",
                "toggle_editor_preview",
                "prev_index_tab", "next_index_tab", "open_index_selection", "clear_tags",
                "open_note_history", "delete_note",
            )
        focused = getattr(self, "focused", None)
        if isinstance(focused, (Input, TextArea)) and action in (
            "ai_assistant", "open_note_history", "open_recycle_bin", "delete_note",
        ):
            return False
        if action in ("save_note", "toggle_editor_preview"):
            return self.page == "notes" and self.editing_note
        if action in ("ai_assistant", "open_recycle_bin"):
            return not self.editing_note
        if action == "external_edit":
            return self.page == "notes"
        if action in (
            "toggle_pinned", "toggle_left_sidebar", "toggle_right_sidebar",
            "approve_staging", "reject_staging", "undo_governance",
            "open_note_history", "delete_note",
        ):
            return self.page == "notes" and not self.editing_note
        if action in ("prev_index_tab", "next_index_tab", "open_index_selection"):
            if self.page != "tags":
                return False
        if action == "clear_tags":
            if self.page != "graph":
                return False
        return True

    def action_quit(self) -> None:
        if self.editing_note:
            self.notify("กำลังแก้ไขโน้ตอยู่ กด Save เพื่อบันทึก หรือ Cancel เพื่อยกเลิกก่อนออก", severity="warning")
            return
        self.exit()

    def action_focus_search(self) -> None:
        if self.page == "home":
            self.query_one("#home-search", Input).focus()
        elif self.page == "graph":
            self.query_one("#graph-search", Input).focus()
        else:
            self.action_command_palette()

    def action_toggle_graph_debug(self) -> None:
        if self.page != "graph":
            self.action_page("graph")
        self.query_one(GraphView).action_toggle_debug()

    def validate_page(self, name: str) -> str:
        if name == "index":
            return "tags"
        return name

    def action_page(self, name: str) -> None:
        if name == "index":
            name = "tags"
        self.page = name

    def watch_page(self, name: str) -> None:
        if not self.is_mounted:
            return
        if name == "index":
            name = "tags"
        self.query_one(ContentSwitcher).current = name
        if name == "notes" and self.current is None and self.vault.notes:
            g = self.query_one(GraphView)
            self.current = g.selected or next(iter(self.vault.notes))
            self._show_note(self.vault.notes[self.current])
        elif name == "graph":
            gv = self.query_one(GraphView)
            if gv._auto_fit:
                self.call_after_refresh(gv.action_fit)
        elif name == "tags":
            self.call_after_refresh(self._fit_index_table_columns)
        self._apply_responsive_chrome()
        self._render_topbar()
        self.refresh_bindings()
        if name == "home":
            self._build_home()
        else:
            try:
                inp = self.query_one("#home-search", Input)
                inp.value = ""
                ol = self.query_one("#home-search-results", OptionList)
                ol.clear_options()
                ol.display = False
            except Exception:
                pass
        if name == "notes":
            if self.current in self.vault.notes and not self.editing_note:
                try:
                    self.query_one("#note-meta", Static).update(self._meta_text(self.vault.notes[self.current]))
                except Exception:
                    pass
            try:
                self.query_one("#note-main", VerticalScroll).scroll_home(animate=False)
            except Exception:
                pass
            try:
                if self.editing_note:
                    focus_target: Widget = (
                        self.query_one("#note-body")
                        if self.previewing_note
                        else self.query_one("#note-editor", TextArea)
                    )
                else:
                    edit_btn = self.query_one("#btn-note-edit", _ActionChip)
                    focus_target = edit_btn if not edit_btn.disabled else self.query_one("#btn-note-new", _ActionChip)
                focus_target.focus(scroll_visible=False)
            except Exception:
                pass
        else:
            target = {"home": "#recent", "graph": "#graph-view", "tags": "#tag-table"}.get(name, "#tag-table")
            self.query_one(target).focus(scroll_visible=(name != "home"))
        if name != "home":
            self._schedule_toggle_reposition()
        if self.is_mounted:
            try:
                self.screen._refresh_layout()
            except Exception:
                pass

    def watch_editing_note(self, editing: bool) -> None:
        try:
            note_main = self.query_one("#note-main", VerticalScroll)
        except Exception:
            return
        self._set_heading_picker_open(False)
        if not editing:
            self._set_find_bar_open(False, refocus_editor=False)
            self._edit_initial_text = ""
            self._last_dirty_flag = False
            note_main.remove_class("previewing")
            if self.previewing_note:
                self.previewing_note = False
        note = self.vault.notes.get(self.current or "")
        has_claims = bool(note and note.claims)
        show_body = (not editing) or bool(self.previewing_note)
        try:
            self.query_one("#note-body").display = show_body
        except Exception:
            pass
        try:
            self.query_one("#editor-format-bar").display = bool(editing and not self.previewing_note)
        except Exception:
            pass
        try:
            self.query_one("#note-editor").display = bool(editing and not self.previewing_note)
        except Exception:
            pass
        for sel in ("#sec-claims", "#note-claims"):
            try:
                self.query_one(sel).display = (not editing) and has_claims
            except Exception:
                pass
        if editing:
            self._editor_last_selection = None
            note_main.add_class("editing")
            ed = self.query_one("#note-editor", TextArea)
            if self.previewing_note:
                self._render_editor_preview()
                self.query_one("#note-body").focus(scroll_visible=False)
            else:
                ed.focus()
        else:
            note_main.remove_class("editing")
            note_main.remove_class("previewing")
            try:
                ed = self.query_one("#note-editor", TextArea)
                if self.focused is ed:
                    note_main.focus()
            except Exception:
                pass
        if note is not None:
            self.query_one("#note-meta", Static).update(self._meta_text(note))
        self._update_note_body_header(note)
        self._update_note_action_bars()
        if self.is_mounted:
            self.refresh_bindings()
            try:
                self.screen._refresh_layout()
            except Exception:
                pass

    def _guard_active_edit(self, context: str) -> bool:
        """Warn and block vault-switching/modal actions while in-app Markdown editor is open."""
        if self.editing_note:
            self.notify(f"Save or cancel unsaved note edits before {context}.", severity="warning")
            return True
        return False

    def _render_editor_preview(self) -> None:
        """Render current unsaved `#note-editor` draft into `#note-body` & `#note-claims`."""
        try:
            raw = self.query_one("#note-editor", TextArea).text
        except Exception:
            return
        note = self.vault.notes.get(self.current or "")
        draft = parse_note_content(
            raw,
            note.id if note else "draft",
            file_rel=(note.file if note else ""),
            existing=note,
            preserve_missing_from_existing=False,
        )
        body = self._prepare_markdown_body(draft.body)
        try:
            self.query_one("#note-body", Markdown).update(body or "_empty_")
        except Exception:
            pass
        has_claims = bool(draft.claims)
        try:
            self.query_one("#sec-claims").display = has_claims
            claims_w = self.query_one("#note-claims", Static)
            claims_w.display = has_claims
            if has_claims:
                claims_w.update(self._claims_text(draft))
        except Exception:
            pass

    def watch_previewing_note(self, previewing: bool) -> None:
        if previewing and not self.editing_note:
            self.previewing_note = False
            return
        self._set_heading_picker_open(False)
        try:
            note_main = self.query_one("#note-main", VerticalScroll)
            ed = self.query_one("#note-editor", TextArea)
            fbar = self.query_one("#editor-format-bar")
            body_w = self.query_one("#note-body")
        except Exception:
            return
        note = self.vault.notes.get(self.current or "")
        if previewing:
            self._set_find_bar_open(False, refocus_editor=False)
            self._editor_saved_cursor = tuple(getattr(ed, "cursor_location", (0, 0)) or (0, 0))
            self._editor_saved_scroll_y = float(getattr(ed, "scroll_y", 0.0) or 0.0)
            note_main.add_class("previewing")
            ed.display = False
            fbar.display = False
            body_w.display = True
            self._render_editor_preview()
            try:
                note_main.scroll_home(animate=False)
            except Exception:
                pass
            try:
                body_w.focus(scroll_visible=False)
            except Exception:
                pass
        else:
            note_main.remove_class("previewing")
            if self.editing_note:
                body_w.display = False
                for sel in ("#sec-claims", "#note-claims"):
                    try:
                        self.query_one(sel).display = False
                    except Exception:
                        pass
                fbar.display = True
                ed.display = True
                try:
                    doc = ed.document
                    max_r = max(0, doc.line_count - 1)
                    r = max(0, min(self._editor_saved_cursor[0], max_r))
                    line_txt = doc.get_line(r) if doc.line_count else ""
                    c = max(0, min(self._editor_saved_cursor[1], len(line_txt)))
                    ed.cursor_location = (r, c)
                    ed.focus()
                    ed.scroll_y = self._editor_saved_scroll_y
                except Exception:
                    try:
                        ed.focus()
                    except Exception:
                        pass
        self._update_note_body_header(note)
        self._update_note_action_bars()
        if self.is_mounted:
            self.refresh_bindings()
            try:
                self.screen._refresh_layout()
            except Exception:
                pass

    def action_help(self) -> None:
        self.push_screen(HelpModal())

    def action_open_settings(self) -> None:
        """Open Settings modal (Theme, AI profiles, Vault profiles, Recycle Bin)."""
        self.push_screen(SettingsModal())

    def _clear_note_panel(self) -> None:
        pal = self.pal
        self.current = None
        try:
            self.query_one("#note-meta", Static).update(
                Text("(Vault has no notes — use + New to create or Trash for Recycle Bin)", style=pal["muted"])
            )
            self._update_note_body_header(None)
            self.query_one("#sec-claims").display = False
            self.query_one("#note-claims").display = False
            links = self.query_one("#note-links", OptionList)
            links.clear_options()
            links.add_option(Option(Text("  no outgoing links", pal["muted"]), disabled=True))
            back = self.query_one("#note-back", OptionList)
            back.clear_options()
            back.add_option(Option(Text("  no backlinks", pal["muted"]), disabled=True))
            self.query_one("#note-body", Markdown).update("_Vault is empty._")
            try:
                self.query_one(LocalGraphView).current_note = ""
            except Exception:
                pass
            self.query_one("#note-side-info", Static).update(Text("  —", style=pal["muted"]))
            try:
                self.query_one("#note-tags", Static).update(Text("  —", style=pal["muted"]))
            except Exception:
                pass
            self._update_note_action_bars()
            if self.is_mounted:
                self.refresh_bindings()
        except Exception:
            pass

    def open_note_editor_with_draft(self, note: Note, draft_markdown: str, label: str = "Draft") -> None:
        """Load AI draft or revision content into the in-app Markdown editor until saved or cancelled."""
        if note.id not in self.vault.notes:
            self.notify(f"Note '{note.id}' is not in the vault.", severity="warning")
            return
        if self.editing_note and self.current != note.id and self._has_unsaved_editor_changes():
            self.notify("Save or cancel unsaved note edits before opening a draft for another note.", severity="warning")
            return
        self.current = note.id
        if self.page != "notes":
            self.action_page("notes")
        self._show_note(self.vault.notes[note.id])
        self._edit_start_mtime = None
        if self.vault.root and note.file:
            path = self.vault.root / note.file
            if path.exists():
                self._edit_start_mtime = path.stat().st_mtime
        base = self.screen_stack[0] if self.screen_stack else self
        ed = base.query_one("#note-editor", TextArea)
        baseline_disk = dump_note_markdown(note, self.vault.root)
        self._edit_initial_text = baseline_disk
        ed.load_text(draft_markdown)
        self._last_dirty_flag = draft_markdown != baseline_disk
        self._set_heading_picker_open(False)
        self._set_find_bar_open(False, refocus_editor=False)
        if self.previewing_note:
            self.previewing_note = False
        self._editor_last_selection = None
        self.editing_note = True
        ed.focus()
        self.notify(f"Loaded {label} into editor — use Save or Cancel below", severity="information")

    def action_ai_assistant(self) -> None:
        """Launch the AI Workbench modal for the currently active note."""
        if self._guard_active_edit("opening AI Workbench"):
            return
        nid = self.current or (next(iter(self.vault.notes)) if self.vault.notes else None)
        if not nid or nid not in self.vault.notes:
            self.notify("No note selected or vault is empty. Open Trash to inspect deleted notes.", severity="warning")
            return
        note = self.vault.notes[nid]
        self.push_screen(AIAssistantModal(note=note, vault=self.vault, initial_tab=1))

    def action_open_note_history(self) -> None:
        """Launch the AI Workbench directly on Tab 4 (Note Revision History & Rollback)."""
        if self._guard_active_edit("opening Note History"):
            return
        nid = self.current or (next(iter(self.vault.notes)) if self.vault.notes else None)
        if not nid or nid not in self.vault.notes:
            self.notify("No note selected or vault is empty.", severity="warning")
            return
        note = self.vault.notes[nid]
        self.push_screen(AIAssistantModal(note=note, vault=self.vault, initial_tab=4))

    def action_open_recycle_bin(self) -> None:
        """Open the Vault Recycle Bin modal from any screen (works on empty vaults)."""
        if self._guard_active_edit("opening Recycle Bin"):
            return
        def _on_close(changed: bool | None) -> None:
            if not changed:
                self._render_topbar()
                return
            self._sync_scan_mtime()
            try:
                self.query_one(GraphView).set_vault(self.vault)
            except Exception:
                pass
            if self.current not in self.vault.notes:
                self.current = next(iter(self.vault.notes), None)
            self._rebuild_all()
            if self.current is None:
                self._clear_note_panel()

        self.push_screen(RecycleBinModal(vault=self.vault), _on_close)

    def action_delete_note(self) -> None:
        """Soft-delete the currently active note into .schemarin/trash/ after confirmation."""
        if self.editing_note or not self.current or self.current not in self.vault.notes:
            return
        note = self.vault.notes[self.current]

        def _confirm_delete(confirmed: bool | None) -> None:
            if not confirmed or note.id not in self.vault.notes:
                return
            current_note = self.vault.notes[note.id]
            move_note_to_trash(self.vault, current_note, reason="deleted")
            self._sync_scan_mtime()
            if self.current == note.id:
                self.current = next(iter(self.vault.notes), None)
            try:
                self.query_one(GraphView).set_vault(self.vault)
            except Exception:
                pass
            self._rebuild_all()
            if self.current is None:
                self._clear_note_panel()
            self.notify(f"Moved “{note.id}” to Recycle Bin (open Trash to restore)", severity="warning")

        self.push_screen(
            ConfirmActionModal(
                title="Move Note to Recycle Bin",
                message=(
                    f"Move “{note.title}” ({note.id}) to .schemarin/trash/?\n"
                    "You can restore or permanently purge it anytime via Trash."
                ),
                confirm_label="Move to Trash",
                confirm_variant="error",
            ),
            _confirm_delete,
        )

    def action_open_ai_profiles(self) -> None:
        """Open AI Provider & Profile Settings modal and refresh the footer badge on change."""
        def _after_profile(changed: bool | None) -> None:
            if changed:
                if callable(clear_analysis_cache):
                    clear_analysis_cache()
                try:
                    self.query_one(VaultFooter).refresh_ai_badge()
                except Exception:
                    pass

        self.push_screen(AIProfileModal(vault=self.vault), _after_profile)

    def _after_vault_mutation(
        self,
        preferred_note_id: str | None = None,
        renamed_pair: tuple[str, str] | None = None,
    ) -> None:
        if renamed_pair:
            old_id, new_id = renamed_pair
            if old_id and new_id and old_id != new_id:
                self._nav_history = [new_id if x == old_id else x for x in self._nav_history]
                if callable(clear_analysis_cache):
                    clear_analysis_cache(old_id)
        self._sync_scan_mtime()
        if preferred_note_id and preferred_note_id in self.vault.notes:
            self.current = preferred_note_id
        elif self.current not in self.vault.notes:
            self.current = next(iter(self.vault.notes), None)
        try:
            self.query_one(GraphView).set_vault(self.vault)
        except Exception:
            pass
        self._rebuild_all()
        if self.current is None:
            self._clear_note_panel()

    def action_open_refactor(self, initial_tab: int = 1) -> None:
        """Open the Deterministic Cross-Vault Refactor modal."""
        if self._guard_active_edit("refactoring vault IDs"):
            return
        modal = RefactorModal(self.vault, initial_note_id=self.current, initial_tab=initial_tab)

        def _after_refactor(changed: bool | None) -> None:
            if not changed:
                return
            self._after_vault_mutation(
                modal.selected_note_after,
                renamed_pair=getattr(modal, "renamed_pair", None),
            )

        self.push_screen(modal, _after_refactor)

    def action_undo_refactor(self) -> None:
        """Revert the latest deterministic cross-vault refactor transaction."""
        if self._guard_active_edit("undoing vault refactor"):
            return
        if undo_last_refactor is None:
            return
        res = undo_last_refactor(self.vault)
        if not res.ok:
            self.notify(res.error, severity="warning")
            return
        pref = res.new_id if res.action == "undo_rename_id" and res.new_id else self.current
        rpair = (res.old_id, res.new_id) if (res.action == "undo_rename_id" and res.old_id and res.new_id) else None
        self._after_vault_mutation(pref, renamed_pair=rpair)
        self.notify(f"[OK] Reverted refactor: restored {res.modified_files} file(s)")

    def action_open_semantic_search(self) -> None:
        """Open Opt-In Semantic & Hybrid Search modal."""
        def _after_search(chosen_id: str | None) -> None:
            if chosen_id and chosen_id in self.vault.notes:
                self.open_note(chosen_id)

        self.push_screen(SemanticSearchModal(self.vault), _after_search)

    def action_toggle_theme(self) -> None:
        self.theme = "vault-light" if self.theme == "vault-dark" else "vault-dark"
        self._rebuild_all()
        self.query_one(GraphView).refresh()

    def action_unfocus(self) -> None:
        if self.editing_note and self._heading_picker_open:
            self._set_heading_picker_open(False)
            try:
                self.query_one("#note-editor", TextArea).focus()
            except Exception:
                pass
        elif self.editing_note and self._find_bar_open:
            self.action_close_editor_find()
        elif self.editing_note and self.previewing_note:
            self.previewing_note = False
        elif self.editing_note:
            self.action_cancel_edit()
        else:
            self.set_focus(None)

    def action_reload(self, silent: bool = False) -> None:
        if self.vault.root is None:
            if not silent:
                self.notify("demo vault ไม่มีไฟล์ให้ reload")
            return
        if self.editing_note:
            if self._has_unsaved_editor_changes():
                if not silent:
                    self.notify("Save or cancel unsaved note edits before reloading the vault.", severity="warning")
                return
            if self.previewing_note:
                self.previewing_note = False
            self.editing_note = False
        self.vault = load_vault(self.vault.root)
        self._sync_scan_mtime()
        try:
            self.query_one(GraphView).set_vault(self.vault)
        except Exception:
            pass
        if self.current not in self.vault.notes:
            self.current = None
        self._rebuild_all()
        if self.current is None:
            self._clear_note_panel()
        if not silent:
            self.notify(f"Reloaded · {len(self.vault.notes)} notes")
        else:
            self.notify(f"Auto-reloaded · {len(self.vault.notes)} notes", timeout=2)

    def _sync_scan_mtime(self) -> None:
        """Sync auto-reload baseline after any in-app disk write to prevent spurious self-reloads."""
        if self.vault and self.vault.root is not None:
            self._last_scan_mtime, self._last_scan_count = self._get_vault_scan_state()
        else:
            self._last_scan_mtime = 0.0
            self._last_scan_count = 0

    def _ensure_auto_reload_timer(self) -> None:
        """Ensure the 2-second disk-change watcher runs whenever an on-disk vault is active."""
        if self.vault and self.vault.root is not None:
            self._sync_scan_mtime()
            if not self._auto_reload_started and getattr(self, "is_mounted", False):
                self._auto_reload_started = True
                self.set_interval(2.0, self._check_vault_auto_reload)

    def _get_vault_scan_state(self) -> tuple[float, int]:
        if not self.vault.root:
            return 0.0, 0
        try:
            if not self.vault.root.is_dir():
                return 0.0, 0
            max_m = 0.0
            count = 0
            for p in self.vault.root.rglob("*.md"):
                if any(part.startswith(".") for part in p.relative_to(self.vault.root).parts):
                    continue
                count += 1
                try:
                    m = p.stat().st_mtime
                    if m > max_m:
                        max_m = m
                except OSError:
                    pass
            return max_m, count
        except (OSError, Exception):
            return 0.0, 0

    def _get_vault_max_mtime(self) -> float:
        return self._get_vault_scan_state()[0]

    def _check_vault_auto_reload(self) -> None:
        if not getattr(self, "is_running", True) or not getattr(self, "is_mounted", True):
            return
        if self.editing_note or not self.vault.root:
            return
        try:
            latest, count = self._get_vault_scan_state()
        except OSError:
            return
        if (
            count != getattr(self, "_last_scan_count", count)
            or latest > getattr(self, "_last_scan_mtime", 0.0) + 0.1
        ):
            self._last_scan_mtime = latest
            self._last_scan_count = count
            try:
                self.action_reload(silent=True)
            except Exception:
                pass

    def action_new_note(self) -> None:
        if self._has_unsaved_editor_changes():
            self.notify("Save or cancel unsaved note edits before creating a new note.", severity="warning")
            return

        def on_result(result: dict | None) -> None:
            if not result:
                return
            nid = result["id"]
            title = result["title"]
            ntype = result["type"]
            tags = result["tags"]

            if nid in self.vault.notes:
                self.notify(f"มีโน้ต “{nid}” อยู่แล้ว กำลังเปิดโน้ตดังกล่าว...", severity="warning")
                self.open_note(nid)
                return

            file_rel = None
            if self.vault.root:
                target_dir = self.vault.root / ntype
                structured_vault = (self.vault.root / STAGING).is_dir() or any(
                    (self.vault.root / k).is_dir() for k in TYPES
                )
                if not target_dir.is_dir() and not structured_vault:
                    target_dir = self.vault.root
                target_dir.mkdir(parents=True, exist_ok=True)
                file_path = target_dir / f"{nid}.md"
                file_rel = str(file_path.relative_to(self.vault.root)).replace("\\", "/")
                tags_str = ", ".join(f'"{t}"' for t in tags)
                safe_title = (
                    str(title)
                    .replace("\\", "\\\\")
                    .replace('"', '\\"')
                    .replace("\r", " ")
                    .replace("\n", " ")
                )
                created_day = datetime.now().strftime("%Y-%m-%d")
                content = f"""---
id: {nid}
title: "{safe_title}"
type: {ntype}
tags: [{tags_str}]
confidence: 0.80
governance: confirmed
created: {created_day}
---
# {title}

"""
                _atomic_write_text(file_path, content)
                new_note = parse_note_content(content, nid, file_rel=file_rel, mtime=file_path.stat().st_mtime)
                rel_parent = Path(file_rel).parent
                new_note.folder = rel_parent.as_posix() if rel_parent != Path(".") else ""
                self._sync_scan_mtime()
            else:
                body = f"# {title}\n\n"
                now_ts = datetime.now().timestamp()
                new_note = Note(
                    id=nid,
                    title=title,
                    type=ntype,
                    folder=ntype if ntype in TYPES else "",
                    tags=set(tags),
                    confidence=0.80,
                    governance="confirmed",
                    body=body,
                    file="",
                    mtime=now_ts,
                    created=now_ts,
                    created_explicit=True,
                )

            self.vault.update_note(new_note)
            self.query_one(GraphView).set_vault(self.vault)
            self._rebuild_all()
            self.open_note(nid)
            self.action_edit()
            self.notify(f"สร้างโน้ต “{title}” สำเร็จ เริ่มเขียนได้ทันที")

        self.push_screen(NewNoteModal(), on_result)

    def _recover_last_governance_log(self) -> dict | None:
        if not self.vault.root:
            return None
        log_file = self.vault.root / ".schemarin" / "governance.log"
        if not log_file.exists():
            old_log = self.vault.root / ".vault" / "governance.log"
            if old_log.exists():
                log_file = old_log
            else:
                return None
        try:
            lines = log_file.read_text(encoding="utf-8").strip().splitlines()
            undo_depth = 0
            for line in reversed(lines):
                if not line.strip():
                    continue
                rec = json.loads(line)
                act = rec.get("action")
                if act in ("undo_approve", "undo_reject"):
                    undo_depth += 1
                elif act in ("approve", "reject"):
                    if undo_depth > 0:
                        undo_depth -= 1
                        continue
                    return {
                        "action": act,
                        "note_id": rec.get("note_id"),
                        "old_gov": rec.get("from"),
                        "old_folder": rec.get("old_folder"),
                        "old_file": rec.get("old_file"),
                        "new_gov": rec.get("to"),
                        "new_folder": rec.get("new_folder"),
                        "new_file": rec.get("file"),
                        "old_claim_statuses": rec.get("old_claim_statuses"),
                    }
        except Exception:
            pass
        return None

    def _is_git_autocommit_enabled(self) -> bool:
        if self.git_autocommit:
            return True
        if os.environ.get("SCHEMARIN_GIT_AUTOCOMMIT", "").strip().lower() in ("1", "true", "yes"):
            return True
        if self.vault.root:
            cfg = self.vault.root / ".schemarin" / "config.yaml"
            if cfg.exists():
                try:
                    raw = cfg.read_text(encoding="utf-8", errors="replace")
                    if re.search(r"(?m)^\s*git_autocommit\s*:\s*(true|1|yes)\s*$", raw, re.I):
                        return True
                except Exception:
                    pass
        return False

    def _git_commit_governance(self, verb: str, note: Note, rel_paths: list[str]) -> str | None:
        if not self.vault.root or not self._is_git_autocommit_enabled():
            return None
        root_str = str(self.vault.root)
        valid_paths = [p for p in rel_paths if p]
        if not valid_paths:
            return None
        try:
            subprocess.run(
                ["git", "-C", root_str, "add", "--", *valid_paths],
                check=True, capture_output=True, text=True, timeout=5,
            )
            msg = f"chore(vault): {verb} {note.id}"
            subprocess.run(
                ["git", "-C", root_str, "commit", "-m", msg],
                check=True, capture_output=True, text=True, timeout=5,
            )
            res = subprocess.run(
                ["git", "-C", root_str, "rev-parse", "--short", "HEAD"],
                check=True, capture_output=True, text=True, timeout=5,
            )
            sha = res.stdout.strip()
            if sha:
                note.commit = sha
            return sha
        except Exception:
            return None

    def _log_governance(self, action: str, note_id: str, file_rel: str, from_state: str | None, to_state: str,
                        old_folder: str | None = None, old_file: str | None = None,
                        new_folder: str | None = None, new_file: str | None = None,
                        commit_sha: str | None = None,
                        old_claim_statuses: dict[str, str] | None = None) -> None:
        if not self.vault.root:
            return
        log_dir = self.vault.root / ".schemarin"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_file = log_dir / "governance.log"
        record = {
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "action": action,
            "note_id": note_id,
            "file": file_rel,
            "from": from_state,
            "to": to_state,
            "old_folder": old_folder,
            "old_file": old_file,
            "new_folder": new_folder,
            "new_file": new_file,
        }
        if commit_sha:
            record["commit"] = commit_sha
        if old_claim_statuses:
            record["old_claim_statuses"] = old_claim_statuses
        try:
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
        except Exception:
            pass

    def action_approve_staging(self) -> None:
        if self.editing_note or not self.current:
            return
        note = self.vault.notes.get(self.current)
        if not note:
            return
        is_staging = (note.group == STAGING) or (note.governance and note.governance.lower() in ("staging", "pending", "draft", "candidate"))
        if not is_staging:
            self.notify("โน้ตนี้ไม่ได้อยู่ในสถานะ Staging", severity="information")
            return

        old_gov = note.governance
        old_folder = note.folder
        old_file = note.file
        old_claim_statuses = {c.id: c.status for c in note.claims}
        target_group = note.type if (note.type in TYPES or (self.vault.root and (self.vault.root / note.type).is_dir())) else "note"
        old_file_parts = [p.lower() for p in Path(old_file).parts[:-1]] if old_file else []
        old_folder_parts = [p.lower() for p in old_folder.replace("\\", "/").strip("/").split("/") if p] if old_folder else []
        is_staging_folder = any(p in ("staging", "_staging") for p in (*old_file_parts, *old_folder_parts))
        new_folder = target_group if (is_staging_folder or self.vault.root is None) else old_folder
        new_file_rel = old_file

        if self.vault.root and old_file:
            old_path = self.vault.root / old_file
            if old_path.exists():
                text = old_path.read_text(encoding="utf-8")
                text = _upsert_frontmatter_field(text, "governance", "approved")
                text = _rewrite_claim_statuses_in_text(text, target_status="active")
                if is_staging_folder:
                    dest_dir = self.vault.root / target_group
                    dest_dir.mkdir(parents=True, exist_ok=True)
                    new_path = dest_dir / old_path.name
                    if new_path.exists() and new_path.resolve() != old_path.resolve():
                        self.notify(
                            f"Cannot promote '{note.id}': destination '{target_group}/{old_path.name}' already exists.",
                            severity="error",
                        )
                        return
                    tmp_path = new_path.with_name(f".{new_path.name}.tmp.{os.getpid()}")
                    try:
                        tmp_path.write_bytes(text.encode("utf-8"))
                        os.replace(tmp_path, new_path)
                        if new_path.resolve() != old_path.resolve() and old_path.exists():
                            old_path.unlink()
                    except OSError as exc:
                        if tmp_path.exists():
                            try:
                                tmp_path.unlink()
                            except OSError:
                                pass
                        self.notify(f"Approve failed while writing file: {exc}", severity="error")
                        return
                    new_file_rel = str(new_path.relative_to(self.vault.root)).replace("\\", "/")
                else:
                    tmp_path = old_path.with_name(f".{old_path.name}.tmp.{os.getpid()}")
                    try:
                        tmp_path.write_bytes(text.encode("utf-8"))
                        os.replace(tmp_path, old_path)
                    except OSError as exc:
                        if tmp_path.exists():
                            try:
                                tmp_path.unlink()
                            except OSError:
                                pass
                        self.notify(f"Approve failed while writing file: {exc}", severity="error")
                        return
                self._sync_scan_mtime()

        for c in note.claims:
            if c.status.lower() in _PROVISIONAL_CLAIM_STATUSES:
                c.status = "active"
        if note.body:
            note.body = _rewrite_claim_statuses_in_text(note.body, target_status="active")
        note.governance = "approved"
        note.folder = new_folder
        note.file = new_file_rel

        sha = self._git_commit_governance("confirm", note, [old_file, note.file])
        self._gov_undo_stack.append({
            "action": "approve",
            "note_id": note.id,
            "old_gov": old_gov,
            "old_folder": old_folder,
            "old_file": old_file,
            "new_gov": "approved",
            "new_file": note.file,
            "new_folder": note.folder,
            "old_claim_statuses": old_claim_statuses,
        })
        self._log_governance("approve", note.id, note.file, old_gov, "approved",
                             old_folder=old_folder, old_file=old_file,
                             new_folder=note.folder, new_file=note.file,
                             commit_sha=sha,
                             old_claim_statuses=old_claim_statuses)

        self.vault.update_note(note)
        self.query_one(GraphView).set_vault(self.vault)
        rem = self._staging_queue()
        next_stage = next((n for n in rem if n.id > note.id), rem[0] if rem else None)
        self._rebuild_all()
        if next_stage is not None:
            self.open_note(next_stage.id)
        else:
            self._show_note(note)
        self._update_note_action_bars()
        self.notify(f"Approved: Promoted “{note.id}” to {note.group}")

    def action_prev_staging(self) -> None:
        q = self._staging_queue()
        if not q:
            return
        ids = [n.id for n in q]
        idx = (ids.index(self.current) - 1) % len(ids) if self.current in ids else 0
        self.open_note(ids[idx])

    def action_next_staging(self) -> None:
        q = self._staging_queue()
        if not q:
            return
        ids = [n.id for n in q]
        idx = (ids.index(self.current) + 1) % len(ids) if self.current in ids else 0
        self.open_note(ids[idx])

    def action_reject_staging(self) -> None:
        if self.editing_note or not self.current:
            return
        note = self.vault.notes.get(self.current)
        if not note:
            return
        is_staging = (note.group == STAGING) or (note.governance and note.governance.lower() in ("staging", "pending", "draft", "candidate"))
        if not is_staging:
            self.notify("โน้ตนี้ไม่ได้อยู่ในสถานะ Staging", severity="information")
            return

        old_gov = note.governance
        old_folder = note.folder
        old_file = note.file

        self._gov_undo_stack.append({
            "action": "reject",
            "note_id": note.id,
            "old_gov": old_gov,
            "old_folder": old_folder,
            "old_file": old_file,
            "new_gov": "rejected",
        })

        note.governance = "rejected"
        if self.vault.root and note.file:
            path = self.vault.root / note.file
            if path.exists():
                text = path.read_text(encoding="utf-8")
                text = _upsert_frontmatter_field(text, "governance", "rejected")
                _atomic_write_text(path, text)
                trash_dir = self.vault.root / ".schemarin" / "trash"
                _atomic_write_text(trash_dir / path.name, text)
                self._sync_scan_mtime()
        else:
            store = _mem_trash_store(self.vault)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            trash_id = f"{note.id}__reject_{stamp}"
            seq = 1
            while trash_id in store:
                seq += 1
                trash_id = f"{note.id}__reject_{stamp}_{seq}"
            self._gov_undo_stack[-1]["mem_trash_id"] = trash_id
            store[trash_id] = TrashItem(
                trash_id=trash_id,
                note_id=note.id,
                title=note.title,
                orig_rel_path=old_file or f"{STAGING}/{note.id}.md",
                orig_folder=old_folder,
                orig_governance=old_gov,
                deleted_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                reason="staging_rejected",
                status="rejected",
                content=render_note_markdown(note),
                is_legacy=False,
                orig_created=float(note.created or 0.0),
            )

        sha = self._git_commit_governance("reject", note, [old_file])
        self._log_governance("reject", note.id, old_file, old_gov, "rejected",
                             old_folder=old_folder, old_file=old_file,
                             commit_sha=sha)

        self.vault.update_note(note)
        self.query_one(GraphView).set_vault(self.vault)
        rem = self._staging_queue()
        next_stage = next((n for n in rem if n.id > note.id), rem[0] if rem else None)
        self._rebuild_all()
        if next_stage is not None:
            self.open_note(next_stage.id)
        else:
            self._show_note(note)
        self._update_note_action_bars()
        self.notify(
            f"Rejected “{note.id}” (marked rejected & backed up in .schemarin/trash)",
            severity="warning",
        )

    def action_undo_governance(self) -> None:
        if self._guard_active_edit("undoing governance"):
            return
        if not self._gov_undo_stack:
            recovered = self._recover_last_governance_log()
            if recovered:
                self._gov_undo_stack.append(recovered)
            else:
                self.notify("ไม่มีประวัติ Governance ที่จะ Undo", severity="information")
                return
        last = self._gov_undo_stack.pop()
        nid = last["note_id"]
        note = self.vault.notes.get(nid)
        if not note:
            self.notify(f"ไม่พบโน้ต {nid} สำหรับการ Undo", severity="warning")
            return

        act = last["action"]
        if act == "reject":
            note.governance = last["old_gov"]
            if self.vault.root and note.file:
                path = self.vault.root / note.file
                if path.exists():
                    text = path.read_text(encoding="utf-8")
                    text = _upsert_frontmatter_field(text, "governance", last["old_gov"] or "staging")
                    _atomic_write_text(path, text)
                trash_copy = self.vault.root / ".schemarin" / "trash" / Path(note.file).name
                if trash_copy.exists():
                    try:
                        trash_copy.unlink()
                    except OSError:
                        pass
                self._sync_scan_mtime()
            else:
                store = _mem_trash_store(self.vault)
                mem_tid = last.get("mem_trash_id")
                if mem_tid and mem_tid in store:
                    store.pop(mem_tid, None)
                else:
                    for tk in [k for k, tv in store.items() if tv.note_id == note.id and tv.status == "rejected"]:
                        store.pop(tk, None)
            self._log_governance("undo_reject", note.id, note.file, "rejected", last["old_gov"])
            self.notify(f"Reverted rejection for “{note.id}”")
        elif act == "approve":
            old_claim_statuses = last.get("old_claim_statuses")
            if self.vault.root and last.get("new_file") and last.get("old_file"):
                curr_path = self.vault.root / last["new_file"]
                orig_path = self.vault.root / last["old_file"]
                if curr_path.exists() and curr_path != orig_path:
                    text = curr_path.read_text(encoding="utf-8")
                    text = _upsert_frontmatter_field(text, "governance", last["old_gov"] or "staging")
                    text = _rewrite_claim_statuses_in_text(
                        text,
                        target_status="pending",
                        status_map=old_claim_statuses,
                        from_statuses=("active",),
                    )
                    _atomic_write_text(orig_path, text)
                    curr_path.unlink()
                    note.file = last["old_file"]
                elif curr_path.exists():
                    text = curr_path.read_text(encoding="utf-8")
                    text = _upsert_frontmatter_field(text, "governance", last["old_gov"] or "staging")
                    text = _rewrite_claim_statuses_in_text(
                        text,
                        target_status="pending",
                        status_map=old_claim_statuses,
                        from_statuses=("active",),
                    )
                    _atomic_write_text(curr_path, text)
                self._sync_scan_mtime()
            if note.body:
                note.body = _rewrite_claim_statuses_in_text(
                    note.body,
                    target_status="pending",
                    status_map=old_claim_statuses,
                    from_statuses=("active",),
                )
            for c in note.claims:
                if isinstance(old_claim_statuses, dict) and c.id in old_claim_statuses:
                    c.status = old_claim_statuses[c.id]
                elif c.status.lower() == "active":
                    c.status = "pending"
            note.governance = last["old_gov"]
            note.folder = last["old_folder"]
            self._log_governance("undo_approve", note.id, note.file, "approved", last["old_gov"])
            self.notify(f"Reverted approval for “{note.id}”")

        self.vault.update_note(note)
        self.query_one(GraphView).set_vault(self.vault)
        self._rebuild_all()
        self.open_note(note.id)
        self._update_note_action_bars()

    def action_toggle_pinned(self) -> None:
        if self._guard_active_edit("toggling pin"):
            return
        if not self.current:
            return
        note = self.vault.notes.get(self.current)
        if not note:
            return
        note.pinned = not note.pinned
        if self.vault.root and note.file:
            path = self.vault.root / note.file
            if path.exists():
                text = path.read_text(encoding="utf-8")
                text = _upsert_frontmatter_field(text, "pinned", "true" if note.pinned else "false")
                _atomic_write_text(path, text)
                self._sync_scan_mtime()
        self._build_home()
        self._show_note(note)
        status = "★ Pinned" if note.pinned else "Unpinned"
        self.notify(f"{status} “{note.id}”")

    def action_cycle_graph_color(self) -> None:
        gv = self.query_one(GraphView)
        gv.action_cycle_color()
        self._update_graph_info()
        self.notify(f"Color by: {gv.color_by}")

    def action_prev_index_tab(self) -> None:
        if self.page != "tags":
            return
        keys = [k for k, _ in INDEX_TABS]
        idx = keys.index(self.index_tab) if self.index_tab in keys else 0
        self.index_tab = keys[(idx - 1) % len(keys)]
        self._build_index()

    def action_next_index_tab(self) -> None:
        if self.page != "tags":
            return
        keys = [k for k, _ in INDEX_TABS]
        idx = keys.index(self.index_tab) if self.index_tab in keys else 0
        self.index_tab = keys[(idx + 1) % len(keys)]
        self._build_index()

    def action_select_index_tab(self, tab_key: str) -> None:
        valid_keys = {k for k, _ in INDEX_TABS}
        if tab_key in valid_keys:
            if self.page != "tags":
                self.action_page("tags")
            self.index_tab = tab_key
            self._build_index()
            focused = self.focused
            if not (focused and isinstance(focused, _ActionChip) and (focused.id or "").startswith("idx-tab-")):
                self.query_one("#tag-table", DataTable).focus()

    def action_open_index_selection(self) -> None:
        if self.page != "tags":
            return
        table = self.query_one("#tag-table", DataTable)
        table.action_select_cursor()

    def action_open_pipeline_stage(self, stage: str) -> None:
        v = self.vault
        if stage == "staging":
            notes = [
                n for n in v.notes.values()
                if n.governance in ("staging", "pending", "draft")
                or (n.group == STAGING and n.governance not in ("approved", "confirmed", "candidate"))
            ]
        elif stage == "candidate":
            notes = [n for n in v.notes.values() if n.governance == "candidate"]
        else:
            notes = [
                n for n in v.notes.values()
                if n.governance in ("approved", "confirmed", "active")
                or (n.group != STAGING and not n.governance)
            ]
        if notes:
            notes.sort(key=lambda n: -n.mtime)
            self.open_note(notes[0].id)
            self.notify(f"Pipeline ({stage}): {notes[0].id} ({len(notes)} notes)")
        else:
            self.notify(f"ไม่มีโน้ตในสถานะ {stage}", severity="information")

    def action_filter_graph_tag(self, tag: str) -> None:
        sl = self.query_one("#tag-filter", SelectionList)
        sl.deselect_all()
        sl.select(tag)
        self.action_page("graph")
        self.notify(f"Filtered graph by #{tag}")

    def action_graph_depth(self, delta: int) -> None:
        gv = self.query_one(GraphView)
        gv.action_depth(delta)
        self._update_graph_info()

    def action_graph_weight(self, delta: float) -> None:
        gv = self.query_one(GraphView)
        gv.action_weight(delta)
        self._update_graph_info()

    def action_cycle_graph_weight(self) -> None:
        gv = self.query_one(GraphView)
        gv.action_cycle_weight()
        self._update_graph_info()

    def action_select_graph_node(self, nid: str) -> None:
        if nid in self.vault.notes:
            gv = self.query_one(GraphView)
            gv.anchor = gv.selected = nid
            gv.action_center()
            self._update_graph_info()

    def action_open_selected_graph_note(self) -> None:
        gv = self.query_one(GraphView)
        if gv.selected and gv.selected in self.vault.notes:
            self.open_note(gv.selected)

    def action_validate_vault(self) -> None:
        issues = self.vault.validate()
        if not issues:
            self.notify("Vault is healthy. No issues found!", severity="information")
        else:
            preview = "; ".join(issues[:2])
            extra = f" (+{len(issues) - 2} more)" if len(issues) > 2 else ""
            self.notify(f"Found {len(issues)} vault issue(s): {preview}{extra}", severity="warning")
            for issue in issues:
                if "broken link" in issue.lower():
                    m = re.match(r"^\[([^\]]+)\]", issue)
                    if m and m.group(1) in self.vault.notes:
                        self.open_note(m.group(1))
                        break

    def _export_output_path(self, filename: str) -> Path:
        return (self.vault.root / filename) if self.vault.root else Path(filename)

    def _current_graph_positions(self) -> dict[str, tuple[float, float]] | None:
        try:
            gv = self.query_one(GraphView)
            raw_pos = getattr(gv, "_pos", None)
            if isinstance(raw_pos, dict) and raw_pos:
                return {str(k): (float(v[0]), float(v[1])) for k, v in raw_pos.items()}
        except Exception:
            pass
        return None

    def action_export_subgraph(self) -> None:
        nid = self.current or (self.vault.notes and next(iter(self.vault.notes)))
        if not nid:
            self.notify("ไม่มีโน้ตสำหรับส่งออก Subgraph", severity="warning")
            return
        content = export_mermaid(self.vault, center_id=nid, depth=1)
        out_path = self._export_output_path("export_subgraph.md")
        try:
            _atomic_write_text(out_path, content)
            self._sync_scan_mtime()
            self.notify(f"Exported subgraph to {out_path}")
        except OSError as exc:
            self.notify(f"Export failed: {exc}", severity="error")

    def action_export_svg(self) -> None:
        pos = self._current_graph_positions()
        content = export_svg(self.vault, positions=pos, center_id=self.current, depth=2)
        out_path = self._export_output_path("export_graph.svg")
        try:
            _atomic_write_text(out_path, content)
            self.notify(f"Exported SVG graph to {out_path}")
        except OSError as exc:
            self.notify(f"Export SVG failed: {exc}", severity="error")

    def action_export_html(self) -> None:
        pos = self._current_graph_positions()
        content = export_html(self.vault, positions=pos, center_id=self.current, depth=2)
        out_path = self._export_output_path("export_graph.html")
        try:
            _atomic_write_text(out_path, content)
            self.notify(f"Exported interactive HTML graph to {out_path}")
        except OSError as exc:
            self.notify(f"Export HTML failed: {exc}", severity="error")

    def action_migrate_vault(self) -> None:
        if self._guard_active_edit("migrating frontmatter"):
            return
        if not self.vault.root:
            self.notify("Demo vault ไม่มีไฟล์จริงบนดิสก์ให้ migrate", severity="warning")
            return
        count = migrate_vault_frontmatter(self.vault)
        if count:
            self.action_reload(silent=True)
        self.notify(f"Migrated {count} plain Markdown note(s) to OKF frontmatter")

    def action_nav_back(self) -> None:
        idx = self._nav_index - 1
        while idx >= 0 and self._nav_history[idx] not in self.vault.notes:
            idx -= 1
        if idx >= 0:
            self._nav_index = idx
            nid = self._nav_history[idx]
            self._is_navigating_history = True
            try:
                self.open_note(nid)
            finally:
                self._is_navigating_history = False
            self.notify(f"◂ Back: {nid} ({self._nav_index + 1}/{len(self._nav_history)})")
        else:
            self.notify("ไม่มีประวัติย้อนกลับก่อนหน้านี้", severity="information")

    def action_nav_forward(self) -> None:
        idx = self._nav_index + 1
        while idx < len(self._nav_history) and self._nav_history[idx] not in self.vault.notes:
            idx += 1
        if idx < len(self._nav_history):
            self._nav_index = idx
            nid = self._nav_history[idx]
            self._is_navigating_history = True
            try:
                self.open_note(nid)
            finally:
                self._is_navigating_history = False
            self.notify(f"▸ Forward: {nid} ({self._nav_index + 1}/{len(self._nav_history)})")
        else:
            self.notify("ไม่มีประวัติไปข้างหน้า", severity="information")

    def action_toggle_left_sidebar(self) -> None:
        tree = self.query_one("#file-tree")
        tree.display = not tree.display
        status = "shown" if tree.display else "hidden (Zen)"
        self.notify(f"File tree {status}")
        self._update_note_action_bars()
        self._schedule_toggle_reposition()

    def action_toggle_right_sidebar(self) -> None:
        self._user_toggled_right_sidebar = True
        side = self.query_one("#note-side")
        side.display = not side.display
        status = "shown" if side.display else "hidden (Zen)"
        self.notify(f"Note info & backlinks {status}")
        self._update_note_action_bars()
        self._schedule_toggle_reposition()

    def action_toggle_graph_sidebar(self) -> None:
        side = self.query_one("#graph-side")
        side.display = not side.display
        status = "shown" if side.display else "hidden (Zen)"
        self.notify(f"Graph filters {status}")
        self._schedule_toggle_reposition()

    def action_toggle_index_detail(self) -> None:
        tbox = self.query_one("#index-table-box")
        dbox = self.query_one("#index-detail-box")
        if dbox.display:
            dbox.display = False
            dbox.remove_class("pane-expanded")
            tbox.display = True
            tbox.add_class("pane-expanded")
            self.notify("Index detail hidden (full Table)")
        else:
            tbox.display = True
            dbox.display = True
            tbox.remove_class("pane-expanded")
            dbox.remove_class("pane-expanded")
            self.notify("Index split view restored")
        if self.index_tab == "tags":
            self._build_index()
        self._schedule_toggle_reposition()
        self.call_after_refresh(self._fit_index_table_columns)
        self.set_timer(0.05, self._fit_index_table_columns)

    def _schedule_toggle_reposition(self) -> None:
        """Reposition floating pane toggles now and after ContentSwitcher layout settles."""
        self._reposition_floating_toggles()
        self.call_after_refresh(self._reposition_floating_toggles)
        self.set_timer(0.03, self._reposition_floating_toggles)
        self.set_timer(0.12, self._reposition_floating_toggles)

    def _update_floating_toggle(
        self,
        btn: FloatingPaneToggle,
        label: str,
        tooltip: str,
        x_offset: int,
    ) -> None:
        btn.update(label)
        btn.tooltip = None
        btn.styles.offset = (max(0, x_offset), 0)

    def _reposition_floating_toggles(self) -> None:
        if not self.is_mounted:
            return
        try:
            notes_box = self.query_one("#notes", Horizontal)
            nw = notes_box.region.width or getattr(self.size, "width", 0)
            if nw > 0:
                tree = self.query_one("#file-tree")
                side = self.query_one("#note-side")
                btn_nl = self.query_one("#btn-flow-notes-left", FloatingPaneToggle)
                btn_nr = self.query_one("#btn-flow-notes-right", FloatingPaneToggle)

                nl_label = "◂ Files" if tree.display else "Files ▸"
                nl_w = len(nl_label) + 2
                nl_pane_w = tree.region.width if tree.region.width > 0 else 32
                nl_x = (nl_pane_w - nl_w - 2) if tree.display else 1
                self._update_floating_toggle(
                    btn_nl,
                    nl_label,
                    "Collapse file tree" if tree.display else "Expand file tree",
                    nl_x,
                )

                nr_label = "Info ▸" if side.display else "◂ Info"
                nr_w = len(nr_label) + 2
                self._update_floating_toggle(
                    btn_nr,
                    nr_label,
                    "Collapse note info" if side.display else "Expand note info",
                    nw - nr_w - 2,
                )
        except Exception:
            pass

        try:
            graph_box = self.query_one("#graph", Horizontal)
            gw = graph_box.region.width or getattr(self.size, "width", 0)
            gh = graph_box.region.height or max(1, getattr(self.size, "height", 0) - 2)
            if gw > 0:
                gside = self.query_one("#graph-side")
                gmain = self.query_one("#graph-main")
                btn_g = self.query_one("#btn-flow-graph-side", FloatingPaneToggle)
                g_label = "◂ Filters" if gside.display else "Filters ▸"
                g_btn_w = len(g_label) + 2
                g_pane_w = gside.region.width if gside.region.width > 0 else 32
                gx = (g_pane_w - g_btn_w - 2) if gside.display else 1
                self._update_floating_toggle(
                    btn_g,
                    g_label,
                    "Collapse graph sidebar" if gside.display else "Expand graph sidebar",
                    gx,
                )
                gm_w = gmain.region.width if gmain.region.width > 0 else (gw - (g_pane_w if gside.display else 0))
                try:
                    tb = self.query_one("#graph-toolbar")
                    tb.display = (gm_w >= 40 and gh >= 13)
                    tb.styles.offset = (max(0, gw - 7), 1)
                    self._sync_graph_toolbar_focus()
                except Exception:
                    pass
        except Exception:
            pass

        try:
            tags_box = self.query_one("#tags", Horizontal)
            tw = tags_box.region.width or getattr(self.size, "width", 0)
            if tw > 0:
                dbox = self.query_one("#index-detail-box")
                btn_id = self.query_one("#btn-flow-index-detail", FloatingPaneToggle)

                id_label = "Detail ▸" if dbox.display else "◂ Detail"
                id_w = len(id_label) + 2
                self._update_floating_toggle(
                    btn_id,
                    id_label,
                    "Collapse detail pane" if dbox.display else "Restore detail pane",
                    tw - id_w - 2,
                )
                self._fit_index_table_columns()
        except Exception:
            pass

    def _sync_graph_toolbar_focus(self, focused: bool | None = None) -> None:
        try:
            gv = self.query_one("#graph-view", GraphView)
            tb = self.query_one("#graph-toolbar")
            is_focused = bool(gv.has_focus) if focused is None else bool(focused)
            tb.set_class(is_focused, "-canvas-focused")
        except Exception:
            pass

    def action_toggle_graph_focus(self) -> None:
        if self.page != "graph":
            self.action_page("graph")
        self.query_one(GraphView).action_toggle_focus()

    def action_toggle_graph_minimap(self) -> None:
        if self.page != "graph":
            self.action_page("graph")
        self.query_one(GraphView).action_toggle_minimap()

    def action_fit_graph(self) -> None:
        if self.page != "graph":
            self.action_page("graph")
        gv = self.query_one(GraphView)
        gv.action_fit()
        gv.refresh()

    def action_dive_graph(self) -> None:
        if self.page != "graph":
            self.action_page("graph")
        gv = self.query_one(GraphView)
        gv.action_dive()
        gv.refresh()

    def action_relayout_graph(self) -> None:
        if self.page != "graph":
            self.action_page("graph")
        self.query_one(GraphView).action_relayout()

    def action_zoom_graph(self, factor: float) -> None:
        if self.page != "graph":
            self.action_page("graph")
        gv = self.query_one(GraphView)
        gv.action_zoom(factor)
        gv.refresh()

    def action_edit(self) -> None:
        if self.editing_note:
            if self.previewing_note:
                self.previewing_note = False
            try:
                self.query_one("#note-editor", TextArea).focus()
            except Exception:
                pass
            return
        if self.current is None and self.vault.notes:
            g = self.query_one(GraphView)
            self.current = g.selected or next(iter(self.vault.notes))
            self._show_note(self.vault.notes[self.current])
        note = self.vault.notes.get(self.current or "")
        if note is None:
            self.notify("เลือกโน้ตที่ต้องการแก้ไขก่อน", severity="warning")
            return
        if self.page != "notes":
            self.action_page("notes")
        self._edit_start_mtime = None
        if self.vault.root and note.file:
            path = self.vault.root / note.file
            if path.exists():
                self._edit_start_mtime = path.stat().st_mtime
        raw = dump_note_markdown(note, self.vault.root)
        ed = self.query_one("#note-editor", TextArea)
        self._edit_initial_text = raw
        self._last_dirty_flag = False
        ed.load_text(raw)
        self._set_heading_picker_open(False)
        self._set_find_bar_open(False, refocus_editor=False)
        if self.previewing_note:
            self.previewing_note = False
        self._editor_last_selection = None
        self.editing_note = True

    def action_save_note(self) -> None:
        if not self.editing_note:
            return
        note = self.vault.notes.get(self.current or "")
        if note is None:
            return
        text = self.query_one("#note-editor", TextArea).text
        if callable(_enforce_frontmatter_id):
            text = _enforce_frontmatter_id(text, note.id)
        try:
            current_saved = (
                (self.vault.root / note.file).read_text(encoding="utf-8")
                if (self.vault.root and note.file and (self.vault.root / note.file).exists())
                else render_note_markdown(note)
            )
            if text != current_saved:
                snapshot_note(self.vault, note, reason="manual_save")
        except Exception:
            pass
        saved_mtime = 0.0
        if self.vault.root and note.file:
            path = self.vault.root / note.file
            if path.exists() and self._edit_start_mtime is not None:
                current_mtime = path.stat().st_mtime
                if current_mtime > self._edit_start_mtime:
                    self.notify(
                        "Warning: File changed on disk — saving your editor buffer (backup saved in History).",
                        severity="warning",
                    )
            try:
                _atomic_write_text(path, text)
                saved_mtime = path.stat().st_mtime
                self._edit_start_mtime = saved_mtime
                self._sync_scan_mtime()
            except Exception as exc:
                self.notify(f"บันทึกไฟล์ไม่สำเร็จ: {exc}", severity="error")
                return

        updated = parse_note_content(
            text,
            note.id,
            file_rel=note.file,
            mtime=saved_mtime,
            existing=note,
            created=note.created,
            preserve_missing_from_existing=False,
        )
        updated.id = note.id
        self.vault.update_note(updated)
        if callable(clear_analysis_cache):
            clear_analysis_cache(updated.id)
        self.query_one(GraphView).set_vault(self.vault)
        self._set_heading_picker_open(False)
        self._set_find_bar_open(False, refocus_editor=False)
        self._edit_initial_text = text
        self._last_dirty_flag = False
        if self.previewing_note:
            self.previewing_note = False
        self.editing_note = False
        self._rebuild_all()
        self.notify(f"Saved “{updated.title}”", severity="information")

    def action_cancel_edit(self, force: bool = False) -> None:
        if not self.editing_note:
            self._set_heading_picker_open(False)
            self._set_find_bar_open(False, refocus_editor=False)
            return
        if not force and self._has_unsaved_editor_changes():
            cur_note = self.vault.notes.get(self.current or "")
            lbl = cur_note.title if cur_note else (self.current or "this note")

            def _confirm_discard(confirmed: bool | None) -> None:
                if confirmed:
                    self.action_cancel_edit(force=True)
                elif self.editing_note:
                    try:
                        target = self.query_one("#note-body") if self.previewing_note else self.query_one("#note-editor", TextArea)
                        target.focus()
                    except Exception:
                        pass

            self.push_screen(
                ConfirmActionModal(
                    title="Discard Unsaved Changes",
                    message=f"Discard unsaved edits to “{lbl}”?",
                    confirm_label="Discard",
                    confirm_variant="error",
                ),
                _confirm_discard,
            )
            return

        self._set_heading_picker_open(False)
        self._set_find_bar_open(False, refocus_editor=False)
        self._edit_initial_text = ""
        self._last_dirty_flag = False
        if self.previewing_note:
            self.previewing_note = False
        self.editing_note = False
        if self.current in self.vault.notes:
            self._show_note(self.vault.notes[self.current])
        self.notify("Cancelled edit")

    def action_external_edit(self) -> None:
        note = self.vault.notes.get(self.current or "")
        if note is None or self.vault.root is None:
            self.notify("เปิดโน้ตจาก vault จริงก่อน (demo แก้ไขภายนอกไม่ได้)", severity="warning")
            return
        path = self.vault.root / note.file
        lbl = note.file or note.id
        editor = os.environ.get("EDITOR")
        try:
            if editor:
                argv = [*shlex.split(editor, posix=os.name != "nt"), str(path)]
                if _is_gui_editor_cmd(argv):
                    _launch_detached_external(argv)
                    self.notify(f"Opened “{lbl}” externally — auto-reloads on save, or click Reload")
                else:
                    if self.editing_note:
                        if self._has_unsaved_editor_changes():
                            self.notify(
                                "Save or cancel unsaved in-app edits before opening a terminal editor.",
                                severity="warning",
                            )
                            return
                        if self.previewing_note:
                            self.previewing_note = False
                        self.editing_note = False
                    with self.suspend():
                        subprocess.call(argv)
                    self.refresh(layout=True)
                    self.action_reload()
            else:
                _launch_detached_external(path)
                self.notify(f"Opened “{lbl}” externally — auto-reloads on save, or click Reload")
        except Exception as exc:
            self.notify(f"เปิด editor ไม่ได้: {exc}", severity="error")

    # ── editor toolbar & preview helpers ─────────────────────────────────────
    def on_text_area_selection_changed(self, event: TextArea.SelectionChanged) -> None:
        if getattr(event.text_area, "id", None) == "note-editor":
            sel = event.selection
            lo, hi = (sel.start, sel.end) if sel.start <= sel.end else (sel.end, sel.start)
            self._editor_last_selection = (tuple(lo), tuple(hi))

    @staticmethod
    def _clamp_editor_loc(ed: TextArea, loc: tuple[int, int]) -> tuple[int, int]:
        doc = ed.document
        line_count = max(1, getattr(doc, "line_count", 1))
        r = max(0, min(int(loc[0]), line_count - 1))
        line_txt = doc.get_line(r) if getattr(doc, "line_count", 0) else ""
        c = max(0, min(int(loc[1]), len(line_txt)))
        return (r, c)

    def _get_editor_selection(self) -> tuple[TextArea, tuple[int, int], tuple[int, int]]:
        ed = self.query_one("#note-editor", TextArea)
        sel = ed.selection
        lo, hi = (sel.start, sel.end) if sel.start <= sel.end else (sel.end, sel.start)
        lo_t = self._clamp_editor_loc(ed, lo)
        hi_t = self._clamp_editor_loc(ed, hi)
        if lo_t == hi_t and self._editor_last_selection is not None:
            saved_lo, saved_hi = self._editor_last_selection
            s_lo = self._clamp_editor_loc(ed, saved_lo)
            s_hi = self._clamp_editor_loc(ed, saved_hi)
            if s_lo != s_hi:
                return ed, s_lo, s_hi
        return ed, lo_t, hi_t

    @staticmethod
    def _advance_loc(start_loc: tuple[int, int], inserted: str, offset: int) -> tuple[int, int]:
        chunk = inserted[: max(0, min(len(inserted), offset))]
        lines = chunk.split("\n")
        if len(lines) == 1:
            return (start_loc[0], start_loc[1] + len(lines[0]))
        return (start_loc[0] + len(lines) - 1, len(lines[-1]))

    def _replace_editor_range(
        self,
        ed: TextArea,
        lo: tuple[int, int],
        hi: tuple[int, int],
        text: str,
        select_rel: tuple[int, int] | None = None,
    ) -> None:
        lo_c = self._clamp_editor_loc(ed, lo)
        hi_c = self._clamp_editor_loc(ed, hi)
        ed.replace(text, lo_c, hi_c, maintain_selection_offset=False)
        if select_rel is not None:
            new_lo = self._advance_loc(lo_c, text, select_rel[0])
            new_hi = self._advance_loc(lo_c, text, select_rel[1])
        else:
            new_lo = new_hi = self._advance_loc(lo_c, text, len(text))
        ed.selection = TextSelection(new_lo, new_hi)
        self._editor_last_selection = (new_lo, new_hi)
        ed.focus()

    def _set_heading_picker_open(self, open_state: bool) -> None:
        self._heading_picker_open = bool(open_state)
        try:
            self.query_one("#editor-heading-group").display = self._heading_picker_open
            self.query_one("#btn-fmt-heading").display = not self._heading_picker_open
        except Exception:
            pass

    def action_fmt_toggle_headings(self) -> None:
        if not self.editing_note or self.previewing_note:
            return
        new_state = not self._heading_picker_open
        self._set_heading_picker_open(new_state)
        if new_state:
            try:
                self.query_one("#btn-fmt-h1").focus()
            except Exception:
                pass
        else:
            try:
                self.query_one("#note-editor", TextArea).focus()
            except Exception:
                pass

    def action_fmt_close_headings(self) -> None:
        self._set_heading_picker_open(False)
        if self.editing_note and not self.previewing_note:
            try:
                self.query_one("#note-editor", TextArea).focus()
            except Exception:
                pass

    def _toggle_editor_inline_format(self, prefix: str, suffix: str, placeholder: str) -> None:
        if not self.editing_note or self.previewing_note:
            return
        ed, lo, hi = self._get_editor_selection()
        selected = ed.get_text_range(lo, hi) if lo != hi else ""
        plen, slen = len(prefix), len(suffix)
        already_wrapped = (
            selected
            and lo[0] == hi[0]
            and not (selected.startswith(prefix) and selected.endswith(suffix))
        )
        if already_wrapped:
            line = ed.document.get_line(lo[0])
            has_surround = (
                lo[1] >= plen
                and hi[1] + slen <= len(line)
                and line[lo[1] - plen : lo[1]] == prefix
                and line[hi[1] : hi[1] + slen] == suffix
            )
            if has_surround and prefix == "*" and suffix == "*":
                has_double = (
                    lo[1] >= 2
                    and hi[1] + 2 <= len(line)
                    and line[lo[1] - 2 : lo[1]] == "**"
                    and line[hi[1] : hi[1] + 2] == "**"
                )
                has_triple = (
                    lo[1] >= 3
                    and hi[1] + 3 <= len(line)
                    and line[lo[1] - 3 : lo[1]] == "***"
                    and line[hi[1] : hi[1] + 3] == "***"
                )
                if has_double and not has_triple:
                    has_surround = False
            if has_surround:
                self._replace_editor_range(
                    ed,
                    (lo[0], lo[1] - plen),
                    (hi[0], hi[1] + slen),
                    selected,
                    select_rel=(0, len(selected)),
                )
                return
        rep, s_lo, s_hi = toggle_inline_wrap(selected, prefix, suffix, placeholder)
        self._replace_editor_range(ed, lo, hi, rep, select_rel=(s_lo, s_hi))

    def action_fmt_bold(self) -> None:
        self._toggle_editor_inline_format("**", "**", "bold text")

    def action_fmt_italic(self) -> None:
        self._toggle_editor_inline_format("*", "*", "italic text")

    def action_fmt_heading(self, level: int) -> None:
        if not self.editing_note or self.previewing_note:
            return
        ed, lo, hi = self._get_editor_selection()
        doc = ed.document
        r0 = max(0, min(lo[0], doc.line_count - 1))
        r1 = max(r0, min(hi[0], doc.line_count - 1))
        lines = [apply_heading_prefix(doc.get_line(r), level) for r in range(r0, r1 + 1)]
        last_line = doc.get_line(r1)
        self._set_heading_picker_open(False)
        self._replace_editor_range(ed, (r0, 0), (r1, len(last_line)), "\n".join(lines))

    def action_fmt_list(self) -> None:
        if not self.editing_note or self.previewing_note:
            return
        ed, lo, hi = self._get_editor_selection()
        doc = ed.document
        r0 = max(0, min(lo[0], doc.line_count - 1))
        r1 = max(r0, min(hi[0], doc.line_count - 1))
        raw_lines = [doc.get_line(r) for r in range(r0, r1 + 1)]
        target_lines = [ln for ln in raw_lines if ln.strip()] or raw_lines
        all_bullets = bool(target_lines) and all(re.match(r"^[ \t]*-[ \t]+", ln) for ln in target_lines)
        if all_bullets:
            new_lines = [re.sub(r"^([ \t]*)-\s+", r"\1", ln, count=1) for ln in raw_lines]
        else:
            new_lines = [f"- {ln}" if (ln.strip() or len(raw_lines) == 1) else ln for ln in raw_lines]
        last_line = doc.get_line(r1)
        self._replace_editor_range(ed, (r0, 0), (r1, len(last_line)), "\n".join(new_lines))

    def action_fmt_quote(self) -> None:
        if not self.editing_note or self.previewing_note:
            return
        ed, lo, hi = self._get_editor_selection()
        doc = ed.document
        r0 = max(0, min(lo[0], doc.line_count - 1))
        r1 = max(r0, min(hi[0], doc.line_count - 1))
        raw_lines = [doc.get_line(r) for r in range(r0, r1 + 1)]
        target_lines = [ln for ln in raw_lines if ln.strip()] or raw_lines
        all_quoted = bool(target_lines) and all(re.match(r"^[ \t]*>", ln) for ln in target_lines)
        if all_quoted:
            new_lines = [re.sub(r"^([ \t]*)>[ \t]?", r"\1", ln, count=1) for ln in raw_lines]
        else:
            new_lines = [f"> {ln}" if (ln.strip() or len(raw_lines) == 1) else ln for ln in raw_lines]
        last_line = doc.get_line(r1)
        self._replace_editor_range(ed, (r0, 0), (r1, len(last_line)), "\n".join(new_lines))

    def action_fmt_code(self) -> None:
        if not self.editing_note or self.previewing_note:
            return
        ed, lo, hi = self._get_editor_selection()
        selected = ed.get_text_range(lo, hi) if lo != hi else ""
        if "\n" in selected:
            stripped = selected.strip("\n")
            if stripped.startswith("```") and stripped.endswith("```"):
                inner_lines = stripped.splitlines()
                unwrapped = "\n".join(inner_lines[1:-1]) if len(inner_lines) >= 2 else ""
                self._replace_editor_range(ed, lo, hi, unwrapped, select_rel=(0, len(unwrapped)))
            else:
                fenced = f"```\n{selected}\n```"
                self._replace_editor_range(ed, lo, hi, fenced, select_rel=(4, 4 + len(selected)))
        else:
            self._toggle_editor_inline_format("`", "`", "code")

    def action_fmt_hr(self) -> None:
        if not self.editing_note or self.previewing_note:
            return
        ed, lo, hi = self._get_editor_selection()
        doc = ed.document
        cur_line = doc.get_line(lo[0]) if lo[0] < doc.line_count else ""
        if lo == hi and not cur_line.strip():
            self._replace_editor_range(ed, (lo[0], 0), (lo[0], len(cur_line)), "---\n")
        elif lo[1] == 0:
            self._replace_editor_range(ed, lo, hi, "---\n\n")
        else:
            self._replace_editor_range(ed, lo, hi, "\n\n---\n\n")

    def action_fmt_table(self) -> None:
        if not self.editing_note or self.previewing_note:
            return
        ed, lo, hi = self._get_editor_selection()
        doc = ed.document
        cur_line = doc.get_line(lo[0]) if lo[0] < doc.line_count else ""
        before_in_line = cur_line[: lo[1]].strip() if lo[0] < doc.line_count else ""

        def _after_table(table_md: str | None) -> None:
            if not self.editing_note:
                return
            try:
                cur_ed = self.query_one("#note-editor", TextArea)
            except Exception:
                return
            if not table_md:
                cur_ed.focus()
                return
            prefix = "\n\n" if before_in_line else ("" if (lo[0] == 0 or not doc.get_line(lo[0] - 1).strip()) else "\n")
            block = f"{prefix}{table_md}\n"
            self._replace_editor_range(cur_ed, lo, hi, block)

        self.push_screen(InsertTableModal(), _after_table)

    def action_fmt_link(self) -> None:
        if not self.editing_note or self.previewing_note:
            return
        ed, lo, hi = self._get_editor_selection()
        selected = ed.get_text_range(lo, hi) if lo != hi else ""

        def _after_link(link_md: str | None) -> None:
            if not self.editing_note:
                return
            try:
                cur_ed = self.query_one("#note-editor", TextArea)
            except Exception:
                return
            if not link_md:
                cur_ed.focus()
                return
            self._replace_editor_range(cur_ed, lo, hi, link_md)

        self.push_screen(InsertLinkModal(self.vault, initial_text=selected), _after_link)

    def action_fmt_claim(self) -> None:
        if not self.editing_note or self.previewing_note:
            return
        ed, lo, hi = self._get_editor_selection()
        selected = ed.get_text_range(lo, hi).strip() if lo != hi else ""
        suggested = next_claim_id_from_text(ed.text)
        doc = ed.document
        cur_line = doc.get_line(lo[0]) if lo[0] < doc.line_count else ""
        before_in_line = cur_line[: lo[1]] if lo[0] < doc.line_count else ""
        after_in_line = cur_line[hi[1] :] if hi[0] < doc.line_count else ""

        def _after_claim(claim_line: str | None) -> None:
            if not self.editing_note:
                return
            try:
                cur_ed = self.query_one("#note-editor", TextArea)
            except Exception:
                return
            if not claim_line:
                cur_ed.focus()
                return
            prefix = "\n" if before_in_line.strip() else ""
            suffix = "\n" if after_in_line.strip() else ""
            self._replace_editor_range(cur_ed, lo, hi, f"{prefix}{claim_line}{suffix}")

        self.push_screen(
            InsertClaimModal(suggested_id=suggested, initial_statement=selected),
            _after_claim,
        )

    def action_toggle_editor_preview(self) -> None:
        if not self.editing_note:
            return
        self.previewing_note = not self.previewing_note

    def _sync_dirty_indicator(self) -> None:
        dirty = self._has_unsaved_editor_changes()
        if dirty == self._last_dirty_flag:
            return
        self._last_dirty_flag = dirty
        note = self.vault.notes.get(self.current or "")
        try:
            self.query_one("#sec-body", Static).update(self._note_header_text(note))
        except Exception:
            pass

    def on_text_area_changed(self, event: TextArea.Changed) -> None:
        if getattr(event.text_area, "id", None) == "note-editor" and self.editing_note:
            self._sync_dirty_indicator()
            if self._find_bar_open:
                self._refresh_find_matches(select_in_editor=False)

    def action_editor_undo(self) -> None:
        if not self.editing_note or self.previewing_note:
            return
        try:
            ed = self.query_one("#note-editor", TextArea)
            ed.undo()
            self._sync_dirty_indicator()
            ed.focus()
        except Exception:
            pass

    def action_editor_redo(self) -> None:
        if not self.editing_note or self.previewing_note:
            return
        try:
            ed = self.query_one("#note-editor", TextArea)
            ed.redo()
            self._sync_dirty_indicator()
            ed.focus()
        except Exception:
            pass

    def _set_find_bar_open(self, open_state: bool, *, refocus_editor: bool = True) -> None:
        self._find_bar_open = bool(open_state)
        try:
            self.query_one("#editor-find-bar").display = bool(self.editing_note and not self.previewing_note and self._find_bar_open)
            self.query_one("#btn-editor-find", _ActionChip).set_class(self._find_bar_open, "-active")
        except Exception:
            pass
        if not self._find_bar_open:
            self._find_matches = []
            self._find_index = -1
            if refocus_editor and self.editing_note and not self.previewing_note:
                try:
                    self.query_one("#note-editor", TextArea).focus()
                except Exception:
                    pass
        else:
            try:
                ed = self.query_one("#note-editor", TextArea)
                sel = ed.selection
                lo, hi = (sel.start, sel.end) if sel.start <= sel.end else (sel.end, sel.start)
                find_inp = self.query_one("#editor-find-input", Input)
                if lo != hi:
                    selected = ed.get_text_range(lo, hi)
                    if selected and "\n" not in selected and len(selected) <= 80:
                        with find_inp.prevent(Input.Changed):
                            find_inp.value = selected
                self._refresh_find_matches(
                    select_in_editor=bool(find_inp.value),
                    preferred_pos=lo if lo != hi else None,
                )
                find_inp.focus()
            except Exception:
                pass

    def action_toggle_editor_find(self) -> None:
        if not self.editing_note or self.previewing_note:
            return
        self._set_find_bar_open(not self._find_bar_open)

    def action_close_editor_find(self) -> None:
        self._set_find_bar_open(False, refocus_editor=True)

    def _update_find_count_label(self) -> None:
        try:
            lbl = self.query_one("#editor-find-count", Static)
            total = len(self._find_matches)
            cur = (self._find_index + 1) if (0 <= self._find_index < total) else 0
            lbl.update(f"{cur}/{total}")
        except Exception:
            pass

    def _refresh_find_matches(self, *, select_in_editor: bool = True, preferred_pos: tuple[int, int] | None = None) -> None:
        try:
            ed = self.query_one("#note-editor", TextArea)
            query = self.query_one("#editor-find-input", Input).value
        except Exception:
            return
        self._find_matches = find_text_matches(ed.text, query, case_sensitive=self._find_case_sensitive)
        if not self._find_matches:
            self._find_index = -1
            self._update_find_count_label()
            return
        if preferred_pos is not None:
            idx = next((i for i, (lo, _) in enumerate(self._find_matches) if lo >= preferred_pos), 0)
            self._find_index = idx
        elif not (0 <= self._find_index < len(self._find_matches)):
            sel = getattr(ed, "selection", None)
            if sel is not None:
                cur = tuple(sel.start if sel.start <= sel.end else sel.end)
            else:
                cur = tuple(getattr(ed, "cursor_location", (0, 0)) or (0, 0))
            self._find_index = next((i for i, (lo, _) in enumerate(self._find_matches) if lo >= cur), 0)
        self._update_find_count_label()
        if select_in_editor:
            lo, hi = self._find_matches[self._find_index]
            ed.selection = TextSelection(lo, hi)
            self._editor_last_selection = (lo, hi)
            try:
                ed.scroll_cursor_visible()
            except Exception:
                pass

    def action_find_step(self, delta: int) -> None:
        if not self.editing_note or self.previewing_note:
            return
        if not self._find_matches:
            self._refresh_find_matches(select_in_editor=False)
        if not self._find_matches:
            self.notify("No matches found", severity="information")
            return
        self._find_index = (self._find_index + delta) % len(self._find_matches)
        lo, hi = self._find_matches[self._find_index]
        try:
            ed = self.query_one("#note-editor", TextArea)
            ed.selection = TextSelection(lo, hi)
            self._editor_last_selection = (lo, hi)
            ed.scroll_cursor_visible()
        except Exception:
            pass
        self._update_find_count_label()

    def action_find_toggle_case(self) -> None:
        self._find_case_sensitive = not self._find_case_sensitive
        try:
            self.query_one("#btn-find-case", _ActionChip).set_class(self._find_case_sensitive, "-active")
        except Exception:
            pass
        self._refresh_find_matches(select_in_editor=True)

    def action_find_replace_one(self) -> None:
        if not self.editing_note or self.previewing_note:
            return
        if not self._find_matches:
            self._refresh_find_matches(select_in_editor=False)
        if not self._find_matches or not (0 <= self._find_index < len(self._find_matches)):
            self.notify("No match selected to replace", severity="information")
            return
        try:
            ed = self.query_one("#note-editor", TextArea)
            repl = self.query_one("#editor-replace-input", Input).value
            lo, hi = self._find_matches[self._find_index]
            ed.replace(repl, lo, hi, maintain_selection_offset=False)
            after_pos = self._advance_loc(lo, repl, len(repl))
            ed.selection = TextSelection(after_pos, after_pos)
            self._editor_last_selection = (after_pos, after_pos)
            self._sync_dirty_indicator()
            self._refresh_find_matches(select_in_editor=True, preferred_pos=after_pos)
        except Exception:
            pass

    def action_find_replace_all(self) -> None:
        if not self.editing_note or self.previewing_note:
            return
        if not self._find_matches:
            self._refresh_find_matches(select_in_editor=False)
        if not self._find_matches:
            self.notify("No matches to replace", severity="information")
            return
        try:
            ed = self.query_one("#note-editor", TextArea)
            repl = self.query_one("#editor-replace-input", Input).value
            matches = list(self._find_matches)
            first_lo = matches[0][0]
            last_hi = matches[-1][1]
            lines = ed.text.split("\n")

            def _offset_of(loc: tuple[int, int]) -> int:
                return sum(len(lines[r]) + 1 for r in range(loc[0])) + loc[1]

            base_off = _offset_of(first_lo)
            end_off = _offset_of(last_hi)
            span_text = ed.text[base_off:end_off]
            pieces: list[str] = []
            cursor = 0
            for lo, hi in matches:
                rel_s = _offset_of(lo) - base_off
                rel_e = _offset_of(hi) - base_off
                pieces.append(span_text[cursor:rel_s])
                pieces.append(repl)
                cursor = rel_e
            pieces.append(span_text[cursor:])
            new_span = "".join(pieces)

            # Single ed.replace keeps Replace All as 1 atomic Undo step!
            ed.replace(new_span, first_lo, last_hi, maintain_selection_offset=False)
            end_loc = self._advance_loc(first_lo, new_span, len(new_span))
            ed.selection = TextSelection(end_loc, end_loc)
            self._editor_last_selection = (end_loc, end_loc)
            self._sync_dirty_indicator()
            self._refresh_find_matches(select_in_editor=False)
            self.notify(f"Replaced {len(matches)} occurrence(s)")
        except Exception:
            pass

    # ── events ───────────────────────────────────────────────────────────────
    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        if len(self.screen_stack) > 1:
            return
        ol = getattr(event, "option_list", None)
        if ol is not None and getattr(ol, "id", None) not in {
            "home-search-results",
            "home-attention",
            "recent",
            "home-pinned",
            "home-day",
            "note-links",
            "note-back",
            "index-detail",
        }:
            return
        if not event.option_id:
            return
        if event.option_list.id == "home-search-results":
            if event.option_id and not str(event.option_id).startswith("_"):
                try:
                    inp = self.query_one("#home-search", Input)
                    inp.value = ""
                except Exception:
                    pass
                event.option_list.clear_options()
                event.option_list.display = False
                self.open_note(str(event.option_id))
            return
        oid = event.option_id
        if oid.startswith("attn:"):
            v = self.vault
            if oid == "attn:staging":
                queue = self._staging_queue()
                if queue:
                    self.open_note(queue[0].id)
                    self.notify(f"◌ Staging Review ({len(queue)} queued): {queue[0].id}")
            elif oid == "attn:decay":
                decaying = v.decaying_notes(0.50)
                if decaying:
                    self.open_note(decaying[0].id)
                    self.notify(f"↓ Decaying: {decaying[0].id} (eff conf {decaying[0].effective_confidence():.2f})")
            elif oid == "attn:broken":
                broken = v.all_broken_links()
                if broken:
                    self.open_note(broken[0][0])
                    self.notify(f"Broken link from {broken[0][0]} to [[{broken[0][1]}]]", severity="warning")
            elif oid == "attn:conflicts":
                conflicts = v.detect_conflicts()
                if conflicts:
                    self.open_note(conflicts[0][0])
                    self.notify(f"Conflict: {conflicts[0][2]}", severity="warning")
            elif oid == "attn:orphans":
                if v.orphans:
                    self.open_note(next(iter(v.orphans)))
                    self.notify(f"· Orphan note: {next(iter(v.orphans))}")
        else:
            self.open_note(oid.split("::", 1)[0])

    def on_tree_node_selected(self, event: Tree.NodeSelected) -> None:
        if len(self.screen_stack) > 1:
            return
        tree = getattr(event, "tree", None)
        if tree is not None and getattr(tree, "id", None) != "file-tree":
            return
        if event.node.data:
            self.open_note(event.node.data)

    def _open_local_file(self, path: Path) -> None:
        """Open a verified in-vault file using the OS default application."""
        _launch_detached_external(path)

    def on_markdown_link_clicked(self, event: Markdown.LinkClicked) -> None:
        if len(self.screen_stack) > 1:
            return
        md = getattr(event, "markdown", None)
        if md is not None and getattr(md, "id", None) != "note-body":
            return
        href = unquote(event.href).strip()
        if not href or href.startswith("#"):
            return
        if href.startswith("wiki:"):
            if self.editing_note and self.previewing_note:
                self.notify("Exit Preview or Save before following note links.", severity="information")
                return
            raw = href[5:].strip().split("#", 1)[0].strip()
            candidates = (raw, raw.lower(), Path(raw).stem, Path(raw).stem.lower())
            resolved = next((c for c in candidates if c and c in self.vault.notes), raw.lower())
            self.open_note(resolved)
            return
        if href.startswith(("http://", "https://", "mailto:")):
            try:
                webbrowser.open(href)
            except Exception as exc:
                self.notify(f"Cannot open URL: {exc}", severity="warning")
            return

        rel_href = href.split("#", 1)[0].split("?", 1)[0].strip()
        if not rel_href:
            return
        if self.vault.root is None:
            self.notify("Demo vault has no local filesystem root for file links.", severity="warning")
            return
        vault_root = self.vault.root.resolve()
        cur_note = self.vault.notes.get(self.current or "")
        candidates_p: list[Path] = []
        if cur_note and cur_note.file:
            note_dir = (vault_root / cur_note.file).resolve().parent
            candidates_p.append((note_dir / rel_href).resolve())
        candidates_p.append((vault_root / rel_href).resolve())

        safe_candidates: list[Path] = []
        for cand in candidates_p:
            if not cand.is_relative_to(vault_root):
                self.notify("Blocked: link points outside the vault root.", severity="warning")
                return
            safe_candidates.append(cand)

        target = next((p for p in safe_candidates if p.exists()), None)
        if target is None:
            self.notify(f"File not found in vault: {rel_href}", severity="warning")
            return
        try:
            self._open_local_file(target)
        except Exception as exc:
            self.notify(f"Cannot open file: {exc}", severity="warning")

    def on_click(self, event: events.Click) -> None:
        if len(self.screen_stack) > 1:
            return
        w = event.widget
        if w is None or not w.id:
            return
        wid = w.id
        x, y = event.x, event.y

        if wid == "brand":
            if 0 <= x <= 12:
                self.action_page("home")
        elif wid == "home-pipeline":
            if isinstance(w, PipelineBar):
                stage = w._stage_at(x, y)
                if stage is not None:
                    w.selected_stage = stage
                    w._refresh_stage_visual(True)
                    self.action_open_pipeline_stage(stage)
        elif wid == "note-meta":
            if self.editing_note:
                return
            note = self.vault.notes.get(self.current or "")
            if note is None or x < 11 or y < 0:
                return
            for row_y in range(y, -1, -1):
                try:
                    row_lbl = w.render_line(row_y).text[:11].strip()
                except Exception:
                    return
                if row_lbl:
                    if row_lbl == "Note ID":
                        self.action_toggle_pinned()
                    return
        elif wid == "note-tags":
            note = self.vault.notes.get(self.current or "")
            if note is None or not note.tags or y < 0:
                return
            try:
                line_txt = w.render_line(y).text
            except Exception:
                return
            for m in TAG.finditer(line_txt):
                c_start = display_width(line_txt[: m.start()])
                c_end = display_width(line_txt[: m.end()])
                tag_name = normalize_nfc(m.group(1))
                if c_start <= x < c_end and tag_name in note.tags:
                    self.action_filter_graph_tag(tag_name)
                    return
        elif wid == "graph-info":
            vh = getattr(getattr(w, "virtual_size", None), "height", 0) or 0
            lines = [w.render_line(row_i).text for row_i in range(vh)] if vh > 0 else str(w.render()).splitlines()
            if not (0 <= y < len(lines)):
                return
            if y > 0 and lines[y - 1].strip() == "Selected":
                self.action_open_selected_graph_note()
            else:
                try:
                    sl_idx = next(i for i, l in enumerate(lines) if l.strip() == "Strongest links")
                    gv = self.query_one("#graph-view", GraphView)
                    if gv.selected in self.vault.notes:
                        top_nb = sorted(self.vault.neighbors[gv.selected], key=lambda n: -self.vault.weight(gv.selected, n))[:3]
                        edge_idx = y - sl_idx - 1
                        if 0 <= edge_idx < len(top_nb):
                            self.action_select_graph_node(top_nb[edge_idx])
                except StopIteration:
                    pass

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        if len(self.screen_stack) > 1:
            return
        dt = getattr(event, "data_table", None)
        if dt is not None and getattr(dt, "id", None) != "tag-table":
            return
        if event.row_key and event.row_key.value:
            self._update_index_detail(str(event.row_key.value))

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        if len(self.screen_stack) > 1:
            return
        dt = getattr(event, "data_table", None)
        if dt is not None and getattr(dt, "id", None) != "tag-table":
            return
        if self.index_tab == "tags":
            sl = self.query_one("#tag-filter", SelectionList)
            sl.deselect_all()
            sl.select(str(event.row_key.value))
            self.action_page("graph")
        else:
            self._update_index_detail(str(event.row_key.value))
            detail = self.query_one("#index-detail", OptionList)
            if detail.option_count > 0:
                first_opt = detail.get_option_at_index(0)
                if first_opt.id:
                    self.open_note(first_opt.id.split("::", 1)[0])

    def on_selection_list_selected_changed(self, event: SelectionList.SelectedChanged) -> None:
        if len(self.screen_stack) > 1:
            return
        sl = getattr(event, "selection_list", None)
        if sl is not None and getattr(sl, "id", None) == "tag-filter":
            self.query_one(GraphView).tag_filter = frozenset(sl.selected)
            self._update_graph_info()

    def _sync_home_focus_chrome(self) -> None:
        """Re-evaluate Home :focus-within section and rail header styles."""
        if getattr(self, "page", None) != "home":
            return
        try:
            home = self.query_one("#home")
        except Exception:
            return
        for node in (
            *home.query(".col"),
            *home.query(".rail-block"),
            *home.query(".section"),
            *home.query("#home-activity-header"),
            *home.query("#sec-activity"),
        ):
            self.update_styles(node)
        try:
            self.update_styles(self.query_one("#home-rail"))
        except Exception:
            pass

    def on_descendant_focus(self, _event: events.DescendantFocus) -> None:
        self._sync_home_focus_chrome()
        self.call_after_refresh(self._sync_home_focus_chrome)

    def on_descendant_blur(self, _event: events.DescendantBlur) -> None:
        self._sync_home_focus_chrome()
        self.call_after_refresh(self._sync_home_focus_chrome)

    def action_clear_tags(self) -> None:
        self.query_one("#tag-filter", SelectionList).deselect_all()

    def _get_active_zones(self) -> list[tuple[str, Widget | list[Widget]]]:
        """Return ordered `(zone_key, root_widget_or_list)` pairs visible on the current page."""
        zones: list[tuple[str, Widget | list[Widget]]] = [("topbar", self.query_one("#topbar"))]
        page = self.page
        if page == "home":
            zones.append(("home", self.query_one("#home")))
        elif page == "notes":
            tree = self.query_one("#file-tree")
            side = self.query_one("#note-side")
            note_main = self.query_one("#note-main")
            btn_left = self.query_one("#btn-flow-notes-left")
            btn_right = self.query_one("#btn-flow-notes-right")
            main_roots: list[Widget] = [note_main]
            if tree.display:
                zones.append(("notes:left", [tree, btn_left]))
            else:
                main_roots.append(btn_left)
            if not side.display:
                main_roots.append(btn_right)
            zones.append(("notes:main", main_roots[0] if len(main_roots) == 1 else main_roots))
            if side.display:
                zones.append(("notes:right", [side, btn_right]))
        elif page == "graph":
            gside = self.query_one("#graph-side")
            gmain = self.query_one("#graph-main")
            gbtn = self.query_one("#btn-flow-graph-side")
            if gside.display:
                zones.append(("graph:left", [gside, gbtn]))
                zones.append(("graph:main", gmain))
            else:
                zones.append(("graph:main", [gmain, gbtn]))
            try:
                tb = self.query_one("#graph-toolbar")
                if tb.display:
                    zones.append(("graph:toolbar", tb))
            except Exception:
                pass
        elif page in ("tags", "index"):
            itabs = self.query_one("#index-tabs")
            table = self.query_one("#tag-table")
            dbox = self.query_one("#index-detail-box")
            dbtn = self.query_one("#btn-flow-index-detail")
            zones.append(("index:tabs", itabs))
            if dbox.display:
                zones.append(("index:table", table))
                zones.append(("index:detail", [dbox, dbtn]))
            else:
                zones.append(("index:table", [table, dbtn]))
        zones.append(("footer", self.query_one(VaultFooter)))
        return zones

    @staticmethod
    def _widget_in_zone_root(widget: Widget | None, zone_root: Widget | list[Widget]) -> bool:
        if widget is None:
            return False
        roots = zone_root if isinstance(zone_root, list) else [zone_root]
        cur_w: Widget | None = widget
        while cur_w is not None:
            if cur_w in roots:
                return True
            parent = getattr(cur_w, "parent", None)
            cur_w = parent if isinstance(parent, Widget) else None
        return False

    def _find_zone_entry(self, widget: Widget | None) -> tuple[int, str, Widget | list[Widget]] | None:
        if widget is None or not self.is_mounted:
            return None
        try:
            zones = self._get_active_zones()
        except Exception:
            return None
        for idx, (zkey, zroot) in enumerate(zones):
            if self._widget_in_zone_root(widget, zroot):
                return idx, zkey, zroot
        return None

    def _get_zone_scope_for_widget(self, widget: Widget | None) -> Widget | list[Widget] | None:
        """Return the active UI zone root enclosing ``widget``, or ``self.screen`` inside modals."""
        if len(self.screen_stack) > 1:
            return self.screen
        entry = self._find_zone_entry(widget)
        return entry[2] if entry is not None else None

    def _first_focusable_in_zone(self, zone_root: Widget | list[Widget]) -> Widget | None:
        roots = zone_root if isinstance(zone_root, list) else [zone_root]
        candidates: list[Widget] = []
        seen: set[int] = set()
        for r in roots:
            for w in (r, *r.query("*")):
                oid = id(w)
                if oid not in seen:
                    seen.add(oid)
                    if _is_widget_effectively_visible(w, self.screen):
                        candidates.append(w)
        candidates.sort(key=lambda w: (w.region.y, w.region.x))
        return candidates[0] if candidates else None

    _EDIT_ZONE_IDS = frozenset({
        "note-editor", "btn-editor-save", "btn-editor-cancel", "btn-editor-ext-edit",
        "btn-editor-undo", "btn-editor-redo", "btn-editor-find",
        "btn-editor-preview-top", "btn-editor-preview-bottom",
        "editor-find-input", "editor-replace-input",
        "btn-find-prev", "btn-find-next", "btn-find-case", "btn-find-close",
        "btn-find-replace", "btn-find-replace-all",
        "btn-fmt-bold", "btn-fmt-italic", "btn-fmt-heading",
        "btn-fmt-h1", "btn-fmt-h2", "btn-fmt-h3", "btn-fmt-h4", "btn-fmt-h5", "btn-fmt-h6", "btn-fmt-h-close",
        "btn-fmt-link", "btn-fmt-list", "btn-fmt-code", "btn-fmt-quote", "btn-fmt-hr", "btn-fmt-table", "btn-fmt-claim",
    })

    def _default_focus_for_zone(self, zone_key: str, zone_root: Widget | list[Widget]) -> Widget | None:
        last = self._last_zone_focus.get(zone_key)
        if zone_key == "notes:main" and last is not None:
            in_edit = (last.id in self._EDIT_ZONE_IDS) or (last.id == "note-body" and bool(self.previewing_note))
            if bool(self.editing_note) != in_edit:
                last = None
        elif zone_key == "index:tabs" and last is not None and not last.has_class("-active"):
            last = None
        if (
            last is not None
            and last.is_mounted
            and _is_widget_effectively_visible(last, self.screen)
            and self._widget_in_zone_root(last, zone_root)
        ):
            return last

        preferred: dict[str, list[str]] = {
            "topbar": [".topbar-tab.-active", "#topbar-vault", "#topbar-trash"],
            "home": ["#home-search", "#recent", "#home-pipeline", "#home-attention"],
            "notes:left": ["#file-tree", "#btn-flow-notes-left"],
            "notes:main": (
                (["#note-body", "#btn-editor-save"] if self.previewing_note else ["#note-editor", "#btn-editor-save"])
                if self.editing_note
                else ["#btn-note-edit", "#btn-note-new", "#note-body"]
            ),
            "notes:right": ["#note-links", "#note-back", "#btn-flow-notes-right"],
            "graph:left": ["#graph-search", "#opt-orphans", "#tag-filter"],
            "graph:main": ["#graph-view", "#btn-flow-graph-side"],
            "graph:toolbar": ["#btn-gv-fit", "#btn-gv-dive", "#btn-gv-layout", "#btn-gv-zoom-in", "#btn-gv-zoom-out"],
            "index:tabs": [".index-tab-chip.-active", "#idx-tab-tags"],
            "index:table": ["#tag-table", "#btn-flow-index-detail"],
            "index:detail": ["#index-detail", "#btn-flow-index-detail"],
            "footer": ["#footer-btn-new", "#footer-ai-badge", "#footer-btn-settings"],
        }
        for sel in preferred.get(zone_key, []):
            try:
                w = self.query_one(sel)
            except Exception:
                continue
            if _is_widget_effectively_visible(w, self.screen) and self._widget_in_zone_root(w, zone_root):
                return w
        return self._first_focusable_in_zone(zone_root)

    def _cycle_zone_focus(self, delta: int) -> None:
        try:
            zones = self._get_active_zones()
        except Exception:
            self.screen.focus_next() if delta > 0 else self.screen.focus_previous()
            return
        if not zones:
            return
        cur = getattr(self.screen, "focused", None)
        entry = self._find_zone_entry(cur)
        if entry is not None and cur is not None:
            cur_idx, cur_key, _ = entry
            self._last_zone_focus[cur_key] = cur
            start_idx = (cur_idx + delta) % len(zones)
        else:
            start_idx = 0 if delta > 0 else len(zones) - 1

        for step in range(len(zones)):
            idx = (start_idx + step * delta) % len(zones)
            zkey, zroot = zones[idx]
            target = self._default_focus_for_zone(zkey, zroot)
            if target is not None:
                target.focus(scroll_visible=(target.id != "note-body"))
                return

    def action_focus_next(self) -> None:
        """Tab switches to the next major UI zone on the main screen, or normal next focus inside modals."""
        if len(self.screen_stack) > 1:
            self.screen.focus_next()
            return
        self._cycle_zone_focus(1)

    def action_focus_previous(self) -> None:
        """Shift+Tab switches to the previous major UI zone on the main screen, or normal previous focus inside modals."""
        if len(self.screen_stack) > 1:
            self.screen.focus_previous()
            return
        self._cycle_zone_focus(-1)

    def _scroll_notes_side_fallback(self, widget: Widget | None, direction: str) -> bool:
        """Scroll ``#note-side`` on Up/Down when no further focusable target exists inside the Info zone."""
        if len(self.screen_stack) > 1 or self.page != "notes" or direction not in ("up", "down"):
            return False
        try:
            side = self.query_one("#note-side", VerticalScroll)
        except Exception:
            return False
        if not side.display or side.max_scroll_y <= 0:
            return False
        entry = self._find_zone_entry(widget)
        if entry is None or entry[1] != "notes:right":
            return False
        if direction == "down" and side.scroll_y < side.max_scroll_y - 0.5:
            side.scroll_relative(y=3, animate=False)
            return True
        if direction == "up" and side.scroll_y > 0.5:
            side.scroll_relative(y=-3, animate=False)
            return True
        return False

    def _move_focus_2d(self, direction: str, from_widget: Widget | None = None) -> bool:
        cur = from_widget or getattr(self.screen, "focused", None)
        if len(self.screen_stack) == 1:
            if direction == "up" and cur is not None:
                try:
                    side = self.query_one("#note-side", VerticalScroll)
                    if (
                        side.display
                        and side.max_scroll_y > 0
                        and side.scroll_y > 0.5
                        and self._widget_in_zone_root(cur, side)
                    ):
                        side.scroll_relative(y=-3, animate=False)
                        return True
                except Exception:
                    pass
            entry = self._find_zone_entry(cur)
            entry_key = entry[1] if entry is not None else ""
            if entry_key == "index:tabs" and direction == "down":
                try:
                    tbl = self.query_one("#tag-table", DataTable)
                    if _is_widget_effectively_visible(tbl, self.screen):
                        tbl.focus(scroll_visible=True)
                        return True
                except Exception:
                    pass
            elif entry_key == "index:table":
                if direction == "up" and cur is not None and cur.id == "tag-table":
                    try:
                        tab = self.query_one(".index-tab-chip.-active", _ActionChip)
                    except Exception:
                        try:
                            tab = self.query_one("#idx-tab-tags", _ActionChip)
                        except Exception:
                            tab = None
                    if tab is not None and _is_widget_effectively_visible(tab, self.screen):
                        tab.focus(scroll_visible=True)
                        return True
                elif direction == "right":
                    try:
                        dbox = self.query_one("#index-detail-box")
                        if dbox.display:
                            detail = self.query_one("#index-detail", OptionList)
                            if _is_widget_effectively_visible(detail, self.screen):
                                detail.focus(scroll_visible=True)
                                return True
                    except Exception:
                        pass
            elif entry_key == "index:detail" and direction == "left" and cur is not None and cur.id == "index-detail":
                try:
                    tbl = self.query_one("#tag-table", DataTable)
                    if _is_widget_effectively_visible(tbl, self.screen):
                        tbl.focus(scroll_visible=True)
                        return True
                except Exception:
                    pass
            elif entry_key == "home":
                try:
                    home_w = self.query_one("#home")
                    rail_w = self.query_one("#home-rail")
                    if not home_w.has_class("-narrow") and rail_w.display:
                        if direction == "right" and cur is not None and cur.id in ("home-attention", "home-pinned"):
                            self._home_last_right_col_id = cur.id
                            cal_w = self.query_one("#home-activity")
                            if _is_widget_effectively_visible(cal_w, self.screen):
                                cal_w.focus(scroll_visible=False)
                                return True
                        elif direction == "left" and cur is not None and self._widget_in_zone_root(cur, rail_w):
                            for cand_id in (self._home_last_right_col_id, "home-pinned", "home-attention"):
                                try:
                                    tgt = self.query_one(f"#{cand_id}")
                                    if _is_widget_effectively_visible(tgt, self.screen):
                                        tgt.focus(scroll_visible=False)
                                        return True
                                except Exception:
                                    continue
                except Exception:
                    pass
            scope = entry[2] if entry is not None else None
            if _move_focus_2d(self.screen, direction, from_widget=cur, root=scope):
                return True
            if self._scroll_notes_side_fallback(cur, direction):
                return True
            return False
        return _move_focus_2d(self.screen, direction, from_widget=cur)

    def on_key(self, event: events.Key) -> None:
        try:
            inp = self.query_one("#home-search", Input)
            ol = self.query_one("#home-search-results", OptionList)
        except Exception:
            inp = None
            ol = None

        if inp is not None and ol is not None and inp.has_focus and ol.display:
            if event.key == "down":
                ol.action_cursor_down()
                event.prevent_default()
                event.stop()
                return
            elif event.key == "up":
                ol.action_cursor_up()
                event.prevent_default()
                event.stop()
                return
            elif event.key == "escape":
                inp.value = ""
                ol.clear_options()
                ol.display = False
                event.prevent_default()
                event.stop()
                return
        if _handle_spatial_nav_key(self.screen, event):
            return

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if len(self.screen_stack) > 1:
            return
        inp_id = getattr(getattr(event, "input", None), "id", None)
        if getattr(event, "input", None) is not None and inp_id not in {
            "home-search",
            "graph-search",
            "editor-find-input",
            "editor-replace-input",
        }:
            return
        if event.input.id == "editor-find-input":
            self.action_find_step(1)
            return
        if event.input.id == "editor-replace-input":
            self.action_find_replace_one()
            return
        if event.input.id == "home-search":
            try:
                ol = self.query_one("#home-search-results", OptionList)
                if ol.display and ol.option_count > 0:
                    idx = ol.highlighted if ol.highlighted is not None else 0
                    opt = ol.get_option_at_index(idx)
                    if opt.id and not str(opt.id).startswith("_"):
                        event.input.value = ""
                        ol.clear_options()
                        ol.display = False
                        self.open_note(str(opt.id))
                        return
            except Exception:
                pass
            query = event.value.strip().lower()
            if not query:
                return
            match = next((n for n in self.vault.notes.values()
                          if query in n.id or query in n.title.lower()), None)
            if match:
                try:
                    event.input.value = ""
                    ol = self.query_one("#home-search-results", OptionList)
                    ol.clear_options()
                    ol.display = False
                except Exception:
                    pass
                self.open_note(match.id)
            else:
                self.notify(f"No matching note: “{event.value}”")
            return

        query = event.value.strip().lower()
        if not query:
            return
        match = next((n for n in self.vault.notes.values()
                      if query in n.id or query in n.title.lower()), None)
        if event.input.id == "graph-search" and match:
            graph = self.query_one(GraphView)
            graph.anchor = graph.selected = match.id
            graph.action_center()
            graph.focus()
        elif match:
            self.open_note(match.id)
        else:
            self.notify(f"ไม่พบ “{event.value}”")

    def on_input_changed(self, event: Input.Changed) -> None:
        if len(self.screen_stack) > 1:
            return
        inp = getattr(event, "input", None)
        inp_id = getattr(inp, "id", None)
        if inp_id == "home-search":
            self._update_home_search(event.value)
        elif inp_id == "graph-search":
            self.query_one(GraphView).query_text = event.value
        elif inp_id == "editor-find-input" and self._find_bar_open:
            self._refresh_find_matches(select_in_editor=True)

    def on_checkbox_changed(self, event: Checkbox.Changed) -> None:
        if len(self.screen_stack) > 1:
            return
        cb = getattr(event, "checkbox", None)
        cb_id = getattr(cb, "id", None)
        if cb is not None and cb_id not in {"opt-orphans", "opt-labels", "opt-weights"}:
            return
        graph = self.query_one(GraphView)
        if cb_id == "opt-orphans":
            graph.show_orphans = event.value
        elif cb_id == "opt-labels":
            graph.show_labels = event.value
        elif cb_id == "opt-weights":
            graph.show_weights = event.value

    def on_graph_view_state_changed(self, _: GraphView.StateChanged) -> None:
        try:
            self._update_graph_info()
        except Exception:
            pass

    def on_graph_view_node_opened(self, event: GraphView.NodeOpened) -> None:
        self.open_note(event.node_id)


if __name__ == "__main__":
    from schemarin.cli import main
    sys.exit(main())