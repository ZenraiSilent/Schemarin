"""
monkey_patches.py — Custom Textual Widgets with border-integrated scrollbars and compact checkboxes.
Replaces global monkeypatching of Widget, Compositor, and ToggleButton with safe, encapsulated subclasses.
"""
from __future__ import annotations

from typing import Any, Iterable
from textual.containers import VerticalScroll
from textual.geometry import Region
from textual import events
from textual.binding import Binding
from textual.timer import Timer
from textual.widget import Widget
from textual.widgets import Select
from textual.widgets import Checkbox, DataTable, OptionList, SelectionList, Tree
from textual.widgets._toggle_button import ToggleButton

# Align Textual's internal ToggleButton glyphs with Vault compact square style
ToggleButton.BUTTON_LEFT = ""
ToggleButton.BUTTON_INNER = "■"
ToggleButton.BUTTON_RIGHT = ""


class BorderScrollMixin:
    """Mixin for Textual scrollable widgets that overlays scrollbars flush onto container borders.

    Includes a graceful fallback to standard Textual scrollbar placement if internal geometry
    attributes change across future Textual versions.
    """

    def _arrange_scrollbars(self: Widget, region: Region) -> Iterable[tuple[Widget, Region]]:  # type: ignore[override]
        base_scrollbars = list(super()._arrange_scrollbars(region))  # type: ignore[misc]
        if not base_scrollbars:
            return

        try:
            has_v = any(getattr(sb, "vertical", False) for sb, _ in base_scrollbars)
            has_h = any(not getattr(sb, "vertical", True) for sb, _ in base_scrollbars)

            parent = self.parent
            has_border_r = bool(
                self.styles.border_right[0]
                or (isinstance(parent, Widget) and parent.styles.border_right[0] and self.region.right == parent.region.right)
            )
            has_border_b = bool(
                self.styles.border_bottom[0]
                or (isinstance(parent, Widget) and parent.styles.border_bottom[0] and self.region.bottom == parent.region.bottom)
            )
            has_border_t = bool(
                self.styles.border_top[0]
                or (isinstance(parent, Widget) and parent.styles.border_top[0] and self.region.y == parent.region.y)
            )
            has_border_l = bool(
                self.styles.border_left[0]
                or (isinstance(parent, Widget) and parent.styles.border_left[0] and self.region.x == parent.region.x)
            )

            # A container with a full box border (e.g. #home-search-results) puts the scrollbar
            # directly ON the border line (replacing the right border between top and bottom corners),
            # preserving 100% of the interior content width without wrapping.
            # Single-edge dividers (e.g. #file-tree with only border-right) keep the scrollbar
            # flush inside so the divider line is not overwritten.
            is_closed_box = bool(
                self.styles.border_top[0] and self.styles.border_bottom[0] and self.styles.border_right[0]
            )
            border_r = 0 if is_closed_box else (1 if has_border_r else 0)
            border_b = 1 if has_border_b else 0
            border_t = 1 if has_border_t else 0
            border_l = 1 if has_border_l else 0

            arranged: list[tuple[Widget, Region]] = []
            for scrollbar, scrollbar_region in base_scrollbars:
                if not hasattr(scrollbar, "vertical"):
                    corner_x = self.region.x + self.region.width - 1 - border_r
                    corner_y = self.region.y + self.region.height - 1 - border_b
                    arranged.append((scrollbar, Region(corner_x, corner_y, 1, 1)))
                elif getattr(scrollbar, "vertical", False):
                    sb_w = scrollbar_region.width
                    target_x = self.region.x + self.region.width - sb_w - border_r
                    target_y = self.region.y + border_t
                    target_h = max(1, self.region.height - border_t - border_b - (1 if has_h else 0))
                    arranged.append((scrollbar, Region(target_x, target_y, sb_w, target_h)))
                else:
                    sb_h = scrollbar_region.height
                    target_x = self.region.x + border_l
                    target_y = self.region.y + self.region.height - sb_h - border_b
                    target_w = max(1, self.region.width - border_l - border_r - (1 if has_v else 0))
                    arranged.append((scrollbar, Region(target_x, target_y, target_w, sb_h)))

            yield from arranged
        except Exception:
            yield from base_scrollbars


