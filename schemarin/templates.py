"""Built-in vault templates for interactive sandboxes and starter workspaces."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta


VAULT_TEMPLATES: dict[str, str] = {
    "guide": "Guide / Feature Lab Sandbox (15 notes)",
    "diary": "Holiday Diary Sandbox (15 notes)",
    "starter": "Starter Template (3 notes)",
    "empty": "Empty Vault (0 notes)",
}

_GUIDE_GRAPH_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="420" height="220" viewBox="0 0 420 220">
  <rect width="420" height="220" rx="12" fill="#0F1115"/>
  <line x1="110" y1="110" x2="210" y2="55" stroke="#3B8A7A" stroke-width="2"/>
  <line x1="210" y1="55" x2="310" y2="110" stroke="#63C5AC" stroke-width="2"/>
  <line x1="110" y1="110" x2="210" y2="165" stroke="#63C5AC" stroke-width="2"/>
  <line x1="210" y1="165" x2="310" y2="110" stroke="#A6F7E2" stroke-width="2"/>
  <circle cx="110" cy="110" r="24" fill="#171B22" stroke="#7CE0C3" stroke-width="2"/>
  <circle cx="210" cy="55" r="22" fill="#171B22" stroke="#63C5AC" stroke-width="2"/>
  <circle cx="310" cy="110" r="24" fill="#171B22" stroke="#7CE0C3" stroke-width="2"/>
  <circle cx="210" cy="165" r="22" fill="#171B22" stroke="#F6C177" stroke-width="2"/>
  <text x="110" y="114" fill="#E6EDF3" font-family="monospace" font-size="11" text-anchor="middle">Guide</text>
  <text x="210" y="59" fill="#E6EDF3" font-family="monospace" font-size="11" text-anchor="middle">Claims</text>
  <text x="310" y="114" fill="#E6EDF3" font-family="monospace" font-size="11" text-anchor="middle">AI Gate</text>
  <text x="210" y="169" fill="#F6C177" font-family="monospace" font-size="11" text-anchor="middle">Staging</text>
</svg>
"""


@dataclass(frozen=True)
class TemplateFile:
    """Single file payload emitted when provisioning a vault template."""

    rel_path: str
    content: str
    mtime_days_ago: int = 0


def _iso_days_ago(days: int, today: date) -> str:
    return (today - timedelta(days=days)).isoformat()


def _most_recent_past_date(month: int, day: int, today: date) -> date:
    cand = date(today.year, month, day)
    if cand <= today:
        return cand
    return date(today.year - 1, month, day)


def _diary_created(month: int, day: int, mtime_days_ago: int, today: date) -> str:
    past_holiday = _most_recent_past_date(month, day, today)
    mtime_day = today - timedelta(days=mtime_days_ago)
    return min(past_holiday, mtime_day).isoformat()


