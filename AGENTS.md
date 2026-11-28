# Schemarin & Project Rin Verification Guardrails

## 1. Proactive Automated Testing (`pytest`)
- Always run `pytest -q --tb=short` after modifying source files, stylesheets, or tests—even when the user did not explicitly request test execution.
- Whenever fixing a bug or adding/changing behavior, add or update targeted regression tests covering edge cases (focus/blur ordering, disabled/compact/narrow states, empty vs populated states, and theme color contrast).
- Never claim tests pass unless the full relevant suite (`pytest -q --tb=short`) ran cleanly **after** your final edit with zero skipped/relaxed assertions.

## 2. Proactive Visual & Screenshot Verification (TUI / UI)
- When modifying `.tcss` stylesheets or TUI rendering/layout, capture and visually inspect screenshots across **all** affected screens and interaction states (`idle`, `:hover`, `:focus`, `.-active`, `:disabled`), including normal and compact/collapsed sidebar layouts.
- Preserve Schemarin's UI token contract:
  - Bordered `Button` & `.ai-mode-pill`: 4-state transparent (`transparent` background + tint across all states; `$panel` gray border idle, semantic hover/focus border, `$foreground` active press, `opacity: 0.4` muted disabled).
  - Single-line tabs/chips (topbar, toolbars, index tabs, modal tabs, settings items, `GraphToolbarChip`): Style 1 (`background: transparent` idle, `background: $panel` highlight on hover/focus; keep hover/focus selectors ordered/specific enough not to be shadowed by `.-active`).
  - Keep solid pill fills limited strictly to `#note-editing-badge` (`File` / `EDITING`, no leading dot).

## 3. Known Textual & Workspace Edge Cases
- **Focus Timing**: In Textual, `on_focus` / `on_blur` fire *before* `self.has_focus` updates. Either inspect `self.has_focus` inside `render()` / `watch_has_focus()`, or pass explicit `focused=True/False` rather than reading `has_focus` synchronously inside `on_focus`.
- **Rendered Style Checks**: `Static.update(RichText)` stores `textual.content.Content`; inspect `getattr(getattr(sp.style, "background", None), "hex", "")` rather than raw Rich style strings.
- **Dual TCSS Mirroring**: Keep `schemarin/vault.tcss` and root `vault.tcss` byte-identical (mirror and verify SHA256 after edits).