class VaultCheckbox(Checkbox):
    """Compact checkbox using '■' glyph without global ToggleButton monkeypatching."""

    BUTTON_LEFT = ""
    BUTTON_INNER = "■"
    BUTTON_RIGHT = ""


def _try_escape_2d(widget: Widget, direction: str) -> bool:
    """Ask the active app to shift focus spatially in ``direction``."""
    app = getattr(widget, "app", None)
    mover = getattr(app, "_move_focus_2d", None)
    if callable(mover):
        return bool(mover(direction, from_widget=widget))
    return False


def _first_enabled_option_index(widget: OptionList) -> int | None:
    """Return the index of the first non-disabled option in ``widget``."""
    count = widget.option_count
    for idx in range(count):
        opt = widget.get_option_at_index(idx)
        if opt is not None and not getattr(opt, "disabled", False):
            return idx
    return None


def _option_list_at_edge(widget: OptionList, direction: str) -> bool:
    """Return True when ``widget``'s highlight cannot move further in ``direction``."""
    count = widget.option_count
    if count <= 0:
        return True
    enabled = [
        idx
        for idx in range(count)
        if (opt := widget.get_option_at_index(idx)) is not None and not getattr(opt, "disabled", False)
    ]
    if not enabled:
        return True
    if widget.highlighted is None:
        return False
    idx = widget.highlighted
    if direction == "up":
        return idx <= enabled[0]
    return idx >= enabled[-1]


class _HoverTooltipMixin:
    """Shared per-row / per-node hover tooltip manager for OptionList and Tree."""

    def _init_hover_tooltips(self) -> None:
        self._hover_tooltips: dict[str, Any] = {}
        self._last_hover_key: Any = None
        self._hover_tip_timer: Timer | None = None

    def _stop_hover_tip_timer(self) -> None:
        if self._hover_tip_timer is not None:
            self._hover_tip_timer.stop()
            self._hover_tip_timer = None

    def _clear_hover_tooltip_state(self) -> None:
        self._stop_hover_tip_timer()
        self._hover_tooltips.clear()
        self._last_hover_key = None
        self.tooltip = None

    def _reset_active_hover_tooltip(self) -> None:
        self._stop_hover_tip_timer()
        self._last_hover_key = None
        self.tooltip = None

    def _show_armed_tooltip(self) -> None:
        self._hover_tip_timer = None
        try:
            app = self.app
            screen = self.screen
        except Exception:
            return
        if getattr(app, "_disable_tooltips", False) or self.tooltip is None or not getattr(self, "is_mouse_over", True):
            return
        handler = getattr(screen, "_handle_tooltip_timer", None)
        if callable(handler):
            handler(self)

    def _apply_hover_tooltip(self, key: Any, tip: Any | None) -> None:
        if key == self._last_hover_key:
            return
        self._stop_hover_tip_timer()
        self._last_hover_key = key
        # Reset first so intra-widget pointer motion across rows cannot retain a stale bubble.
        self.tooltip = None
        if tip is None:
            return
        self.tooltip = tip
        try:
            app = self.app
            if not getattr(app, "_disable_tooltips", False):
                delay = float(getattr(app, "TOOLTIP_DELAY", 0.25))
                self._hover_tip_timer = self.set_timer(delay, self._show_armed_tooltip)
        except Exception:
            pass