def _guide_files(today: date) -> list[TemplateFile]:
    d = lambda n: _iso_days_ago(n, today)
    return [
        TemplateFile(
            "note/not_welcome_guide.md",
            f"""---
id: not_welcome_guide
title: "Welcome to Schemarin (Interactive Guide)"
type: note
confidence: 0.98
valence: 0.35
half_life: 365
governance: confirmed
pinned: true
created: {d(14)}
tags: [guide, onboarding, workflow]
---

Welcome to your **Schemarin Guide Sandbox** — a 15-note feature lab where you can explore every screen, editing popup, AI workbench gate, and epistemic metric safely. Reset this sandbox anytime from **Vault Profiles** in the topbar.

### 1. Clean Keyboard Navigation (No Shortcut Memorization)
- Use `Tab` / `Shift+Tab` to jump cleanly across workspace zones (Topbar, Sidebars, Action Bars, Footer).
- Use `Arrow Keys` (`Up`, `Down`, `Left`, `Right`) to move between chips, tabs, folders, pipeline stages, calendar cells, and graph nodes.
- Use `Enter` or `Space` to open or activate the focused item, and `Esc` to cancel or close modals.

### 2. Guided Feature Tour Across All 9 Note Types
- **Epistemic Claims & Links**: open [[con_epistemic_claims]] (explains, 0.95) and inspect [[src_okf_specification]] (defines, 0.90).
- **Markdown, Tables & Code Immunity**: open [[not_editor_markdown_lab]] (demonstrates, 0.92) to preview GFM tables, embedded diagrams, and asset links.
- **AI Workbench & Human Approval**: inspect [[ent_schemarin_ai]] (uses, 0.90) to run tab-by-tab analysis, Q&A, diff gates, and revision rollbacks.
- **Graph, Index & CLI / MCP**: review [[prc_graph_and_index_tour]] (guides, 0.88) and [[prc_cli_mcp_refactor]] (documents, 0.86).
- **Staging & Governance Health**: open [[con_vault_governance_lifecycle]] (explains, 0.88), triage [[clm_staging_hypothesis]] (reviews, 0.85) or [[prc_daily_triage]] (guides, 0.80), and check [[qst_open_epistemic_tensions]] (tracks, 0.82).

- [c1] Schemarin unifies governed Markdown notes, weighted knowledge graphs, and reversible human-in-the-loop workflows (active, conf: 0.98, src: ep_guide_01)
""",
            mtime_days_ago=0,
        ),
        TemplateFile(
            "concept/con_epistemic_claims.md",
            f"""---
id: con_epistemic_claims
title: "Epistemic Claims & Confidence Decay"
type: concept
confidence: 0.92
valence: 0.25
half_life: 180
governance: confirmed
pinned: true
created: {d(14)}
tags: [epistemology, claims, guide]
---

Every Schemarin note captures structured assertions (**claims**), a baseline **confidence** score (`0.00` to `1.00`), an affective **valence** (`-1.0` to `+1.0`), and a **half-life** decay interval in days.

Typed wikilinks connect nodes with explicit semantic relations and strength weights:
- [[not_welcome_guide]] (part_of, 0.90)
- [[ent_schemarin_ai]] (evaluated_by, 0.85)
- [[src_okf_specification]] (grounded_in, 0.92)
- Compare with [[clm_stale_benchmark_estimate]] (contrasts, 0.78) to see a fast-decaying claim (`half_life: 7`, edited 18 days ago) drop into warning territory on Home's **Needs attention** panel.

- [c1] Effective confidence decays over half_life days unless re-verified by fresh evidence (active, conf: 0.92, src: ep_guide_01)
- [c2] Source episode provenance links claims back to primary references in Index -> Sources (active, conf: 0.90, src: ep_guide_04)
""",
            mtime_days_ago=0,
        ),
        TemplateFile(
            "entity/ent_schemarin_ai.md",
            f"""---
id: ent_schemarin_ai
title: "Schemarin AI Workbench & Diff Gate"
type: entity
confidence: 0.90
valence: 0.40
half_life: 120
governance: confirmed
created: {d(12)}
tags: [ai, workbench, guide]
---

Click **AI Workbench** in the Notes action bar (or **AI Workbench** in the footer) to work across 4 dedicated tabs inside [[plc_knowledge_workbench]] (runs_inside, 0.84):

1. **Analyze & Tick**: review suggested tags, claims, and typed links before selectively applying them.
2. **Draft & Diff**: run streaming Q&A or prompt edits protected by a unified-diff approval gate.
3. **Cross-Vault**: scan for structural gaps, broken wikilinks, and epistemic tensions.
4. **Note History**: inspect `.schemarin/history/` revision diffs and roll back safely.

Configure cloud or local models (Gemini, Anthropic, OpenAI, LM Studio, Ollama) with **Fetch Models** and **Advanced Settings** (including **Reasoning / Thinking** effort) from the footer AI badge. Offline heuristics remain available on demand via **Heuristics**.

- [c1] All AI note modifications require human confirmation in Tab 2 Diff Gate and capture a pre-change snapshot (active, conf: 0.95, src: ep_guide_02)
- [c2] Supports [[not_welcome_guide]] (supports, 0.88) and extracts [[con_epistemic_claims]] (extracts, 0.85)
""",
            mtime_days_ago=0,
        ),
        TemplateFile(
            "note/not_editor_markdown_lab.md",
            f"""---
id: not_editor_markdown_lab
title: "Editor Toolbar, Tables & Asset Picker Lab"
type: note
confidence: 0.94
valence: 0.30
half_life: 365
governance: confirmed
pinned: true
created: {d(10)}
tags: [editor, markdown, assets, guide]
---

Press **Edit** above to try Schemarin's `#editor-format-bar` (`B`, `I`, `H1-H6`, `Link`, `List`, `Code`, `Quote`, `HR`, `Table`, `+Claim`), Header **Undo / Redo / Find & Replace**, and live **Preview**. Connected to [[not_welcome_guide]] (extends, 0.90) and [[evt_v03_architecture_milestone]] (shipped_in, 0.85).

> Tip: Press `Link` -> `URL / File / Image` to test the Vault Asset Picker with the bundled diagram below.

### Feature Matrix (GFM Table)
| Feature | Shortcut / Button | Purpose |
|:---|:---|:---|
| Insert Wikilink | `Link` (Mode 1) | Typed relationship + weight |
| Vault Asset Picker | `Link` (Mode 2) | Attach files from `assets/` |
| Atomic Replace All | Header Search icon | Single-Undo bulk text replacement |
| Draft Safety Guard | `Esc` / `Cancel` | Prompts before discarding unsaved edits |

### Code-Block Immunity & Embeds
Fenced code blocks and Obsidian image embeds are ignored by link/tag validation so examples never create false broken links:

```markdown
Inside code blocks: [[not_a_real_link]] and #not_a_tag stay inert.
```

![[assets/schemarin_graph_diagram.svg]]

Direct OS asset link: [Vault Graph Diagram](assets/schemarin_graph_diagram.svg)

- [c1] Fenced code blocks, inline backticks, and embed syntax are isolated from graph edge extraction (active, conf: 0.96, src: ep_guide_05)
""",
            mtime_days_ago=0,
        ),
        TemplateFile(
            "procedure/prc_graph_and_index_tour.md",
            f"""---
id: prc_graph_and_index_tour
title: "Graph Canvas & Multi-Tab Index Tour"
type: procedure
confidence: 0.91
valence: 0.25
half_life: 180
governance: confirmed
created: {d(11)}
tags: [graph, index, navigation, guide]
---

Use topbar tabs to move between visual clustering and structured lookup:

1. **Graph Screen**: explores the full vault via Barnes-Hut 2D Unicode Braille rendering inside [[plc_knowledge_workbench]] (visualizes, 0.88). Move node-to-node with arrow keys, toggle **Minimap**, filter by tag, adjust edge depth/weight threshold, or switch **Color By** mode (Type, Confidence, Governance, Valence).
2. **Index Screen**: switch between **Tags**, **Types** (all 9 OKF note types represented in this sandbox), **Relations**, and **Sources** (`ep_guide_01` through `ep_guide_06`).
3. **Home Activity Calendar**: inspect the Monochrome Mint heatmap on Home's right rail, click any active date to preview or jump straight to that day's notes, and review timestamps in Notes **Info** (`Created` & `Updated`).

Related: [[not_welcome_guide]] (part_of, 0.86), [[con_epistemic_claims]] (displays, 0.84).

- [c1] Combining spatial graph clustering with faceted FTS5 and Index filtering supports fast retrieval at scale (active, conf: 0.91, src: ep_guide_04)
""",
            mtime_days_ago=1,
        ),
        TemplateFile(
            "procedure/prc_cli_mcp_refactor.md",
            f"""---
id: prc_cli_mcp_refactor
title: "CLI, Safe MCP Quarantine & Cross-Vault Refactor"
type: procedure
confidence: 0.89
valence: 0.20
half_life: 180
governance: confirmed
created: {d(9)}
tags: [cli, mcp, refactor, embeddings, guide]
---

Schemarin ships headless automation tools documented in [[src_okf_specification]] (implements, 0.86) and [[evt_v03_architecture_milestone]] (introduced_in, 0.88):

- **Safe MCP Server (`schemarin mcp`)**: exposes read/search/audit tools plus quarantined `stage_note`, which writes exclusively under `_staging/` with `governance: staging`.
- **Cross-Vault Refactor (`Settings -> Refactor` or `schemarin refactor`)**: atomically renames note IDs or redirects broken wikilinks across YAML frontmatter, body links, filenames, and SQLite embeddings with unified-diff preview and batch **Undo**.
- **Opt-In Semantic & Hybrid Search (`schemarin embed` / `schemarin search --hybrid`)**: combines SQLite FTS5 BM25 lexical matching with float32 cosine similarity via Reciprocal Rank Fusion (`k = 60`). Zero network requests occur unless you configure an embedding model.

Related: [[ent_schemarin_ai]] (complements, 0.82), [[qst_open_epistemic_tensions]] (remediates, 0.80).

- [c1] Quarantining MCP agent writes inside _staging ensures human review remains authoritative (active, conf: 0.94, src: ep_guide_06)
""",
            mtime_days_ago=1,
        ),
        TemplateFile(
            "concept/con_vault_governance_lifecycle.md",
            f"""---
id: con_vault_governance_lifecycle
title: "Vault Governance Lifecycle & Recycle Bin"
type: concept
confidence: 0.90
valence: 0.15
half_life: 180
governance: confirmed
created: {d(13)}
tags: [governance, staging, history, guide]
---

Notes flow cleanly through three explicit governance stages:
- **staging**: isolated under `_staging/` awaiting review (try [[clm_staging_hypothesis]] (example_of, 0.85)).
- **candidate**: provisional items flagged for validation (see [[prc_daily_triage]] (example_of, 0.84)).
- **confirmed**: verified permanent knowledge organized by type folder (`concept/`, `entity/`, `note/`, `procedure/`, `event/`, `place/`, `source/`, `question/`).

Destructive actions remain reversible: **Reject** archives a copy into `.schemarin/trash/` while preserving governance history, **Delete** soft-moves notes to Recycle Bin (`Trash` in topbar), and **History** stores up to 30 snapshots per note.

- [c1] Reversible staging and Recycle Bin storage eliminate accidental knowledge loss during triage (active, conf: 0.90, src: ep_guide_03)
""",
            mtime_days_ago=2,
        ),
        TemplateFile(
            "_staging/clm_staging_hypothesis.md",
            f"""---
id: clm_staging_hypothesis
title: "Staging Candidate: Queue Triage Test"
type: claim
confidence: 0.65
valence: 0.15
half_life: 30
governance: staging
created: {d(3)}
tags: [staging, tutorial, review]
---

This candidate note sits in `_staging/` so you can practice using the **Staging Queue Bar** above Notes metadata.

Try clicking **Approve** to promote it into `claim/` (changing claim status from `pending` to `active`) and auto-advance to [[prc_daily_triage]] (next_in_queue, 0.80), or click **Reject** and **Undo** to test safe rollback.

- [c1] Reviewing staging candidates in a dedicated queue reduces unverified graph noise (pending, conf: 0.65, src: ep_guide_03)

Related: [[con_epistemic_claims]] (tests, 0.80), [[not_welcome_guide]] (related, 0.75), [[con_vault_governance_lifecycle]] (governed_by, 0.82)
""",
            mtime_days_ago=3,
        ),
        TemplateFile(
            "_staging/prc_daily_triage.md",
            f"""---
id: prc_daily_triage
title: "Daily Knowledge Triage Procedure"
type: procedure
confidence: 0.72
valence: 0.20
half_life: 60
governance: candidate
created: {d(4)}
tags: [staging, workflow, tutorial]
---

A simple repeatable loop for keeping your knowledge vault healthy:
1. Check **Needs attention** on **Home** for pending staging notes, broken links, orphans, or confidence decay.
2. Step through `_staging/` items using `Prev`, `Approve`, `Reject`, and `Next` in the **Staging Queue**.
3. Run **AI Workbench -> Cross-Vault** on key concepts to connect new insights into [[not_welcome_guide]] (extends, 0.82) and [[ent_schemarin_ai]] (uses, 0.78).

- [c1] Daily staging triage promotes validated notes to permanent type folders while archiving rejected drafts (pending, conf: 0.72, src: ep_guide_03)
""",
            mtime_days_ago=3,
        ),
        TemplateFile(
            "place/plc_knowledge_workbench.md",
            f"""---
id: plc_knowledge_workbench
title: "Knowledge Workbench Workspace"
type: place
confidence: 0.88
valence: 0.30
half_life: 365
governance: confirmed
created: {d(14)}
tags: [workspace, environment, guide]
---

The local filesystem workspace where plain Markdown files live alongside `.schemarin/` SQLite FTS5 caches, revision snapshots, recycle bin items, and optional semantic vector embeddings.

Hosts [[not_welcome_guide]] (anchors, 0.90), [[ent_schemarin_ai]] (runs_on, 0.86), and [[prc_graph_and_index_tour]] (rendered_in, 0.85).

- [c1] Plain Markdown storage keeps every vault portable across Git, external editors, and local tooling (active, conf: 0.88, src: ep_guide_01)
""",
            mtime_days_ago=4,
        ),
        TemplateFile(
            "event/evt_v03_architecture_milestone.md",
            f"""---
id: evt_v03_architecture_milestone
title: "Schemarin v0.3 Architecture Milestone"
type: event
confidence: 0.93
valence: 0.55
half_life: 365
governance: confirmed
created: {d(14)}
tags: [release, architecture, milestone, guide]
---

Milestone release combining four major pillars inside [[plc_knowledge_workbench]] (delivered_in, 0.84):
- Built-in JSON-RPC 2.0 MCP server and cross-vault deterministic refactoring ([[prc_cli_mcp_refactor]] (documented_by, 0.88))
- Editor formatting toolbar, vault asset picker, and find/replace ([[not_editor_markdown_lab]] (showcased_by, 0.86))
- Interactive Activity Calendar, Monochrome Mint right-rail Home redesign, and Note `Created`/`Updated` timestamps ([[con_epistemic_claims]] (tracks, 0.85))

- [c1] Architecture v0.3 unifies interactive TUI exploration with deterministic CLI and MCP workflows (active, conf: 0.93, src: ep_guide_06)
""",
            mtime_days_ago=5,
        ),
        TemplateFile(
            "source/src_okf_specification.md",
            f"""---
id: src_okf_specification
title: "Open Knowledge Format (OKF) Spec"
type: source
confidence: 0.95
valence: 0.20
half_life: 365
governance: confirmed
created: {d(14)}
tags: [specification, okf, schema, guide]
---

Primary format reference defining YAML frontmatter fields (`id`, `title`, `type`, `confidence`, `valence`, `half_life`, `governance`, `pinned`, `created`, `tags`), typed weighted wikilinks (`[[target]] (relation, weight)`), and structured claim bullets (`- [cN] Statement (status, conf: X, src: Y)`).

Referenced by [[con_epistemic_claims]] (specified_by, 0.92), [[con_vault_governance_lifecycle]] (formalizes, 0.88), and [[prc_cli_mcp_refactor]] (enforces, 0.86).

- [c1] Human-readable YAML plus Markdown keeps structured graph semantics inspectable without proprietary lock-in (active, conf: 0.95, src: ep_guide_01)
""",
            mtime_days_ago=5,
        ),
        TemplateFile(
            "question/qst_open_epistemic_tensions.md",
            f"""---
id: qst_open_epistemic_tensions
title: "Open Questions: Practice Health & Redirects"
type: question
confidence: 0.76
valence: -0.05
half_life: 90
governance: confirmed
created: {d(8)}
tags: [questions, tutorial, diagnostics]
---

This note intentionally demonstrates two vault diagnostics you can inspect on **Home -> Needs attention** and fix yourself:

1. **Intentional Broken Link**: points to [[con_unwritten_reference]] (references, 0.60) so Home reports `1 broken link`. Open **Settings -> Cross-Vault Refactor** or **AI Workbench -> Cross-Vault** to redirect or create the missing target.
2. **Disputed Claim**: carries a `disputed` claim alongside [[con_epistemic_claims]] (challenges, 0.80) and [[clm_stale_benchmark_estimate]] (reviews, 0.78).

- [c1] Exponential half-life decay should be paired with manual review rather than automatic deletion (disputed, conf: 0.68, src: ep_guide_05)
""",
            mtime_days_ago=6,
        ),
        TemplateFile(
            "note/not_unlinked_scratchpad.md",
            f"""---
id: not_unlinked_scratchpad
title: "Scratchpad: Unlinked Orphan Note"
type: note
confidence: 0.60
valence: 0.00
half_life: 90
governance: confirmed
created: {d(8)}
tags: [scratchpad, orphan, practice]
---

Quick sandbox capture with **no incoming or outgoing links yet**. Because it is isolated from the graph, Home's **Needs attention** surfaces it as an orphan note.

Practice fixing it: press **Edit**, click **Link**, connect it to a permanent note, and watch the orphan counter return to `0`.

- [c1] Intentional orphan examples help new users verify vault health diagnostics immediately (active, conf: 0.75, src: ep_guide_05)
""",
            mtime_days_ago=8,
        ),
        TemplateFile(
            "claim/clm_stale_benchmark_estimate.md",
            f"""---
id: clm_stale_benchmark_estimate
title: "Legacy Timing Estimate (Confidence Decay Demo)"
type: claim
confidence: 0.85
valence: -0.20
half_life: 7
governance: confirmed
created: {d(20)}
tags: [decay, benchmark, tutorial]
---

This note carries `confidence: 0.85` with a short `half_life: 7` days and an older modification timestamp (`18` days ago), letting you observe **effective confidence decay** (`0.85 -> ~0.14`) in the right-hand **Info** panel and under **Needs attention**.

Related baseline context: [[con_epistemic_claims]] (exemplifies, 0.82) and [[qst_open_epistemic_tensions]] (examined_by, 0.75).

- [c1] Older performance benchmarks without re-verification drop rapidly below active confidence thresholds (active, conf: 0.85, src: ep_guide_02)
""",
            mtime_days_ago=18,
        ),
        TemplateFile("assets/schemarin_graph_diagram.svg", _GUIDE_GRAPH_SVG, mtime_days_ago=10),
    ]


