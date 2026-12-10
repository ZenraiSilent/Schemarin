# Changelog

All notable changes to **Schemarin** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/).

---

## [0.3.1] — 2026-12-10

### Added
- **PyPI Distribution (`schemarin-tui`) & Dual CLI Entry Points (`pyproject.toml`)**:
  - Packaged for PyPI under distribution name `schemarin-tui` (preserving the `schemarin` Python import package) with both `schemarin` and `schemarin-tui` console scripts for zero-flag `uvx schemarin-tui`, `pipx install schemarin-tui`, and `pip install schemarin-tui` installs.
  - Added `Funding` project metadata (`https://github.com/sponsors/ZenraiSilent`) matching `.github/FUNDING.yml`.
- **Automated OIDC Trusted Publishing Workflow (`.github/workflows/publish.yml`)**:
  - Added tokenless GitHub Actions release pipeline triggered on published GitHub Releases (with optional TestPyPI dry-run via `workflow_dispatch`), enforcing tag/version parity, `twine check --strict`, wheel content auditing, and isolated `/tmp` venv smoke tests outside the repository tree.

### Changed
- **PyPI-Compatible README (`README.md`)**: Switched embedded screenshots and repository document links to absolute GitHub URLs so images and links render cleanly on both GitHub and PyPI, and expanded Quickstart and Safe MCP sections with `uvx`, `pipx`, and `pip` examples.

---

## [0.3.0] — 2026-11-21

### Added
- **Built-In Safe MCP Server (`schemarin/mcp_server.py`, `schemarin mcp`)**:
  - Zero-dependency JSON-RPC 2.0 `stdio` Model Context Protocol server exposing `search_vault`, `read_note`, `list_notes`, `get_neighborhood`, `vault_health`, `list_staging`, `preview_refactor`, and quarantined `stage_note` (writes strictly inside `_staging/` with `governance: staging` and `pending` claim statuses).
  - Supports `--read-only` mode, `--print-config` `mcpServers` JSON generation, and `schemarin://` vault/note resources.
- **Deterministic Cross-Vault Refactor Engine (`schemarin/refactor.py`, `schemarin refactor`)**:
  - Atomic note ID renaming across YAML frontmatter, body wikilinks (including `#heading`/`|alias` suffixes), disk filenames, `.schemarin/history/` slugs, navigation history, analysis caches, and embedding index keys.
  - Bulk broken-link redirection with unified diff dry-runs, pre-change history snapshots, LF/CRLF preservation, fenced/inline code-block & `![[embed]]` immunity, pre-undo collision checks, and lossless batch `Undo`.
- **Opt-In Semantic Embeddings & RRF Hybrid Search (`schemarin/embeddings.py`, `schemarin embed`)**:
  - Local SQLite float32 vector index (`.schemarin/embeddings.sqlite`) built on Python stdlib (`urllib.request`, `sqlite3`, `array`, `math`) with Reciprocal Rank Fusion (RRF, $k = 60$) hybrid search (`--hybrid` / `--semantic`, `--field` filtering, and Tab 3 link suggestions).
  - Disabled by default (`embedding_model == ""`) with zero unsolicited network calls and atomic `--rebuild` transactions.
- **Markdown & Claim Editor Toolbar, Popups & Adaptive Live Preview (`schemarin/app.py`, `schemarin/modals.py`)**:
  - Added an inline formatting bar (`B`, `I`, `H1`–`H6`, `List`, `Code`, `Quote`, `HR`), structured insert dialogs for GFM tables (`2–20 × 1–12`), vault note links / file & image asset pickers (`![alt](path)`), and auto-numbered semantic claims (`cN`).
  - Added separated header Undo (`◂`), Redo (`▸`), and collapsible 2-row Find & Replace (`⌕` with live match count and atomic Replace All), unsaved draft confirmation guards, dirty marker (`*`), and non-destructive Live Draft Preview preserving cursor/scroll position.
- **Home Right-Rail Dashboard, Monochrome Mint Activity Heatmap & Day Modal (`schemarin/app.py`, `schemarin/history.py`, `schemarin/modals.py`)**:
  - Reorganized Home into a responsive two-zone layout with a right-hand rail housing vault stats, a monthly interactive Activity Calendar (`◂ <Month Year> ▸`, 4-level Monochrome Mint dark/light intensity ramp, daily streak counter, click/Enter day details dialog), and a synced Selected Day Preview.
  - Added dual-axis `Governance pipeline` navigation, width-adaptive `Needs attention` hints, relative timestamps on `Recent`/`Pinned`, and half-screen/compact reflow breakpoints (`w < 118` / `w < 105`).
- **Note `Created` & `Updated` Timestamps (`schemarin/model.py`, `schemarin/history.py`, `schemarin/app.py`, `schemarin/mcp_server.py`)**:
  - Resolved `created` read-only from YAML `created`/`created_at`/`date`, OS creation time, earliest `.schemarin/history/*/index.json` revision, or `mtime` without mutating legacy notes, while writing `created: YYYY-MM-DD` on newly created TUI/MCP notes and displaying `Created` / `Updated (age)` in Notes Info and MCP `read_note`.