class VaultOptionList(_HoverTooltipMixin, BorderScrollMixin, OptionList):
    """OptionList with border-integrated scrollbar, 2D focus escape, and per-row hover tooltips."""

    BINDINGS = [
        Binding("space", "select", "Select", show=False),
    ]

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._init_hover_tooltips()

    def set_row_tooltip(self, key: str, tip: Any | None) -> None:
        if tip is None:
            self._hover_tooltips.pop(key, None)
        else:
            self._hover_tooltips[key] = tip

    def clear_row_tooltips(self) -> None:
        self._clear_hover_tooltip_state()

    def clear_options(self):
        self._clear_hover_tooltip_state()
        return super().clear_options()

    def on_mouse_move(self, event: events.MouseMove) -> None:
        idx = event.style.meta.get("option")
        if isinstance(idx, int) and 0 <= idx < self.option_count:
            opt = self.get_option_at_index(idx)
            key = opt.id if opt is not None and opt.id is not None else f"#idx:{idx}"
            self._apply_hover_tooltip(idx, self._hover_tooltips.get(key))
        else:
            self._apply_hover_tooltip(None, None)

    def on_leave(self, event: events.Leave) -> None:
        self._reset_active_hover_tooltip()

    def on_focus(self, event: events.Focus) -> None:
        if self.highlighted is None:
            first = _first_enabled_option_index(self)
            if first is not None:
                self.highlighted = first

    def on_key(self, event: events.Key) -> None:
        if event.key in ("left", "right"):
            if _try_escape_2d(self, event.key):
                event.stop()
                event.prevent_default()
        elif event.key in ("up", "down"):
            if self.highlighted is None:
                first = _first_enabled_option_index(self)
                if first is not None:
                    self.highlighted = first
                    event.stop()
                    event.prevent_default()
                    return
            if _option_list_at_edge(self, event.key):
                if _try_escape_2d(self, event.key):
                    event.stop()
                    event.prevent_default()