def _diary_files(today: date) -> list[TemplateFile]:
    dc = lambda m, day, ago: _diary_created(m, day, ago, today)
    return [
        TemplateFile(
            "note/not_diary_index.md",
            f"""---
id: not_diary_index
title: "Seasonal & Holiday Journal Hub"
type: note
confidence: 0.96
valence: 0.70
half_life: 365
governance: confirmed
pinned: true
created: {dc(1, 1, 0)}
tags: [diary, journal, seasons, hub]
---

A sample **personal diary vault** showing how Schemarin connects everyday memories, annual holidays, favorite places, hosting checklists, and year-end reflections into one navigable graph.

### Seasons & Milestones
- **Winter**: [[evt_new_years_eve]] (celebrates, 0.92), [[evt_christmas_eve_market]] (highlights, 0.94), [[evt_thanksgiving_dinner]] (gathers_at, 0.88)
- **Spring**: [[evt_valentines_day]] (remembers, 0.85), [[evt_spring_hanami_picnic]] (captures, 0.90)
- **Autumn**: [[evt_halloween_autumn_walk]] (explores, 0.82)

### Places, Rituals & Year-End Review
- Anchored around [[plc_home_kitchen]] (centers_on, 0.85), [[plc_winter_market]] (visits, 0.84), [[con_gratitude_rituals]] (reflects, 0.90), and [[qst_next_year_intentions]] (asks, 0.80).

- [c1] Tagging places, shared traditions, and mood valence turns scattered holiday notes into a meaningful personal timeline (active, conf: 0.96, src: ep_diary_01)
""",
            mtime_days_ago=0,
        ),
        TemplateFile(
            "event/evt_new_years_eve.md",
            f"""---
id: evt_new_years_eve
title: "New Year's Eve Midnight Countdown"
type: event
confidence: 0.92
valence: 0.75
half_life: 365
governance: confirmed
pinned: true
created: {dc(12, 31, 0)}
tags: [holiday, new_year, celebration, winter]
---

Stepped out onto the balcony just before midnight with sparklers, warm cider, and two notebooks open on the kitchen table. Before the fireworks started, everyone wrote three highlights from the closing year into [[ent_handwritten_cards]] (recorded_in, 0.88).

Connected reflections: [[con_gratitude_rituals]] (inspires, 0.90), [[qst_next_year_intentions]] (prompts, 0.86), and staged draft [[clm_new_year_resolution]] (sparks, 0.80).

- [c1] Reviewing favorite moments right before midnight makes year-to-year progress tangible rather than rushed (active, conf: 0.92, src: ep_diary_01)
""",
            mtime_days_ago=0,
        ),
        TemplateFile(
            "event/evt_thanksgiving_dinner.md",
            f"""---
id: evt_thanksgiving_dinner
title: "Thanksgiving Potluck & Gratitude Table"
type: event
confidence: 0.90
valence: 0.70
half_life: 365
governance: confirmed
created: {dc(11, 20, 0)}
tags: [holiday, thanksgiving, family, cooking]
---

Hosted an early Thanksgiving dinner in [[plc_home_kitchen]] (held_at, 0.92). Roasting squash, cranberry glaze, and cinnamon rolls at the same time felt hectic until we followed [[prc_holiday_hosting_checklist]] (guided_by, 0.88).

Before dessert, each guest shared one quiet moment they felt grateful for, echoing [[con_gratitude_rituals]] (embodies, 0.90) and [[not_diary_index]] (part_of, 0.82).

- [c1] Prep timelines cut oven bottlenecks on big dinner evenings without rushing conversations (active, conf: 0.90, src: ep_diary_02)
""",
            mtime_days_ago=0,
        ),
        TemplateFile(
            "event/evt_christmas_eve_market.md",
            f"""---
id: evt_christmas_eve_market
title: "Christmas Eve Lights & Stollen Walk"
type: event
confidence: 0.95
valence: 0.90
half_life: 365
governance: confirmed
pinned: true
created: {dc(12, 24, 0)}
tags: [holiday, christmas, winter, traditions]
---

Crisp December air and brass carols along [[plc_winter_market]] (took_place_at, 0.94). Picked up roasted almonds, beeswax candles, and cardamom loaves while picking out small notes to tuck beside [[ent_handwritten_cards]] (pairs_with, 0.86).

Origins researched in [[src_winter_traditions_almanac]] (illuminated_by, 0.84) and linked from [[not_diary_index]] (part_of, 0.88).

- [c1] Walking an unhurried evening market became the happiest anchor of the December calendar (active, conf: 0.95, src: ep_diary_03)
""",
            mtime_days_ago=0,
        ),
        TemplateFile(
            "event/evt_halloween_autumn_walk.md",
            f"""---
id: evt_halloween_autumn_walk
title: "Halloween Lantern Walk & Cider Night"
type: event
confidence: 0.88
valence: 0.45
half_life: 365
governance: confirmed
created: {dc(10, 31, 1)}
tags: [holiday, halloween, autumn, outdoors]
---

An early dusk walk past carved porch pumpkins followed by spiced tea back in [[plc_home_kitchen]] (ended_at, 0.85). Cold drizzle cut the walk a bit short, though the quiet autumn streets made great thinking time ahead of [[src_winter_traditions_almanac]] (connects, 0.78).

- [c1] Seasonal walks mark autumn's transition even when weather forces an early return indoors (active, conf: 0.88, src: ep_diary_02)
""",
            mtime_days_ago=1,
        ),
        TemplateFile(
            "place/plc_home_kitchen.md",
            f"""---
id: plc_home_kitchen
title: "Home Kitchen & Wooden Dining Table"
type: place
confidence: 0.94
valence: 0.65
half_life: 365
governance: confirmed
created: {dc(11, 15, 1)}
tags: [place, home, hosting, cooking]
---

The warm hub behind almost every gathering in this journal: bread dough proofing near the window, handwritten place cards, and late-night tea after guests head home.

Recurring setting for [[evt_thanksgiving_dinner]] (hosts, 0.92), [[evt_halloween_autumn_walk]] (warms_up, 0.84), [[prc_holiday_hosting_checklist]] (organized_for, 0.90), and [[evt_valentines_day]] (hosts, 0.85).

- [c1] Most memorable family conversations happen around shared cooking prep rather than formal dinners alone (active, conf: 0.94, src: ep_diary_02)
""",
            mtime_days_ago=1,
        ),
        TemplateFile(
            "event/evt_valentines_day.md",
            f"""---
id: evt_valentines_day
title: "Valentine's Evening Pancakes & Letters"
type: event
confidence: 0.90
valence: 0.80
half_life: 365
governance: confirmed
created: {dc(2, 14, 2)}
tags: [holiday, valentines, winter, kindness]
---

Skipped crowded restaurant reservations and made strawberry crepes at [[plc_home_kitchen]] (cooked_at, 0.86) alongside fountain-pen notes drafted using [[ent_handwritten_cards]] (uses, 0.90).

- [c1] Quiet homemade rituals feel more personal than last-minute bookings on Valentine's Day (active, conf: 0.90, src: ep_diary_04)
""",
            mtime_days_ago=2,
        ),
        TemplateFile(
            "procedure/prc_holiday_hosting_checklist.md",
            f"""---
id: prc_holiday_hosting_checklist
title: "Stress-Free Holiday Hosting Checklist"
type: procedure
confidence: 0.91
valence: 0.35
half_life: 365
governance: confirmed
created: {dc(11, 10, 3)}
tags: [procedure, hosting, checklist, holiday]
---

Simple kitchen countdown refined across [[evt_thanksgiving_dinner]] (used_for, 0.88) and [[plc_home_kitchen]] (applied_in, 0.90):

| Window | Task | Owner / Note |
|:---|:---|:---|
| T - 3 days | Finalize guest headcount & dietary notes | Send group check-in |
| T - 1 day | Chop aromatics, chill drinks, set serving dishes | Frees oven space |
| Morning of | Simmer broth / mulled cider on back burner | Warm aroma on arrival |
| T - 30 min | Clear counter + light candles | Keep hosting relaxed |

- [c1] Shifting prep one day earlier protects time with guests on the actual holiday evening (active, conf: 0.91, src: ep_diary_02)
""",
            mtime_days_ago=3,
        ),
        TemplateFile(
            "_staging/clm_new_year_resolution.md",
            f"""---
id: clm_new_year_resolution
title: "Resolution Draft: Monthly Film Walk & Print"
type: claim
confidence: 0.74
valence: 0.60
half_life: 30
governance: staging
created: {_iso_days_ago(3, today)}
tags: [staging, resolution, photography, new_year]
---

New Year's resolution queued in `_staging/` after [[evt_new_years_eve]] (inspired_by, 0.82) and [[qst_next_year_intentions]] (answers, 0.80): walk one neighborhood festival each season with a compact camera and print five keepsake photos by year-end.

Try clicking **Approve** above to promote this goal into your confirmed claims, or **Reject** to archive it cleanly.

- [c1] Printing physical keepsake frames builds a richer annual archive than uncurated phone folders (pending, conf: 0.74, src: ep_diary_05)
""",
            mtime_days_ago=3,
        ),
        TemplateFile(
            "entity/ent_handwritten_cards.md",
            f"""---
id: ent_handwritten_cards
title: "Heavyweight Stationery & Wax Seals"
type: entity
confidence: 0.89
valence: 0.70
half_life: 365
governance: confirmed
created: {dc(2, 10, 4)}
tags: [entity, letters, keepsakes, gifts]
---

Cotton postcards, dark-green ink, and pine wax seals tucked into the top desk drawer. Used across [[evt_valentines_day]] (featured_in, 0.88), [[evt_christmas_eve_market]] (paired_with, 0.85), and [[evt_new_years_eve]] (archived_in, 0.86).

- [c1] Tangible paper cards outlast instant messages as seasonal keepsakes (active, conf: 0.89, src: ep_diary_04)
""",
            mtime_days_ago=4,
        ),
        TemplateFile(
            "place/plc_winter_market.md",
            f"""---
id: plc_winter_market
title: "Old Town Winter Square Market"
type: place
confidence: 0.92
valence: 0.80
half_life: 365
governance: confirmed
created: {dc(12, 20, 4)}
tags: [place, market, winter, lights]
---

Cobblestone square strung with warm amber bulbs, timber pastry stalls, and mulled spice stands every December. Core setting of [[evt_christmas_eve_market]] (hosts, 0.94) and discussed in [[src_winter_traditions_almanac]] (documented_in, 0.82).

- [c1] Outdoor winter markets create instant shared warmth even on freezing evenings (active, conf: 0.92, src: ep_diary_03)
""",
            mtime_days_ago=4,
        ),
        TemplateFile(
            "event/evt_spring_hanami_picnic.md",
            f"""---
id: evt_spring_hanami_picnic
title: "Spring Cherry Blossom & Easter Picnic"
type: event
confidence: 0.91
valence: 0.85
half_life: 365
governance: confirmed
created: {dc(4, 4, 5)}
tags: [holiday, spring, picnic, blossom]
---

Afternoon picnic blanket beneath pale cherry petals along the riverfront park — fresh berries, pastel boiled eggs, and sketching holiday postcards in open sunlight. Linked back to [[not_diary_index]] (part_of, 0.84) and [[con_gratitude_rituals]] (renews, 0.80).

- [c1] Celebrating spring bloom restores energy after quiet winter months (active, conf: 0.91, src: ep_diary_06)
""",
            mtime_days_ago=5,
        ),
        TemplateFile(
            "question/qst_next_year_intentions.md",
            f"""---
id: qst_next_year_intentions
title: "What Should Next Year's Seasons Protect Most?"
type: question
confidence: 0.84
valence: 0.30
half_life: 180
governance: confirmed
created: {dc(11, 18, 5)}
tags: [question, reflection, goals]
---

Open reflection carried from [[evt_new_years_eve]] (follows, 0.85) and [[con_gratitude_rituals]] (extends, 0.84):

1. Which recurring gatherings gave real energy rather than obligation?
2. Can slow analog habits like [[clm_new_year_resolution]] (explores, 0.80) replace rushed December checklists?

- [c1] Protecting two unhurried weekends per season preserves holiday joy better than packed itineraries (active, conf: 0.84, src: ep_diary_05)
""",
            mtime_days_ago=5,
        ),
        TemplateFile(
            "source/src_winter_traditions_almanac.md",
            f"""---
id: src_winter_traditions_almanac
title: "Almanac of Winter Light & Solstice Folklore"
type: source
confidence: 0.90
valence: 0.40
half_life: 365
governance: confirmed
created: {dc(12, 5, 6)}
tags: [source, folklore, history, holidays]
---

Illustrated reference book tracing how midwinter lantern walks, evergreen wreaths, and open-air winter fairs evolved across Europe and East Asia. Connects [[evt_christmas_eve_market]] (contextualizes, 0.84), [[plc_winter_market]] (describes, 0.82), and [[evt_halloween_autumn_walk]] (traces, 0.76).

- [c1] Many modern winter celebrations borrow symbolism from earlier solstice light and harvest customs (active, conf: 0.90, src: ep_diary_03)
""",
            mtime_days_ago=6,
        ),
        TemplateFile(
            "concept/con_gratitude_rituals.md",
            f"""---
id: con_gratitude_rituals
title: "Small Shared Gratitude Rituals"
type: concept
confidence: 0.93
valence: 0.75
half_life: 365
governance: confirmed
created: {dc(11, 12, 7)}
tags: [concept, gratitude, habits, diary]
---

Recurring pattern observed across [[evt_thanksgiving_dinner]] (practiced_in, 0.90), [[evt_new_years_eve]] (practiced_in, 0.88), and [[evt_spring_hanami_picnic]] (echoed_in, 0.80): tiny shared rituals anchor memory far more reliably than expensive decorations.

Connected to [[not_diary_index]] (anchors, 0.88) and [[qst_next_year_intentions]] (guides, 0.84).

- [c1] Brief spoken or written gratitude rituals deepen holiday warmth across every season (active, conf: 0.93, src: ep_diary_02)
""",
            mtime_days_ago=7,
        ),
    ]


