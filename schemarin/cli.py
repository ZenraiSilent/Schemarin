"""
cli.py — Unified Command Line Interface for Schemarin.

Provides smart pre-routed subcommands:
- `schemarin` / `schemarin [vault]` / `schemarin tui`: Launches Textual TUI
- `schemarin search <query>`: Fast SQLite FTS5 BM25 full-text search
- `schemarin doctor` (alias `check`): Vault health & epistemic validation
- `schemarin export` (alias `export-graph`): Graph export (mermaid, svg, html, json, dot)
- `schemarin migrate`: Plain Markdown frontmatter migration
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

from schemarin import __version__
from schemarin.model import (
    Vault,
    demo_vault,
    ensure_diary_vault,
    ensure_guide_vault,
    export_dot,
    export_html,
    export_json,
    export_mermaid,
    export_svg,
    load_vault,
    load_vault_profiles_store,
    migrate_vault_frontmatter,
)

SUBCOMMANDS = {
    "tui",
    "search",
    "doctor",
    "check",
    "lint",
    "export",
    "export-graph",
    "migrate",
    "ai",
    "mcp",
    "refactor",
    "embed",
}


def _resolve_vault(vault_arg: str | None = None) -> Vault:
    """Resolve vault from explicit path, active Vault Profile (Guide Vault on first launch), or demo fallback."""
    if vault_arg:
        p = Path(vault_arg).expanduser().resolve()
        if not p.exists():
            sys.stderr.write(f"Error: Vault path does not exist: {p}\n")
            sys.exit(1)
        return load_vault(p)
    try:
        active_id, profiles = load_vault_profiles_store()
        prof = profiles.get(active_id) or profiles.get("guide")
        if prof is not None:
            p = Path(prof.path).expanduser().resolve()
            if prof.is_guide or prof.id == "guide":
                ensure_guide_vault(p)
            elif prof.id == "diary":
                ensure_diary_vault(p)
            if p.exists():
                return load_vault(p)
    except Exception:
        pass
    return demo_vault()


def build_parser() -> argparse.ArgumentParser:
    """Build unified argument parser with subcommands."""
    parser = argparse.ArgumentParser(
        prog="schemarin",
        description="Schemarin — TUI Knowledge Graph and Epistemic Note Management System",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "-v", "--version", action="version", version=f"schemarin {__version__}"
    )

    subparsers = parser.add_subparsers(dest="subcommand", title="subcommands")

    # ── tui ──────────────────────────────────────────────────────────────────
    tui_p = subparsers.add_parser("tui", help="Launch interactive Textual TUI (default)")
    tui_p.add_argument(
        "vault_pos",
        nargs="?",
        default=None,
        metavar="vault_path",
        help="Path to vault directory",
    )
    tui_p.add_argument("--vault", dest="vault_opt", default=None, help="Path to vault directory")
    tui_p.add_argument("--demo", action="store_true", help="Force demo vault mode")
    tui_p.add_argument(
        "--git-autocommit", action="store_true", help="Enable git autocommit on save/review"
    )
    tui_p.add_argument(
        "--bench", type=int, default=None, metavar="N", help="Benchmark with synthetic vault of N nodes"
    )

    # ── search ───────────────────────────────────────────────────────────────
    search_p = subparsers.add_parser(
        "search", help="Fast full-text search via in-memory SQLite FTS5 BM25"
    )
    search_p.add_argument("query", help="Search query string or phrase")
    search_p.add_argument("--vault", default=None, help="Path to vault directory")
    search_p.add_argument(
        "--limit", type=int, default=20, help="Maximum number of search results (default: 20)"
    )
    search_p.add_argument(
        "--field", default=None, help="Filter search to specific field (id, title, tag, claim, body)"
    )
    mode_grp = search_p.add_mutually_exclusive_group()
    mode_grp.add_argument(
        "--hybrid", action="store_true", help="Combine FTS5 BM25 lexical + semantic vector similarity (RRF)"
    )
    mode_grp.add_argument(
        "--semantic", action="store_true", help="Rank purely by semantic cosine similarity from embeddings.sqlite"
    )
    search_p.add_argument("--embed-model", default=None, help="Embedding model ID override")
    search_p.add_argument("--embed-url", default=None, help="Embedding base URL override")
    search_p.add_argument("--json", action="store_true", help="Output results in JSON format")

    # ── doctor / check / lint ────────────────────────────────────────────────
    for name in ("doctor", "check", "lint"):
        doc_p = subparsers.add_parser(
            name, help="Validate vault health, broken links, orphans, and epistemic conflicts"
        )
        doc_p.add_argument("--vault", default=None, help="Path to vault directory")
        doc_p.add_argument(
            "--strict", action="store_true", help="Exit with 1 on warnings or decaying notes"
        )
        doc_p.add_argument("--json", action="store_true", help="Output diagnostics in JSON format")

    # ── export / export-graph ────────────────────────────────────────────────
    for name in ("export", "export-graph"):
        exp_p = subparsers.add_parser(
            name, help="Export graph to Mermaid, SVG, HTML, JSON, or DOT"
        )
        exp_p.add_argument("--vault", default=None, help="Path to vault directory")
        exp_p.add_argument(
            "-f",
            "--format",
            default="mermaid",
            choices=["mermaid", "svg", "html", "json", "dot"],
            help="Export format (default: mermaid)",
        )
        exp_p.add_argument(
            "-o", "--output", default=None, help="Output file path (default: stdout)"
        )
        exp_p.add_argument(
            "-n", "--node", default=None, help="Center note ID for neighborhood extraction"
        )
        exp_p.add_argument(
            "-d",
            "--depth",
            type=int,
            default=2,
            help="Neighborhood traversal depth (default: 2)",
        )

    # ── migrate ──────────────────────────────────────────────────────────────
    mig_p = subparsers.add_parser(
        "migrate", help="Enrich plain Markdown notes with OKF YAML frontmatter"
    )
    mig_p.add_argument("--vault", default=None, help="Path to vault directory")
    mig_p.add_argument(
        "--dry-run", action="store_true", help="Preview migration without modifying files"
    )
    mig_p.add_argument("--json", action="store_true", help="Output results in JSON format")

    # ── ai ───────────────────────────────────────────────────────────────────
    ai_p = subparsers.add_parser("ai", help="OpenAI-compatible AI note assistance")
    ai_sub = ai_p.add_subparsers(dest="ai_action", title="ai actions")

    ai_sum = ai_sub.add_parser("summarize", help="Summarize note content preserving claims")
    ai_sum.add_argument("note_path", nargs="?", default=None, help="Path to markdown note")
    ai_sum.add_argument("--vault", default=None, help="Path to vault directory")
    ai_sum.add_argument("--model", default=None, help="OpenAI model identifier")
    ai_sum.add_argument("--json", action="store_true", help="Output summary in JSON format")
    ai_sum.add_argument("--fallback", action="store_true", help="Force local heuristic fallback")

    ai_org = ai_sub.add_parser("organize", help="Organize and classify note typology and tags")
    ai_org.add_argument("note_path", nargs="?", default=None, help="Path to markdown note")
    ai_org.add_argument("--vault", default=None, help="Path to vault directory")
    ai_org.add_argument("--model", default=None, help="OpenAI model identifier")
    ai_org.add_argument("--json", action="store_true", help="Output classification in JSON format")
    ai_org.add_argument("--apply", action="store_true", help="Apply recommendations to note file")
    ai_org.add_argument("--fallback", action="store_true", help="Force local heuristic fallback")

    ai_cfg = ai_sub.add_parser("config", help="Display resolved AI configuration")
    ai_cfg.add_argument("--vault", default=None, help="Path to vault directory")
    ai_cfg.add_argument("--json", action="store_true", help="Output config in JSON format")

    # ── mcp ──────────────────────────────────────────────────────────────────
    mcp_p = subparsers.add_parser(
        "mcp", help="Run built-in Model Context Protocol (MCP) JSON-RPC stdio server"
    )
    mcp_p.add_argument("--vault", default=None, help="Path to vault directory")
    mcp_p.add_argument(
        "--read-only",
        action="store_true",
        help="Disable staging writes (read-only search, read, neighborhood & health inspection)",
    )
    mcp_p.add_argument(
        "--print-config",
        action="store_true",
        help="Print ready-to-paste mcpServers JSON snippet for Antigravity / Claude / Cursor",
    )

    # ── refactor ─────────────────────────────────────────────────────────────
    ref_p = subparsers.add_parser(
        "refactor", help="Deterministic cross-vault note ID rename and broken-link repair"
    )
    ref_sub = ref_p.add_subparsers(dest="refactor_action", title="refactor actions")

    ref_ren = ref_sub.add_parser("rename", help="Safely rename a note ID across all links and files")
    ref_ren.add_argument("old_id", help="Current note ID")
    ref_ren.add_argument("new_id", help="Replacement note ID")
    ref_ren.add_argument("--vault", default=None, help="Path to vault directory")
    ref_ren.add_argument("--dry-run", action="store_true", help="Preview unified diffs without modifying files")
    ref_ren.add_argument("--json", action="store_true", help="Output JSON result")

    ref_red = ref_sub.add_parser("redirect", help="Bulk redirect broken wikilinks/edges to an existing note")
    ref_red.add_argument("broken_target", help="Missing/broken target ID")
    ref_red.add_argument("new_target", help="Destination note ID")
    ref_red.add_argument("--vault", default=None, help="Path to vault directory")
    ref_red.add_argument("--dry-run", action="store_true", help="Preview unified diffs without modifying files")
    ref_red.add_argument("--json", action="store_true", help="Output JSON result")

    ref_brk = ref_sub.add_parser("broken", help="List grouped broken link targets and closest suggestions")
    ref_brk.add_argument("--vault", default=None, help="Path to vault directory")
    ref_brk.add_argument("--json", action="store_true", help="Output JSON list")

    ref_und = ref_sub.add_parser("undo", help="Revert the latest cross-vault refactor batch")
    ref_und.add_argument("--vault", default=None, help="Path to vault directory")
    ref_und.add_argument("--json", action="store_true", help="Output JSON result")

    # ── embed ────────────────────────────────────────────────────────────────
    emb_p = subparsers.add_parser(
        "embed", help="Opt-in semantic embedding index management (.schemarin/embeddings.sqlite)"
    )
    emb_sub = emb_p.add_subparsers(dest="embed_action", title="embed actions")

    emb_idx = emb_sub.add_parser("index", help="Synchronize or rebuild semantic vector index")
    emb_idx.add_argument("--vault", default=None, help="Path to vault directory")
    emb_idx.add_argument("--model", default=None, help="Embedding model ID override")
    emb_idx.add_argument("--base-url", default=None, help="Embedding base URL override")
    emb_idx.add_argument("--rebuild", action="store_true", help="Force full re-index / model switch")
    emb_idx.add_argument("--json", action="store_true", help="Output JSON stats")

    emb_st = emb_sub.add_parser("status", help="Show local embedding index status (no network calls)")
    emb_st.add_argument("--vault", default=None, help="Path to vault directory")
    emb_st.add_argument("--json", action="store_true", help="Output JSON status")

    emb_clr = emb_sub.add_parser("clear", help="Delete .schemarin/embeddings.sqlite")
    emb_clr.add_argument("--vault", default=None, help="Path to vault directory")
    emb_clr.add_argument("--json", action="store_true", help="Output JSON result")

    return parser


def parse_cli_args(
    parser: argparse.ArgumentParser, argv: list[str] | None = None
) -> argparse.Namespace:
    """Pre-route CLI arguments so default invocation routes to TUI."""
    raw_args = sys.argv[1:] if argv is None else argv

    if not raw_args:
        return parser.parse_args(["tui"])

    first = raw_args[0]
    if first in SUBCOMMANDS:
        return parser.parse_args(raw_args)

    if first.startswith("-"):
        if first in ("-h", "--help", "-v", "--version"):
            return parser.parse_args(raw_args)
        # Flags like --git-autocommit, --demo, --bench route to tui
        return parser.parse_args(["tui"] + raw_args)

    # Positional argument that is not a subcommand (e.g. `schemarin /path/to/vault`)
    return parser.parse_args(["tui"] + raw_args)


def cmd_tui(args: argparse.Namespace) -> int:
    """Execute interactive Textual TUI."""
    vault_path = args.vault_opt or args.vault_pos

    if args.demo:
        vault = demo_vault()
    elif args.bench is not None:
        from schemarin.model import synthetic_vault

        vault = synthetic_vault(args.bench)
    elif vault_path:
        p = Path(vault_path).expanduser().resolve()
        if not p.exists():
            sys.stderr.write(f"Error: Vault path does not exist: {p}\n")
            return 1
        vault = load_vault(p)
    else:
        vault = _resolve_vault(None)

    # Lazy import Textual VaultApp only when TUI is requested
    from schemarin.app import VaultApp

    app = VaultApp(vault, git_autocommit=args.git_autocommit)
    app.run()
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    """Execute FTS5 lexical or opt-in semantic/hybrid search and output results."""
    vault = _resolve_vault(args.vault)
    eff_limit = max(1, int(args.limit))
    use_hybrid = bool(getattr(args, "hybrid", False))
    use_semantic = bool(getattr(args, "semantic", False))

    if use_hybrid or use_semantic:
        from schemarin.embeddings import EmbeddingError, hybrid_search, resolve_embedding_config

    use_hybrid = getattr(args, "hybrid", False)
    fetch_lim = max(eff_limit * 10, len(vault.notes), 50) if args.field else eff_limit
    if use_hybrid or use_semantic:
        try:
            cfg = resolve_embedding_config(
                vault_path=vault.root,
                model=getattr(args, "embed_model", None),
                base_url=getattr(args, "embed_url", None),
            )
            mode = "semantic" if use_semantic else "hybrid"
            hits = hybrid_search(vault, args.query, cfg, limit=fetch_lim, mode=mode)
        except EmbeddingError as exc:
            if args.json:
                sys.stdout.write(json.dumps({"error": str(exc)}, indent=2, ensure_ascii=False) + "\n")
            else:
                sys.stderr.write(f"Error: {exc}\n")
            return 1
    else:
        hits = vault.search(args.query, limit=fetch_lim)

    if args.field:
        field_filter = args.field.strip().lower()
        hits = [
            h for h in hits
            if h.match_field.lower() == field_filter
            or (
                h.match_field.lower() in ("hybrid", "semantic")
                and vault.note_matches_field(h.note, args.query, field_filter)
            )
        ]
    hits = hits[: eff_limit]

    if args.json:
        payload = [
            {
                "id": h.note.id,
                "title": h.note.title,
                "type": h.note.type,
                "score": round(h.score, 2),
                "match_field": h.match_field,
                "snippet": h.snippet,
                "tags": sorted(h.note.tags),
                "confidence": h.note.confidence,
            }
            for h in hits
        ]
        sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
        return 0

    try:
        from rich.console import Console
        from rich.markup import escape as rich_escape
        from rich.table import Table
        from schemarin.model import TYPES

        console = Console()
        if not hits:
            console.print(f"[dim]No results found for query:[/dim] [bold]{rich_escape(args.query)}[/bold]")
            return 0

        table = Table(
            title=f"Schemarin Search: '{rich_escape(args.query)}' ({len(hits)} hit{'s' if len(hits) != 1 else ''})",
            border_style="dim",
        )
        table.add_column("Score", style="yellow", justify="right", width=7)
        table.add_column("Type", style="cyan", width=12)
        table.add_column("ID", style="bold green", width=24)
        table.add_column("Title", style="white")
        table.add_column("Field", style="magenta", width=8)
        table.add_column("Snippet", style="dim")

        for h in hits:
            glyph = TYPES.get(h.note.type, TYPES["note"])[1]
            snippet_clean = h.snippet.replace("\n", " ").strip()
            table.add_row(
                f"{h.score:.1f}",
                f"{glyph} {h.note.type}",
                rich_escape(h.note.id),
                rich_escape(h.note.title),
                rich_escape(h.match_field),
                rich_escape(snippet_clean),
            )
        console.print(table)
    except ImportError:
        for h in hits:
            sys.stdout.write(
                f"[{h.score:.1f}] {h.note.id}: {h.note.title} (matched in {h.match_field})\n"
                f"    {h.snippet}\n"
            )
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    """Validate vault health, detecting broken links, orphan notes, and conflicts."""
    vault = _resolve_vault(args.vault)
    issues = vault.validate()
    broken = vault.all_broken_links()
    orphans = vault.orphans
    decaying = vault.decaying_notes()
    conflicts = vault.detect_conflicts()

    is_clean = len(issues) == 0 and len(broken) == 0
    if args.strict and (orphans or decaying):
        is_clean = False

    vault_name = str(vault.root) if vault.root else "demo_vault"

    if args.json:
        payload = {
            "vault": vault_name,
            "notes_count": len(vault.notes),
            "clean": is_clean,
            "issues_count": len(issues),
            "issues": issues,
            "broken_links": broken,
            "orphans": orphans,
            "decaying": [n.id for n in decaying],
            "conflicts": [f"{s} ({t}): {d}" for s, t, d in conflicts],
        }
        sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
        return 0 if is_clean else 1

    try:
        from rich.console import Console
        from rich.markup import escape

        console = Console()
        console.print(
            f"[bold cyan]Schemarin Vault Doctor[/bold cyan] · [dim]{escape(vault_name)}[/dim] ({len(vault.notes)} notes)"
        )
        if is_clean:
            console.print("[bold green][OK] Vault is clean. No broken links or schema conflicts detected.[/bold green]")
            return 0
        else:
            console.print(f"[bold red][X] Vault validation detected {len(issues)} issue(s):[/bold red]")
            for issue in issues:
                console.print(f"  [red]-[/red] {escape(issue)}")
            if orphans:
                console.print(
                    f"  [yellow]- {len(orphans)} orphan note(s):[/yellow] {escape(', '.join(orphans[:8]))}"
                    f"{' ...' if len(orphans) > 8 else ''}"
                )
            if decaying:
                console.print(
                    f"  [yellow]- {len(decaying)} decaying note(s):[/yellow] "
                    f"{escape(', '.join(n.id for n in decaying[:8]))}{' ...' if len(decaying) > 8 else ''}"
                )
            return 1
    except ImportError:
        sys.stdout.write(f"Schemarin Vault Doctor: {vault_name} ({len(vault.notes)} notes)\n")
        if is_clean:
            sys.stdout.write("[OK] Vault is clean. No broken links or schema conflicts detected.\n")
            return 0
        else:
            sys.stdout.write(f"Found {len(issues)} issue(s):\n")
            for issue in issues:
                sys.stdout.write(f"  - {issue}\n")
            return 1


def cmd_export(args: argparse.Namespace) -> int:
    """Export graph representation."""
    vault = _resolve_vault(args.vault)
    fmt = args.format.lower()

    if fmt == "svg":
        content = export_svg(vault, center_id=args.node, depth=args.depth)
    elif fmt == "html":
        content = export_html(vault, center_id=args.node, depth=args.depth)
    elif fmt == "json":
        content = export_json(vault, center_id=args.node, depth=args.depth)
    elif fmt == "dot":
        content = export_dot(vault, center_id=args.node, depth=args.depth)
    else:  # mermaid
        content = export_mermaid(vault, center_id=args.node, depth=args.depth)

    if args.output and args.output != "-":
        from schemarin.history import _atomic_write_text

        out_path = Path(args.output).expanduser().resolve()
        _atomic_write_text(out_path, content)
        sys.stdout.write(f"[OK] Exported {fmt} to {out_path}\n")
    else:
        sys.stdout.write(content)
        if not content.endswith("\n"):
            sys.stdout.write("\n")
    return 0


def cmd_migrate(args: argparse.Namespace) -> int:
    """Migrate plain Markdown files to OKF YAML frontmatter."""
    vault = _resolve_vault(args.vault)
    count = migrate_vault_frontmatter(vault, dry_run=args.dry_run)
    vault_name = str(vault.root) if vault.root else "demo_vault"

    if args.json:
        payload = {
            "vault": vault_name,
            "dry_run": args.dry_run,
            "migrated": count,
        }
        sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
        return 0

    prefix = "[dry-run] Found" if args.dry_run else "[OK] Migrated"
    suffix = "candidate plain Markdown file(s) for migration" if args.dry_run else "plain Markdown file(s)"
    sys.stdout.write(f"{prefix} {count} {suffix} in {vault_name}\n")
    return 0


def cmd_ai(args: argparse.Namespace) -> int:
    """Handle AI subcommands by delegating to schemarin.ai."""
    try:
        import schemarin.ai as ai_mod
    except ImportError:
        sys.stderr.write("Error: schemarin.ai module is not available.\n")
        return 1

    action = getattr(args, "ai_action", None)
    if action == "summarize":
        if hasattr(ai_mod, "run_ai_summarize"):
            return ai_mod.run_ai_summarize(args)
        sys.stderr.write("Error: AI summarize handler not implemented in schemarin.ai.\n")
        return 1
    elif action == "organize":
        if hasattr(ai_mod, "run_ai_organize"):
            return ai_mod.run_ai_organize(args)
        sys.stderr.write("Error: AI organize handler not implemented in schemarin.ai.\n")
        return 1
    elif action == "config":
        if hasattr(ai_mod, "run_ai_config"):
            return ai_mod.run_ai_config(args)
        sys.stderr.write("Error: AI config handler not implemented in schemarin.ai.\n")
        return 1
    else:
        sys.stderr.write("Usage: schemarin ai {summarize|organize|config} ...\n")
        return 2


def cmd_mcp(args: argparse.Namespace) -> int:
    """Run built-in safe MCP server or print client JSON configuration."""
    from schemarin.mcp_server import SchemarinMCPServer, build_mcp_client_config

    vault_dir: Path | None = None
    if getattr(args, "vault", None):
        p = Path(args.vault).expanduser().resolve()
        if not p.exists():
            sys.stderr.write(f"Error: Vault path does not exist: {p}\n")
            return 1
        vault_dir = p

    if getattr(args, "print_config", False):
        cfg = build_mcp_client_config(vault_path=vault_dir, read_only=bool(getattr(args, "read_only", False)))
        sys.stdout.write(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n")
        return 0

    server = SchemarinMCPServer(vault_path=vault_dir, read_only=bool(getattr(args, "read_only", False)))
    return server.serve()


def cmd_refactor(args: argparse.Namespace) -> int:
    """Handle deterministic cross-vault refactoring subcommands."""
    from schemarin.refactor import (
        execute_refactor_plan,
        list_broken_link_targets,
        plan_redirect_broken_link,
        plan_rename_note_id,
        undo_last_refactor,
    )

    action = getattr(args, "refactor_action", None)
    if action not in ("rename", "redirect", "broken", "undo"):
        sys.stderr.write("Usage: schemarin refactor {rename|redirect|broken|undo} ...\n")
        return 2

    vault = _resolve_vault(getattr(args, "vault", None))
    as_json = bool(getattr(args, "json", False))

    if action == "broken":
        rows = list_broken_link_targets(vault)
        if as_json:
            sys.stdout.write(json.dumps({"broken_targets": rows}, indent=2, ensure_ascii=False) + "\n")
            return 0
        if not rows:
            sys.stdout.write("No broken links detected in vault.\n")
            return 0
        for row in rows:
            sug = f" -> suggestion: [[{row['suggested_target']}]]" if row["suggested_target"] else ""
            srcs = ", ".join(row["sources"][:5]) + ("..." if len(row["sources"]) > 5 else "")
            sys.stdout.write(f"  [[{row['target']}]] ({row['count']} note(s): {srcs}){sug}\n")
        return 0

    if action == "undo":
        res = undo_last_refactor(vault)
        payload = {
            "ok": res.ok,
            "tx_id": res.tx_id,
            "action": res.action,
            "old_id": res.old_id,
            "new_id": res.new_id,
            "modified_files": res.modified_files,
            "moved_files": [list(p) for p in res.moved_files],
            "error": res.error,
        }
        if as_json:
            sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
        elif res.ok:
            sys.stdout.write(
                f"[OK] Reverted {res.action} ({res.tx_id}): restored {res.modified_files} file(s)\n"
            )
        else:
            sys.stderr.write(f"Error: {res.error}\n")
        return 0 if res.ok else 1

    dry_run = bool(getattr(args, "dry_run", False))
    if action == "rename":
        plan = plan_rename_note_id(vault, args.old_id, args.new_id)
    else:
        plan = plan_redirect_broken_link(vault, args.broken_target, args.new_target)

    if plan.error:
        if as_json:
            sys.stdout.write(json.dumps({"ok": False, "error": plan.error}, indent=2, ensure_ascii=False) + "\n")
        else:
            sys.stderr.write(f"Error: {plan.error}\n")
        return 1

    if dry_run:
        payload = {
            "ok": True,
            "dry_run": True,
            "action": plan.action,
            "old_id": plan.old_id,
            "new_id": plan.new_id,
            "affected_files": len(plan.changes),
            "total_replacements": plan.total_replacements,
            "file_moves": [list(p) for p in plan.file_moves],
            "warnings": plan.warnings,
            "changes": [
                {
                    "note_id": ch.note_id,
                    "rel_path": ch.rel_path,
                    "new_rel_path": ch.new_rel_path,
                    "replacements": ch.replacements,
                    "unified_diff": ch.unified_diff,
                }
                for ch in plan.changes
            ],
        }
        if as_json:
            sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
        else:
            sys.stdout.write(
                f"[dry-run] {plan.action}: {plan.old_id} -> {plan.new_id} "
                f"({len(plan.changes)} file(s), {plan.total_replacements} ref(s))\n"
            )
            if plan.combined_diff:
                sys.stdout.write(plan.combined_diff + "\n")
        return 0

    res = execute_refactor_plan(vault, plan)
    if as_json:
        sys.stdout.write(
            json.dumps(
                {
                    "ok": res.ok,
                    "tx_id": res.tx_id,
                    "action": res.action,
                    "old_id": res.old_id,
                    "new_id": res.new_id,
                    "modified_files": res.modified_files,
                    "total_replacements": res.total_replacements,
                    "moved_files": [list(p) for p in res.moved_files],
                    "error": res.error,
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n"
        )
    elif res.ok:
        sys.stdout.write(
            f"[OK] {res.action}: {res.old_id} -> {res.new_id} "
            f"({res.modified_files} file(s), {res.total_replacements} link(s), tx={res.tx_id})\n"
        )
    else:
        sys.stderr.write(f"Error: {res.error}\n")
    return 0 if res.ok else 1


def cmd_embed(args: argparse.Namespace) -> int:
    """Handle opt-in semantic embedding index commands."""
    from schemarin.embeddings import (
        EmbeddingError,
        clear_embedding_index,
        embedding_index_status,
        index_vault,
        resolve_embedding_config,
    )

    action = getattr(args, "embed_action", None)
    if action not in ("index", "status", "clear"):
        sys.stderr.write("Usage: schemarin embed {index|status|clear} ...\n")
        return 2

    vault = _resolve_vault(getattr(args, "vault", None))
    as_json = bool(getattr(args, "json", False))

    if action == "status":
        st = embedding_index_status(vault)
        if as_json:
            sys.stdout.write(json.dumps(st, indent=2, ensure_ascii=False) + "\n")
        else:
            if not st["exists"]:
                sys.stdout.write(f"Embedding index: not initialized ({st['vault_notes']} vault notes)\n")
            else:
                sys.stdout.write(
                    f"Embedding index: {st['indexed_count']}/{st['vault_notes']} notes · "
                    f"model={st['model']} · dims={st['dims']} · {st['size_bytes']} bytes\n"
                )
        return 0

    if action == "clear":
        removed = clear_embedding_index(vault)
        if as_json:
            sys.stdout.write(json.dumps({"cleared": removed}, indent=2, ensure_ascii=False) + "\n")
        else:
            sys.stdout.write("[OK] Cleared embedding index.\n" if removed else "No embedding index existed.\n")
        return 0

    try:
        cfg = resolve_embedding_config(
            vault_path=vault.root,
            model=getattr(args, "model", None),
            base_url=getattr(args, "base_url", None),
        )
        stats = index_vault(vault, cfg, rebuild=bool(getattr(args, "rebuild", False)))
    except EmbeddingError as exc:
        if as_json:
            sys.stdout.write(json.dumps({"ok": False, "error": str(exc)}, indent=2, ensure_ascii=False) + "\n")
        else:
            sys.stderr.write(f"Error: {exc}\n")
        return 1

    if as_json:
        sys.stdout.write(
            json.dumps(
                {
                    "ok": True,
                    "indexed": stats.indexed,
                    "skipped": stats.skipped,
                    "deleted": stats.deleted,
                    "total": stats.total,
                    "model": stats.model,
                    "dims": stats.dims,
                    "db_path": stats.db_path,
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n"
        )
    else:
        sys.stdout.write(
            f"[OK] Indexed {stats.indexed} note(s) (skipped {stats.skipped}, deleted {stats.deleted}, "
            f"total {stats.total}) with {stats.model} ({stats.dims}d)\n"
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    """Unified main entry point."""
    for _stream in (sys.stdout, sys.stderr):
        if _stream is not None and hasattr(_stream, "reconfigure"):
            try:
                _stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    parser = build_parser()
    args = parse_cli_args(parser, argv)

    subcommand = args.subcommand or "tui"

    if subcommand == "tui":
        return cmd_tui(args)
    elif subcommand == "search":
        return cmd_search(args)
    elif subcommand in ("doctor", "check", "lint"):
        return cmd_doctor(args)
    elif subcommand in ("export", "export-graph"):
        return cmd_export(args)
    elif subcommand == "migrate":
        return cmd_migrate(args)
    elif subcommand == "ai":
        return cmd_ai(args)
    elif subcommand == "mcp":
        return cmd_mcp(args)
    elif subcommand == "refactor":
        return cmd_refactor(args)
    elif subcommand == "embed":
        return cmd_embed(args)
    else:
        parser.print_help(sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