class VaultTree(_HoverTooltipMixin, BorderScrollMixin, Tree):
    """Tree widget with border-integrated scrollbar, arrow navigation, and clipped-name hover tooltips."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._init_hover_tooltips()

    def set_node_tooltip(self, note_id: str, tip: Any | None) -> None:
        if tip is None:
            self._hover_tooltips.pop(note_id, None)
        else:
            self._hover_tooltips[note_id] = tip

    def clear_node_tooltips(self) -> None:
        self._clear_hover_tooltip_state()

    def clear(self):
        self._clear_hover_tooltip_state()
        return super().clear()

    def on_mouse_move(self, event: events.MouseMove) -> None:
        line_no = event.style.meta.get("line")
        if not isinstance(line_no, int):
            content_y = event.y - self.gutter.top
            content_h = self.size.height - self.gutter.top - self.gutter.bottom
            if 0 <= content_y < content_h and self.gutter.left <= event.x < self.size.width - self.gutter.right:
                line_no = content_y + int(self.scroll_offset.y)
            else:
                line_no = None
        if isinstance(line_no, int):
            node = self.get_node_at_line(line_no)
            nid = node.data if node is not None and isinstance(node.data, str) else None
            tip = self._hover_tooltips.get(nid) if nid is not None else None
            self._apply_hover_tooltip(("line", line_no, nid), tip)
        else:
            self._apply_hover_tooltip(None, None)

    def on_leave(self, event: events.Leave) -> None:
        self._reset_active_hover_tooltip()

    def on_focus(self, event: events.Focus) -> None:
        if (self.cursor_line is None or self.cursor_line < 0) and self.last_line >= 0:
            self.cursor_line = 0

    def on_key(self, event: events.Key) -> None:
        node = self.cursor_node
        if event.key in ("up", "down") and (self.cursor_line is None or self.cursor_line < 0):
            if self.last_line >= 0:
                self.cursor_line = 0
                event.stop()
                event.prevent_default()
                return
        if event.key == "right":
            if node is not None and node.allow_expand and node.children and not node.is_expanded:
                node.expand()
                event.stop()
                event.prevent_default()
                return
            if _try_escape_2d(self, "right"):
                event.stop()
                event.prevent_default()
        elif event.key == "left":
            if node is not None and node.allow_expand and node.is_expanded:
                node.collapse()
                event.stop()
                event.prevent_default()
                return
            if node is not None and node.parent is not None and (self.show_root or node.parent is not self.root):
                self.move_cursor(node.parent)
                event.stop()
                event.prevent_default()
                return
            if _try_escape_2d(self, "left"):
                event.stop()
                event.prevent_default()
        elif event.key == "up":
            if node is None or self.cursor_line <= 0:
                if _try_escape_2d(self, "up"):
                    event.stop()
                    event.prevent_default()
        elif event.key == "down":
            last_line = max(0, len(getattr(self, "_tree_lines", ())) - 1)
            if node is None or self.cursor_line >= last_line:
                if _try_escape_2d(self, "down"):
                    event.stop()
                    event.prevent_default()


class VaultVerticalScroll(BorderScrollMixin, VerticalScroll):
    """VerticalScroll container with border-integrated scrollbar support."""


class VaultSelectionList(BorderScrollMixin, SelectionList):
    """SelectionList widget with border-integrated scrollbar and 2D focus escape."""

    BUTTON_LEFT = ""
    BUTTON_INNER = "■"
    BUTTON_RIGHT = ""

    def on_focus(self, event: events.Focus) -> None:
        if self.highlighted is None and self.option_count > 0:
            self.highlighted = 0

    def on_key(self, event: events.Key) -> None:
        if event.key in ("left", "right"):
            if _try_escape_2d(self, event.key):
                event.stop()
                event.prevent_default()
        elif event.key in ("up", "down") and self.highlighted is None and self.option_count > 0:
            self.highlighted = 0
            event.stop()
            event.prevent_default()
            return
        elif event.key == "up" and (self.highlighted is None or self.highlighted <= 0):
            if _try_escape_2d(self, "up"):
                event.stop()
                event.prevent_default()
        elif event.key == "down" and (self.highlighted is None or self.highlighted >= self.option_count - 1):
            if _try_escape_2d(self, "down"):
                event.stop()
                event.prevent_default()


class VaultDataTable(BorderScrollMixin, DataTable):
    """DataTable widget with border-integrated scrollbar and 2D focus escape."""

    def on_focus(self, event: events.Focus) -> None:
        if self.row_count > 0 and self.cursor_row < 0:
            self.move_cursor(row=0)

    def on_key(self, event: events.Key) -> None:
        is_row = getattr(self, "cursor_type", "cell") == "row"
        col_count = len(getattr(self, "columns", ()))
        if event.key == "right" and (is_row or self.cursor_column >= max(0, col_count - 1)):
            if _try_escape_2d(self, "right"):
                event.stop()
                event.prevent_default()
        elif event.key == "left" and (is_row or self.cursor_column <= 0):
            if _try_escape_2d(self, "left"):
                event.stop()
                event.prevent_default()
        elif event.key == "up" and (self.row_count <= 0 or self.cursor_row <= 0):
            if _try_escape_2d(self, "up"):
                event.stop()
                event.prevent_default()
        elif event.key == "down" and (self.row_count <= 0 or self.cursor_row >= self.row_count - 1):
            if _try_escape_2d(self, "down"):
                event.stop()
                event.prevent_default()


from typing import TypeVar as _TypeVar

_SelectT = _TypeVar("_SelectT")


class VaultSelect(Select[_SelectT]):
    """Select dropdown supporting Enter/Space toggle and 2D arrow escape when collapsed."""

    BINDINGS = [
        Binding("enter,space", "show_overlay", "Show menu", show=False),
    ]

    def on_key(self, event: events.Key) -> None:
        if not getattr(self, "expanded", False) and event.key in ("up", "down", "left", "right"):
            if _try_escape_2d(self, event.key):
                event.stop()
                event.prevent_default()