def _starter_files(today: date) -> list[TemplateFile]:
    today_iso = today.isoformat()
    return [
        TemplateFile(
            "note/not_workspace_index.md",
            f"""---
id: not_workspace_index
title: "Workspace Index"
type: note
confidence: 0.90
half_life: 180
governance: confirmed
pinned: true
created: {today_iso}
tags: [index, workspace]
---

Central starting point for your personal Schemarin vault.
- Core concept: [[con_core_topic]] (relates, 0.85)
- Pending inbox capture: [[clm_inbox_capture]] (tracks, 0.75)

- [c1] Workspace index anchors active projects and evergreen concepts (active, conf: 0.90, src: ep_starter_01)
""",
            mtime_days_ago=0,
        ),
        TemplateFile(
            "concept/con_core_topic.md",
            f"""---
id: con_core_topic
title: "Core Topic"
type: concept
confidence: 0.85
half_life: 180
governance: confirmed
created: {today_iso}
tags: [concept, core]
---

Define your primary domain concepts here and connect them back to [[not_workspace_index]] (part_of, 0.85).

- [c1] Linking atomic concepts improves retrieval in search and graph traversal (active, conf: 0.85, src: ep_starter_01)
""",
            mtime_days_ago=0,
        ),
        TemplateFile(
            "_staging/clm_inbox_capture.md",
            f"""---
id: clm_inbox_capture
title: "Inbox Capture Candidate"
type: claim
confidence: 0.60
half_life: 30
governance: staging
created: {today_iso}
tags: [inbox, staging]
---

Sample staging note connected to [[not_workspace_index]] (related, 0.75) and [[con_core_topic]] (relates, 0.70).

- [c1] Newly captured thoughts enter staging before verification (pending, conf: 0.60, src: ep_starter_02)
""",
            mtime_days_ago=0,
        ),
    ]


def build_template_files(template: str, today: date | None = None) -> list[TemplateFile]:
    """Build deterministic template file payloads for 'guide', 'diary', 'starter', or 'empty'."""
    ref_today = today or date.today()
    tmpl = (template or "empty").strip().lower()
    if tmpl == "guide":
        return _guide_files(ref_today)
    if tmpl == "diary":
        return _diary_files(ref_today)
    if tmpl == "starter":
        return _starter_files(ref_today)
    return []
