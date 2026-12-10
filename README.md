# Schemarin

<div align="center">

[![CI](https://github.com/ZenraiSilent/Schemarin/actions/workflows/ci.yml/badge.svg)](https://github.com/ZenraiSilent/Schemarin/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/schemarin-tui.svg)](https://pypi.org/project/schemarin-tui/)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-emerald.svg)](https://github.com/ZenraiSilent/Schemarin/blob/main/LICENSE)

**Local-first Markdown notes with typed links, confidence decay, a 2D Braille graph TUI, and a quarantined MCP server.**

[Quickstart](#quickstart) •
[Features](#features) •
[CLI & Safe MCP](#cli-usage--subcommands) •
[AI & Config](#ai-workbench--configuration) •
[Thai & Multilingual](#multilingual--thai-terminal-display-tips) •
[Epistemic Model](#epistemic-model--governance) •
[Testing](#testing)

</div>

---

**Schemarin** is a terminal app and CLI for Markdown vaults built with [Textual](https://textual.textualize.io/). Notes stay as plain `.md` files on disk with YAML frontmatter for typed weighted edges, inline claims, and optional confidence half-life, paired with SQLite FTS5 search, a 2D Unicode Braille graph canvas, and a `_staging/` queue that isolates agent writes from canonical notes.

## Screenshots

| Home Dashboard & Activity Heatmap | 2D Unicode Braille Graph |
|:---:|:---:|
| ![Schemarin Home Dashboard](https://raw.githubusercontent.com/ZenraiSilent/Schemarin/main/docs/screenshots/home.png) | ![Schemarin 2D Braille Graph](https://raw.githubusercontent.com/ZenraiSilent/Schemarin/main/docs/screenshots/graph.png) |

<details>
<summary>Notes View &amp; Staging Review Bar</summary>

![Schemarin Notes & Staging Queue Bar](https://raw.githubusercontent.com/ZenraiSilent/Schemarin/main/docs/screenshots/notes-staging.png)

</details>

---

## Quickstart

Requires Python **3.10+** (tested on **3.10–3.15**) across Linux, macOS, and Windows (Windows Terminal / PowerShell recommended).

```bash
# Try instantly without installing (opens built-in 15-note Guide Sandbox)
uvx schemarin-tui

# Install globally as an isolated CLI tool (recommended)
pipx install schemarin-tui
schemarin

# Or install via pip
pip install schemarin-tui

# Optional accelerated graph layout (NumPy + SciPy cKDTree)
pip install "schemarin-tui[physics]"
```

On first launch, `schemarin` opens the built-in 15-note **Schemarin Guide** sandbox so you can explore the Home dashboard, Braille graph, staging review bar, and Markdown editor without touching your own folders. You can also switch to the **Holiday Diary** sandbox or create/open your own vault from the top-left `▾ Vault` menu.

```bash
# Development / from-source install
git clone https://github.com/ZenraiSilent/Schemarin.git
cd Schemarin
pip install -e ".[all,test]"
schemarin
```

---

## Features

- **2D Unicode Braille Graph**: Force-directed layout (pure-Python Barnes-Hut or optional NumPy+SciPy `cKDTree`), subpixel Braille edges (`0x2800`–`0x28FF`), drag-to-pan, radar minimap, color modes (`type`, `confidence`, `valence`, `governance`), depth & `0.1`-step edge weight filtering, and decoupled `Labels`/`Weights` toggles.
- **Home Dashboard & Activity Calendar**: Instant search bar overlay, interactive `Governance pipeline` and `Needs attention` breakdowns, `Recent` and `Pinned` note lists with relative timestamps, and a right-hand rail with Vault stats, a monthly edit heatmap (`◂ <Month Year> ▸`, streak counter, click/press `Enter` on any date to view that day's edits), and a synced day preview.
- **Markdown & Claim Editor**: Format toolbar (`B`, `I`, `H1`–`H6`, `List`, `Code`, `Quote`, `HR`, `Table`), structured insert dialogs for GFM tables, vault links/assets (`![alt](path)`), and semantic claims, collapsible Find & Replace with atomic Replace All, live unsaved draft preview, and an unsaved-changes confirmation guard.
- **Staging Governance & Recycle Bin**: Candidate notes and external agent drafts land in `_staging/` and are reviewed via the yellow Staging Bar (`Approve` promotes to the typology folder and sets `pending` claims to `active`; `Reject` marks `governance: rejected` and keeps a backup in `.schemarin/trash/` for restore or undo).
- **4-Tab AI Workbench**:
  1. **Analyze & Tick**: Summary, status assessment, and selective tag/claim/link application.
  2. **Draft & Diff**: Multi-turn **Q&A** and **Edit Note** behind an explicit unified-diff approval gate (`Approve & Save` / `Open in Editor` / `Discard`).
  3. **Cross-Vault**: Broken links, epistemic contradictions, semantic link suggestions, and readiness checks.
  4. **Note History**: Browse `.schemarin/history/` snapshots with inline diffs and one-click rollback.
- **Built-In Safe MCP Server (`schemarin mcp`)**: JSON-RPC 2.0 `stdio` server exposing read, search, neighborhood, health, and refactor-preview tools to external AI tools while restricting writes strictly to `_staging/`.
- **Deterministic Cross-Vault Refactor (`schemarin refactor`)**: Rename note IDs or bulk-redirect broken wikilinks across YAML frontmatter, body links, filenames, and embedding keys while skipping fenced/inline code blocks, preserving LF/CRLF endings, snapshotting `.schemarin/history/`, and supporting lossless batch Undo.
- **SQLite FTS5 + Opt-In Semantic Search**: Zero-config BM25 full-text search out of the box, plus opt-in SQLite float32 vector indexing (`.schemarin/embeddings.sqlite`) and Reciprocal Rank Fusion (RRF, $k = 60$) hybrid search.

### Basic-Key Navigation

No single-letter hotkeys to memorize or accidentally trigger while typing—every screen and dialog works with standard navigation keys or mouse:

| Control | Action |
|:---|:---|
| `Tab` / `Shift+Tab` | Move between Topbar, Sidebar, Main Workspace, and Footer |
| `↑` / `↓` / `←` / `→` | Move across controls in the current zone, trees, index tabs, or graph nodes |
| `Enter` / `Space` | Activate button/chip, open note, toggle checkbox, or dive into a graph node |
| `Esc` | Dismiss modal, clear search dropdown, collapse Find bar, or cancel edit |

---

## CLI Usage & Subcommands

Running `schemarin` with no arguments opens the interactive TUI using your active Vault Profile.

```text
Usage: schemarin [subcommand | vault_path] [options]

Subcommands:
  tui                   Launch interactive Textual TUI (default)
  search                FTS5 BM25 lexical or opt-in --hybrid / --semantic search
  doctor (check, lint)  Validate vault health, broken links, orphans & decay
  export (export-graph) Export graph to Mermaid, SVG, HTML, JSON, or DOT
  migrate               Enrich plain Markdown notes with frontmatter metadata
  ai                    AI note assistance (summarize, organize, config)
  mcp                   Run built-in safe MCP JSON-RPC 2.0 stdio server
  refactor              Deterministic cross-vault rename, redirect, broken & undo
  embed                 Opt-in semantic embedding index (index, status, clear)
```

### 1. Interactive TUI (`tui`)

```bash
schemarin                             # Launch TUI with active Vault Profile (or Guide Sandbox)
schemarin /path/to/my-vault           # Open a specific Markdown vault directly
schemarin tui --demo                  # Launch with in-memory demo vault
schemarin tui /path/to/vault --git-autocommit
schemarin tui --bench 500             # Benchmark force layout with 500 synthetic notes
```

### 2. Lexical, Semantic & Hybrid Search (`search`)

```bash
# Zero-config SQLite FTS5 BM25 search
schemarin search "epistemic claims" --vault /path/to/my-vault
schemarin search "quantum" --field title --limit 5 --json

# Opt-in RRF Hybrid or Semantic vector search (requires `schemarin embed index`)
schemarin search "confidence attenuation over time" --hybrid --vault /path/to/my-vault
schemarin search "knowledge decay" --semantic --embed-model nomic-embed-text
```

### 3. Built-In Safe MCP Server (`mcp`)

Connect external AI clients (Antigravity, Claude Desktop, Cursor) safely to your vault:

```bash
# Print ready-to-paste mcpServers JSON snippet
schemarin mcp --vault /path/to/my-vault --print-config

# Run JSON-RPC 2.0 stdio MCP server (stage_note writes to _staging/ only)
schemarin mcp --vault /path/to/my-vault

# Strict read-only mode (disables stage_note)
schemarin mcp --vault /path/to/my-vault --read-only
```

Zero-clone `mcpServers` config using `uvx`:

```json
{
  "mcpServers": {
    "schemarin": {
      "command": "uvx",
      "args": ["schemarin-tui", "mcp", "--vault", "/path/to/my-vault"]
    }
  }
}
```

- **Tools:** `search_vault`, `read_note`, `list_notes`, `get_neighborhood`, `vault_health`, `list_staging`, `stage_note` (disabled in `--read-only`), `preview_refactor`
- **Resources:** `schemarin://vault/summary`, `schemarin://note/<note_id>`

### 4. Deterministic Cross-Vault Refactor (`refactor`)

```bash
# List broken wikilinks grouped by target with closest match suggestions
schemarin refactor broken --vault /path/to/my-vault

# Preview unified diffs before touching disk
schemarin refactor rename con_old_id con_new_id --vault /path/to/my-vault --dry-run

# Atomically rename across frontmatter, body links, filename & embeddings
schemarin refactor rename con_old_id con_new_id --vault /path/to/my-vault

# Bulk-redirect a broken wikilink target across all notes
schemarin refactor redirect con_typo_id con_real_id --vault /path/to/my-vault

# Revert the latest refactor transaction
schemarin refactor undo --vault /path/to/my-vault
```

### 5. Opt-In Semantic Embeddings (`embed`)

Embeddings remain **disabled** until you configure an embedding model (in AI Profile Advanced Settings, `SCHEMARIN_EMBED_MODEL`, or `--model`):

```bash
schemarin embed status --vault /path/to/my-vault          # Local status check (no network calls)
schemarin embed index --vault /path/to/my-vault --model nomic-embed-text
schemarin embed index --vault /path/to/my-vault --rebuild # Full atomic rebuild / model switch
schemarin embed clear --vault /path/to/my-vault           # Delete .schemarin/embeddings.sqlite
```

### 6. Diagnostics, Export, Migration & AI CLI

```bash
schemarin doctor --vault /path/to/my-vault --strict --json
schemarin export --format html --node con_epistemic_claims --depth 2 -o ./graph.html
schemarin migrate --vault /path/to/my-vault --dry-run
schemarin ai config
schemarin ai summarize not_welcome_guide
schemarin ai organize /path/to/my-vault/_staging/clm_draft.md --vault /path/to/my-vault --apply
schemarin ai summarize not_welcome_guide --fallback       # Force offline heuristics
```

---

## AI Workbench & Configuration

Schemarin calls OpenAI-compatible or Anthropic HTTP endpoints using Python stdlib `urllib.request`:
- **Built-In Presets:** Anthropic, DeepSeek, Gemini (Google AI), Groq, OpenAI, OpenRouter, **LM Studio (Local)**, **Ollama (Local)**, and Custom.
- **Fail-Loud Policy:** Configured profiles default to `fallback_to_heuristic = False` and never silently swap in hardcoded models—provider HTTP errors are surfaced directly, while offline heuristics remain explicitly available via the `Heuristics` button or `--fallback`.
- **Reasoning / Thinking Support:** Configure `Reasoning / Thinking` (`Default`, `Off`, `Low`, `Medium`, `High`) and `Max Tokens` (default `4096`) under **Settings → AI Profiles → Advanced Settings**. Models returning `reasoning_content`, `<think>...</think>`, or Anthropic `thinking` blocks are parsed cleanly.

### 5-Tier Config Precedence
1. **CLI Flags / Explicit Args** (`--model`, `--fallback`)
2. **Active User Profile** (`~/.schemarin/profiles.json`, via footer AI badge or `Settings`)
3. **Environment Variables** (`OPENAI_API_KEY`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`, `GROQ_API_KEY`, `SCHEMARIN_AI_*`, `SCHEMARIN_EMBED_*`)
4. **Vault Config File** (`.schemarin/config.yaml` under `ai:`)
5. **Safe Defaults** (`https://api.openai.com/v1`, `gpt-4o-mini`, `30.0s`)

---

## Multilingual & Thai Terminal Display Tips

Schemarin supports UTF-8 multilingual vaults (Thai, CJK, Vietnamese, European, and combining-mark scripts) with Unicode NFC normalization, combining-mark-safe `#tags`, script-agnostic substring full-text search, display-width column alignment, and grapheme-safe wrapping.

Because terminals use a fixed monospace grid, scripts with stacked combining marks (such as **Thai**, Lao, Khmer, or Vietnamese) depend on your terminal's font fallback and line height:
- **Windows Terminal** (`Settings → Profiles → Defaults → Appearance` or `settings.json`):
  - Set `font.face` to include a balanced Thai fallback or Thai monospace font, e.g. `"Cascadia Mono, IBM Plex Sans Thai"`, `"Cascadia Mono, Sarabun"`, or **`Tlwg Mono`** / **`Noto Sans Mono, Noto Sans Thai Looped`**.
  - Set `font.lineHeight` to **`1.25` – `1.35`** so upper vowels and tone marks (`ิ ี ึ ื ่ ้`) do not clip against line edges.
- **Cross-platform HarfBuzz Terminals:** **WezTerm**, **Kitty**, and **Ghostty** also provide clean OpenType shaping for multilingual TUI reading.

---

## Epistemic Model & Governance

```text
  ┌─────────────────────────────────────────────────────────────┐
  │                 KNOWLEDGE GOVERNANCE LIFECYCLE              │
  └─────────────────────────────────────────────────────────────┘
                               │
         [ Quick Capture / External Agent via MCP stage_note ]
                               │
                               ▼
        ┌──────────────────────────────────────────────┐
        │   _staging/ Area (Candidate Governance)      │
        │   • Unverified hypotheses & MCP drafts       │
        │   • Provisional claims (pending/staging)     │
        └──────────────────────────────────────────────┘
                      │                    │
         [ Staging Bar: Approve ]   [ Staging Bar: Reject ]
           (claims -> active)      (rejected + Trash backup)
                      │                    │
                      ▼                    ▼
        ┌─────────────────────────┐  ┌──────────────────────┐
        │ Canonical Vault Folders │  │ ⊘ Rejected +         │
        │ • concept/   • entity/  │  │ .schemarin/trash/    │
        │ • claim/     • event/   │  │ (Restore / Purge /   │
        │ • procedure/ • place/   │  │  Undo anytime)       │
        │ • source/    • question/│  └──────────────────────┘
        │ • note/                 │
        └─────────────────────────┘
                      │
          [ Epistemic Half-Life Decay ]
                      │
                      ▼
        ┌──────────────────────────────────────────────┐
        │   Confidence Attenuation:                    │
        │   C_eff(t) = C_0 * 0.5 ^ (Δt / t_half)       │
        └──────────────────────────────────────────────┘
```

### The 9 Note Typologies

| Typology | Prefix | Glyph | Folder | Epistemic Role |
|:---|:---:|:---:|:---|:---|
| **Concept** | `con_` | `●` | `concept/` | Abstract theories, mental models, and definitions (`con_active_inference`) |
| **Entity** | `ent_` | `◆` | `entity/` | Concrete agents, authors, tools, systems, or organizations (`ent_kahneman`) |
| **Claim** | `clm_` | `◈` | `claim/` | Falsifiable atomic assertions requiring evidence (`clm_neural_scaling`) |
| **Procedure** | `prc_` | `▸` | `procedure/` | Reproducible protocols, algorithms, and workflows (`prc_daily_triage`) |
| **Event** | `evt_` | `▲` | `event/` | Temporal milestones, experiments, incidents, or meetings (`evt_calibration_zero`) |
| **Place** | `plc_` | `■` | `place/` | Physical, virtual, or laboratory locations (`plc_chamber_404`) |
| **Source** | `src_` | `◇` | `source/` | Primary literature, papers, references, and datasets (`src_okf_specification`) |
| **Question** | `qst_` | `◎` | `question/` | Open research questions and unresolved gaps (`qst_open_epistemic_tensions`) |
| **Note** | `not_` | `○` | `note/` | General thoughts, drafts, or unclassified records (`not_welcome_guide`) |

### Confidence Decay & Health Checks

Notes may define initial confidence $C_0 \in [0.0, 1.0]$, half-life $t_{1/2}$ in days, and optional affective valence $V \in [-1.0, +1.0]$. Effective confidence decays over time:

$$C_{\text{eff}}(t) = C_0 \times 0.5^{\frac{t - t_{\text{modified}}}{t_{1/2}}}$$

`schemarin doctor` and the in-app vault health check continuously flag:
1. **Broken wikilinks** (ignoring fenced ```` ``` ```` / `~~~` and inline `` `...` `` code spans plus `![[embed]]` assets)
2. **Asymmetric relationship cycles** (`part_of`, `parent_of`, `causes`, `subclass_of`, `contains`)
3. **Explicit contradiction links** (`contradicts`, `disputes`)
4. **Confidence anomalies** ($C_{\text{claim}} > C_{\text{note}} + 0.30$) and **opposing claim status clashes** (`active` vs `retracted`/`disputed`/`rejected`)

---

## Architecture & Repository Layout

Core parsing, search, history, refactoring, embeddings, AI transport, and MCP tooling are kept independent from the Textual UI layer (`schemarin/app.py`, `schemarin/modals.py`, `schemarin/graph.py`).

<details>
<summary>Repository layout</summary>

```text
Schemarin/
├── pyproject.toml                # PEP 621/639 packaging metadata (schemarin-tui v0.3.1) & console scripts
├── CHANGELOG.md                  # Release notes
├── README.md                     # Project overview, screenshots & CLI/MCP docs
├── AGENTS.md                     # Local engineering & UI style guardrails
├── .github/
│   ├── FUNDING.yml               # GitHub Sponsors configuration
│   └── workflows/
│       ├── ci.yml                # GitHub Actions CI (Python 3.10-3.15, Linux + Windows)
│       └── publish.yml           # OIDC Trusted Publishing to PyPI / TestPyPI
├── ai.py / app.py / graph.py / history.py / model.py / monkey_patches.py  # Root import shims
├── vault.tcss                    # Root stylesheet mirror (SHA256-identical to schemarin/vault.tcss)
├── docs/screenshots/             # README screenshots (excluded from installed Python package)
├── schemarin/                    # Python package
│   ├── __init__.py               # Package version (__version__ = "0.3.1") & public API
│   ├── model.py                  # Note schema, code-safe parser, FTS5, exporters, vault profiles
│   ├── templates.py              # Built-in Guide, Holiday Diary & Starter vault templates
│   ├── text_utils.py             # Multilingual grapheme, cell-width alignment, wrapping & Markdown
│   ├── history.py                # .schemarin/history/ snapshots, diffs & .schemarin/trash/
│   ├── ai.py                     # Fail-Loud multi-provider AI client, reasoning support, profiles
│   ├── refactor.py               # Deterministic cross-vault ID rename, broken-link redirect & undo
│   ├── embeddings.py             # Opt-in stdlib SQLite float32 vectors & RRF hybrid search
│   ├── mcp_server.py             # Safe JSON-RPC 2.0 stdio MCP server (_staging/ write quarantine)
│   ├── graph.py                  # Barnes-Hut / cKDTree physics engine & 2D Braille canvas
│   ├── modals.py                 # Shared spatial navigation helpers & TUI modal dialogs
│   ├── app.py                    # Main Textual application, screens & footer
│   ├── cli.py                    # Unified CLI entrypoint (tui/search/doctor/export/migrate/ai/mcp/refactor/embed)
│   ├── monkey_patches.py         # Custom Textual scrollbar/canvas helpers
│   └── vault.tcss                # Dark/light themes & control styles
└── tests/                        # Automated unit, integration & headless TUI tests
```

</details>

---

## Testing

The automated test suite isolates itself from `~/.schemarin` via [`tests/conftest.py`](https://github.com/ZenraiSilent/Schemarin/blob/main/tests/conftest.py) and exercises headless Textual screens, CLI JSON contracts, MCP quarantining, refactoring, embeddings, and multilingual rendering:

```bash
pip install -e ".[test]"
pytest -q --tb=short
```

---

## License

Released under the [MIT License](https://github.com/ZenraiSilent/Schemarin/blob/main/LICENSE). Copyright © 2026 ZenraiSilent.