- **Unified 9-Typology Support & Dual Built-In Sandboxes (`schemarin/templates.py`, `schemarin/model.py`)**:
  - Unified all 9 typologies (`concept`, `entity`, `claim`, `procedure`, `event`, `place`, `source`, `question`, `note`) across core models, SVG/DOT/HTML exports, graph info, AI heuristics, and MCP schemas.
  - Added dedicated `schemarin/templates.py` with a 15-note **Schemarin Guide** sandbox (covering all 9 types, asset embeds, governance states, and intentional diagnostic examples) and a clean 15-note **Holiday Diary** sandbox, plus context-aware sandbox reset and isolated `diary` vault resolution across TUI/CLI/MCP.
- **Multilingual Unicode Support (`schemarin/text_utils.py`, `schemarin/model.py`, `schemarin/graph.py`)**:
  - Added zero-dependency grapheme clustering, exact display-width (`cell_len`) truncation/padding with Thai/Lao dependent-vowel backoff, narrow syllable-safe wrapping, NFC+casefold search indexing for CJK/Thai/Vietnamese, combining-mark-safe `GraphView` `Strip` rendering, and Rich Markdown Q&A formatting.
- **AI Reasoning Controls, Modular Dialogs & CI (`schemarin/ai.py`, `schemarin/modals.py`, `.github/workflows/ci.yml`)**:
  - Added `reasoning_effort` (`Default`, `Off`, `Low`, `Medium`, `High`) and parsing for `reasoning_content`, `<think>...</think>`, and Anthropic `thinking` blocks.
  - Extracted modal dialogs into `schemarin/modals.py` with full `schemarin.app` backward-compatible re-exports, and added GitHub Actions CI across Python 3.10–3.15 (Linux + Windows).

### Changed
- **Fail-Loud AI Provider Policy (`schemarin/ai.py`)**: Removed silent hardcoded fallback model lists so provider HTTP errors (including Gemini JSON-array responses) surface verbatim; bumped default `max_tokens` to `4096` and kept offline heuristics strictly opt-in (`Heuristics` / `--fallback`).
- **Basic-Key Spatial Navigation (`schemarin/app.py`, `schemarin/modals.py`, `schemarin/vault.tcss`)**: Standardized all screens and dialogs on `Tab`/`Shift+Tab`, arrow keys, `Enter`/`Space`, and `Esc`, paired with consistent transparent button & tab focus tokens across dark and light themes.
- **Detached External Editor Launching (`schemarin/app.py`)**: GUI editors and OS file openers launch detached with `DEVNULL` stdio isolation so child process warnings cannot corrupt the terminal TUI, while terminal `$EDITOR` sessions suspend cleanly.

### Fixed
- **Active-Edit & Disk Concurrency Guards**: Guarded destructive navigation actions (Recycle Bin, AI Workbench, Note History, Pin toggle, Refactor, Migrate, Undo, and dirty external editor launches) while editing in place; made `Edit` idempotent and allowed reload to recover cleanly if an active note disappears on disk; saved and previewed current `# H1` titles and removed YAML fields cleanly (`preserve_missing_from_existing=False`).
- **CRLF, YAML & Code-Block Integrity**: Switched disk writes across `model.py`, `history.py`, `refactor.py`, and `app.py` to atomic UTF-8 byte writes to eliminate `\r\r\n` doubling on CRLF vaults; shared code-block splitting and added `(?<!!)` `![[embed]]` immunity across parsing, wikilink extraction, refactoring, and heuristics; deterministically merged YAML `claims:` and body claims on parse/render/staging promotion.
- **Security, Path Containment & Credential Isolation**: Enforced vault/history/trash/staging path containment on restores, local file links, and MCP writes; isolated chat API keys from unrelated remote embedding hosts (`_same_origin`) and local profiles; protected `.schemarin/config.yaml` and corrupt `profiles.json` handling; prevented `</script>` injection in HTML exports and Rich markup injection in CLI search.
- **TUI Event Isolation, Stability & Packaging**: Stopped modal `OptionSelected`/`Input.Submitted` events from bubbling to `VaultApp`; hardened background modal workers with generation counters and `is_mounted` checks; fixed `--demo` staging reject/undo trash state, active-profile deletion fallback to `guide`, `vault` ID aliasing, PEP 621 / PEP 639 `pyproject.toml` license metadata, and `ai.py` root shim identity.

---

## [0.2.0] — 2026-11-18

### Added
- 4-Tab AI Workbench (`Analyze & Tick`, `Draft & Diff`, `Cross-Vault`, `Note History`), `.schemarin/history/` snapshots, and `.schemarin/trash/` Recycle Bin (`schemarin/history.py`).
- Multi-Vault Profiles (`~/.schemarin/vaults.json`) with protected Guide Sandbox & templates.
- AI Connection Profiles (`~/.schemarin/profiles.json`) with cloud/local provider presets and live `Fetch Models`.
- Stage-only Staging Queue Bar with claim status promotion (`pending` → `active`) and Undo recovery.

---

## [0.1.0] — 2026-11-15

### Added
- Initial Schemarin TUI Knowledge Graph (`GraphView` Barnes-Hut + 2D Braille Canvas), SQLite FTS5 BM25 search, OKF frontmatter/claims/decay engine, static exporters (`mermaid`, `svg`, `html`, `json`, `dot`), and unified CLI (`tui`, `search`, `doctor`, `export`, `migrate`, `ai`).
