"""
schemarin.mcp_server — Safe built-in Model Context Protocol (MCP) server over JSON-RPC 2.0 stdio.

Exposes read/search/graph/audit tools plus a strictly quarantined `stage_note` writer
that only writes inside `<vault>/_staging/` with forced `governance: staging` and
`pending` claim statuses so human epistemic review remains authoritative.
"""
from __future__ import annotations

from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import sys
import time
from typing import Any, Callable, TextIO

try:
    from schemarin import __version__
    from schemarin.embeddings import (
        EmbeddingError,
        embedding_index_status,
        hybrid_search,
        resolve_embedding_config,
    )
    from schemarin.history import _atomic_write_text, get_earliest_revision_timestamp, snapshot_note
    from schemarin.model import (
        ALIASES,
        PREFIX,
        STAGING,
        TYPES,
        Claim,
        Link,
        Note,
        Vault,
        demo_vault,
        ensure_diary_vault,
        ensure_guide_vault,
        export_mermaid,
        load_vault,
        load_vault_profiles_store,
        normalize_nfc,
        render_note_markdown,
    )
    from schemarin.refactor import (
        plan_redirect_broken_link,
        plan_rename_note_id,
        validate_note_id,
    )
except ImportError:
    __version__ = "0.3.0"
    from embeddings import (
        EmbeddingError,
        embedding_index_status,
        hybrid_search,
        resolve_embedding_config,
    )
    from history import _atomic_write_text, get_earliest_revision_timestamp, snapshot_note
    from model import (
        ALIASES,
        PREFIX,
        STAGING,
        TYPES,
        Claim,
        Link,
        Note,
        Vault,
        demo_vault,
        ensure_diary_vault,
        ensure_guide_vault,
        export_mermaid,
        load_vault,
        load_vault_profiles_store,
        normalize_nfc,
        render_note_markdown,
    )
    from refactor import (
        plan_redirect_broken_link,
        plan_rename_note_id,
        validate_note_id,
    )


SUPPORTED_PROTOCOL_VERSIONS = ("2025-03-26", "2024-11-05")
_TYPE_TO_PREFIX = {typ: pre for pre, typ in PREFIX.items()}


def build_mcp_client_config(
    vault_path: str | Path | None = None,
    read_only: bool = False,
) -> dict[str, Any]:
    """Generate a ready-to-paste `mcpServers` JSON config block for MCP hosts."""
    args = ["-m", "schemarin.cli", "mcp"]
    if vault_path is not None:
        args.extend(["--vault", str(Path(vault_path).expanduser().resolve())])
    if read_only:
        args.append("--read-only")
    return {
        "mcpServers": {
            "schemarin": {
                "command": sys.executable,
                "args": args,
            }
        }
    }


def _slugify_from_title(title: str, note_type: str) -> str:
    prefix = _TYPE_TO_PREFIX.get(note_type, "not")
    clean_title = (title or "").strip()
    raw_slug = re.sub(r"[^a-z0-9]+", "_", clean_title.lower()).strip("_")
    if not raw_slug:
        digest = hashlib.sha1(clean_title.encode("utf-8", errors="replace")).hexdigest()[:8] if clean_title else "untitled"
        raw_slug = f"note_{digest}" if clean_title else "untitled"
    combined = f"{prefix}_{raw_slug}"[:80].rstrip("_-")
    if len(combined) < 2:
        combined = f"{prefix}_note"
    return combined


class SchemarinMCPServer:
    """Stateless-per-request JSON-RPC 2.0 MCP server backed by a Schemarin Vault."""

    def __init__(
        self,
        vault_path: Path | None = None,
        read_only: bool = False,
        vault_loader: Callable[[], Vault] | None = None,
    ) -> None:
        self.vault_path = Path(vault_path).expanduser().resolve() if vault_path else None
        self.read_only = bool(read_only)
        self.vault_loader = vault_loader

    def _load_vault(self) -> Vault:
        if self.vault_loader is not None:
            return self.vault_loader()
        if self.vault_path is not None:
            return load_vault(self.vault_path)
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

    # ── Tool Schema Registry ───────────────────────────────────────────────────

    def _tool_definitions(self) -> list[dict[str, Any]]:
        tools: list[dict[str, Any]] = [
            {
                "name": "search_vault",
                "description": (
                    "Search vault notes via SQLite FTS5 BM25 lexical search or optional RRF hybrid "
                    "semantic search. mode='auto' uses hybrid when configured & indexed, else lexical."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Search query text."},
                        "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 10},
                        "mode": {
                            "type": "string",
                            "enum": ["auto", "lexical", "hybrid", "semantic"],
                            "default": "auto",
                        },
                        "field": {"type": "string", "description": "Optional match_field filter (id, title, tag, claim, body)."},
                    },
                    "required": ["query"],
                },
            },
            {
                "name": "read_note",
                "description": "Read complete note metadata, epistemic claims, outgoing links, backlinks, broken links, and raw Markdown.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "note_id": {"type": "string", "description": "Target note ID (e.g. con_epistemic_claims)."},
                    },
                    "required": ["note_id"],
                },
            },
            {
                "name": "list_notes",
                "description": "List vault notes with optional group, tag, and governance filters.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "group": {"type": "string", "description": "Filter by group or type (entity, concept, event, place, procedure, claim, source, question, note, _staging, rejected)."},
                        "tag": {"type": "string", "description": "Filter by tag name."},
                        "governance": {"type": "string", "description": "Filter by governance status (confirmed, staging, candidate, etc.)."},
                        "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 50},
                    },
                },
            },
            {
                "name": "get_neighborhood",
                "description": "Traverse multi-hop graph neighborhood around a note, returning nodes, typed edges, and Mermaid subgraph.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "note_id": {"type": "string", "description": "Center note ID."},
                        "depth": {"type": "integer", "minimum": 1, "maximum": 5, "default": 2},
                        "min_weight": {"type": "number", "minimum": 0.0, "maximum": 1.0, "default": 0.0},
                    },
                    "required": ["note_id"],
                },
            },
            {
                "name": "vault_health",
                "description": "Run epistemic diagnostics: validation issues, broken links, conflicts, decaying notes, orphans, and staging counts.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "decay_threshold": {"type": "number", "minimum": 0.0, "maximum": 1.0, "default": 0.50},
                    },
                },
            },
            {
                "name": "list_staging",
                "description": "List all staging/candidate notes awaiting human review in _staging/.",
                "inputSchema": {"type": "object", "properties": {}},
            },
            {
                "name": "preview_refactor",
                "description": "Read-only dry-run preview of a deterministic cross-vault refactor (`rename_id` or `redirect_broken`).",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "action": {"type": "string", "enum": ["rename_id", "redirect_broken"]},
                        "old_id": {"type": "string", "description": "Existing note ID or broken link target."},
                        "new_id": {"type": "string", "description": "Replacement note ID."},
                    },
                    "required": ["action", "old_id", "new_id"],
                },
            },
        ]

        if not self.read_only:
            tools.insert(
                6,
                {
                    "name": "stage_note",
                    "description": (
                        "Safely write a draft note strictly inside `_staging/<note_id>.md` with "
                        "`governance: staging` and `pending` claim statuses for human review. "
                        "Cannot overwrite confirmed notes."
                    ),
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string"},
                            "body": {"type": "string"},
                            "note_type": {"type": "string", "enum": list(TYPES.keys()), "default": "note"},
                            "note_id": {"type": "string", "description": "Optional explicit note ID [a-z0-9_-]."},
                            "tags": {"type": "array", "items": {"type": "string"}},
                            "links": {
                                "type": "array",
                                "items": {
                                    "oneOf": [
                                        {"type": "string"},
                                        {
                                            "type": "object",
                                            "properties": {
                                                "target": {"type": "string"},
                                                "relation": {"type": "string"},
                                                "weight": {"type": "number"},
                                            },
                                            "required": ["target"],
                                        },
                                    ]
                                },
                            },
                            "claims": {
                                "type": "array",
                                "items": {
                                    "oneOf": [
                                        {"type": "string"},
                                        {
                                            "type": "object",
                                            "properties": {
                                                "text": {"type": "string"},
                                                "confidence": {"type": "number"},
                                                "source": {"type": "string"},
                                            },
                                            "required": ["text"],
                                        },
                                    ]
                                },
                            },
                            "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0, "default": 0.60},
                            "half_life": {"type": "integer", "minimum": 1, "default": 30},
                            "overwrite_staging": {"type": "boolean", "default": False},
                        },
                        "required": ["title", "body"],
                    },
                },
            )
        return tools

    # ── Tool Execution ─────────────────────────────────────────────────────────

    @staticmethod
    def _tool_ok(payload: Any) -> dict[str, Any]:
        return {
            "content": [{"type": "text", "text": json.dumps(payload, indent=2, ensure_ascii=False)}],
            "isError": False,
        }

    @staticmethod
    def _tool_err(msg: str) -> dict[str, Any]:
        return {
            "content": [{"type": "text", "text": str(msg)}],
            "isError": True,
        }

    @staticmethod
    def _opt_int(args: dict[str, Any], key: str, default: int, lo: int, hi: int) -> int:
        raw = args.get(key)
        val = default if raw is None or raw == "" else int(raw)
        return max(lo, min(hi, val))

    @staticmethod
    def _opt_float(args: dict[str, Any], key: str, default: float, lo: float, hi: float) -> float:
        raw = args.get(key)
        val = default if raw is None or raw == "" else float(raw)
        return max(lo, min(hi, val))

    def _call_search_vault(self, args: dict[str, Any]) -> dict[str, Any]:
        query = str(args.get("query") or "").strip()
        if not query:
            return self._tool_err("'query' is required and cannot be empty.")
        limit = self._opt_int(args, "limit", 10, 1, 100)
        mode = str(args.get("mode") or "auto").strip().lower()
        field_filter = str(args.get("field") or "").strip().lower()
        vault = self._load_vault()

        used_mode = "lexical"
        search_limit = max(limit * 10, len(vault.notes), 50) if field_filter else limit
        if mode == "lexical":
            hits = vault.search(query, limit=search_limit)
        elif mode in ("hybrid", "semantic"):
            try:
                cfg = resolve_embedding_config(vault_path=vault.root)
                hits = hybrid_search(vault, query, cfg, limit=search_limit, mode=mode)
                used_mode = mode
            except EmbeddingError as exc:
                return self._tool_err(str(exc))
        elif mode == "auto":
            status = embedding_index_status(vault)
            cfg = resolve_embedding_config(vault_path=vault.root)
            if (
                status.get("exists")
                and status.get("indexed_count", 0) > 0
                and cfg.model
                and (not status.get("model") or status.get("model") == cfg.model)
            ):
                try:
                    hits = hybrid_search(vault, query, cfg, limit=search_limit, mode="hybrid")
                    used_mode = "hybrid"
                except EmbeddingError as exc:
                    return self._tool_err(str(exc))
            else:
                hits = vault.search(query, limit=search_limit)
                used_mode = "lexical"
        else:
            return self._tool_err(f"Invalid search mode '{mode}'. Use 'auto', 'lexical', 'hybrid', or 'semantic'.")

        if field_filter:
            hits = [
                h for h in hits
                if h.match_field.lower() == field_filter
                or (
                    h.match_field.lower() in ("hybrid", "semantic")
                    and vault.note_matches_field(h.note, query, field_filter)
                )
            ]
        hits = hits[:limit]
        return self._tool_ok(
            {
                "query": query,
                "mode": used_mode,
                "count": len(hits),
                "results": [
                    {
                        "id": h.note.id,
                        "title": h.note.title,
                        "type": h.note.type,
                        "group": h.note.group,
                        "score": round(h.score, 2),
                        "match_field": h.match_field,
                        "snippet": h.snippet,
                        "tags": sorted(h.note.tags),
                        "confidence": h.note.confidence,
                    }
                    for h in hits
                ],
            }
        )

    def _call_read_note(self, args: dict[str, Any]) -> dict[str, Any]:
        nid = str(args.get("note_id") or "").strip().lower()
        if not nid:
            return self._tool_err("'note_id' is required.")
        vault = self._load_vault()
        note = vault.notes.get(nid)
        if note is None:
            return self._tool_err(f"Note '{nid}' not found in vault.")

        raw_md = ""
        if vault.root and note.file and (vault.root / note.file).exists():
            raw_md = (vault.root / note.file).read_text(encoding="utf-8", errors="replace")
        else:
            raw_md = render_note_markdown(note)

        eff = note.effective_confidence()
        if getattr(note, "created_explicit", False) and note.created > 0:
            created_ts = float(note.created)
        else:
            rev_ts = get_earliest_revision_timestamp(vault, note.id)
            cands = [t for t in (getattr(note, "created", 0.0), rev_ts, note.mtime) if t and t > 0]
            created_ts = min(cands) if cands else 0.0
        created_str = datetime.fromtimestamp(created_ts).strftime("%Y-%m-%d") if created_ts and created_ts > 0 else None
        updated_str = (
            datetime.fromtimestamp(note.mtime).strftime("%Y-%m-%d %H:%M:%S")
            if note.mtime and note.mtime > 0
            else None
        )
        return self._tool_ok(
            {
                "id": note.id,
                "title": note.title,
                "type": note.type,
                "group": note.group,
                "folder": note.folder,
                "file": note.file,
                "governance": note.governance or "confirmed",
                "confidence": note.confidence,
                "effective_confidence": round(eff, 4) if eff is not None else None,
                "valence": note.valence,
                "half_life": note.half_life,
                "pinned": note.pinned,
                "created": created_str,
                "updated": updated_str,
                "tags": sorted(note.tags),
                "claims": [
                    {
                        "id": c.id,
                        "text": c.text,
                        "status": c.status,
                        "confidence": c.confidence,
                        "source": c.source,
                    }
                    for c in note.claims
                ],
                "links": [
                    {"target": lk.target, "relation": lk.relation, "weight": lk.weight}
                    for lk in sorted(note.links.values(), key=lambda x: -x.weight)
                ],
                "backlinks": vault.backlinks(note.id),
                "broken_links": vault.broken_links(note.id),
                "body": note.body,
                "raw_markdown": raw_md,
            }
        )

    def _call_list_notes(self, args: dict[str, Any]) -> dict[str, Any]:
        group_f = str(args.get("group") or "").strip().lower()
        tag_f = normalize_nfc(str(args.get("tag") or "").strip().lstrip("#")).lower()
        gov_f = str(args.get("governance") or "").strip().lower()
        limit = self._opt_int(args, "limit", 50, 1, 500)
        vault = self._load_vault()

        items: list[dict[str, Any]] = []
        for nid in sorted(vault.notes):
            n = vault.notes[nid]
            if group_f and n.group.lower() != group_f and n.type.lower() != group_f:
                continue
            if tag_f and tag_f not in {normalize_nfc(t).lower() for t in n.tags}:
                continue
            eff_gov = (n.governance or "confirmed").lower()
            if gov_f and eff_gov != gov_f:
                continue
            items.append(
                {
                    "id": n.id,
                    "title": n.title,
                    "type": n.type,
                    "group": n.group,
                    "governance": n.governance or "confirmed",
                    "confidence": n.confidence,
                    "tags": sorted(n.tags),
                    "file": n.file,
                }
            )
            if len(items) >= limit:
                break
        return self._tool_ok({"count": len(items), "notes": items})

    def _call_get_neighborhood(self, args: dict[str, Any]) -> dict[str, Any]:
        nid = str(args.get("note_id") or "").strip().lower()
        depth = self._opt_int(args, "depth", 2, 1, 5)
        min_weight = self._opt_float(args, "min_weight", 0.0, 0.0, 1.0)
        vault = self._load_vault()
        if nid not in vault.notes:
            return self._tool_err(f"Note '{nid}' not found in vault.")

        # Filtered BFS respecting min_weight
        visited = {nid: 0}
        queue = [(nid, 0)]
        while queue:
            cur, d = queue.pop(0)
            if d >= depth:
                continue
            for nb in sorted(vault.neighbors.get(cur, ())):
                if vault.weight(cur, nb) < min_weight:
                    continue
                if nb not in visited and nb in vault.notes:
                    visited[nb] = d + 1
                    queue.append((nb, d + 1))

        sub_set = set(visited)
        nodes = [
            {
                "id": vault.notes[k].id,
                "title": vault.notes[k].title,
                "type": vault.notes[k].type,
                "hop": hop,
                "confidence": vault.notes[k].confidence,
            }
            for k, hop in sorted(visited.items(), key=lambda kv: (kv[1], kv[0]))
        ]
        edges = []
        for s in sorted(sub_set):
            for t, lk in vault.notes[s].links.items():
                if t in sub_set and lk.weight >= min_weight:
                    edges.append({"source": s, "target": t, "relation": lk.relation, "weight": lk.weight})

        return self._tool_ok(
            {
                "center": nid,
                "depth": depth,
                "nodes": nodes,
                "edges": edges,
                "mermaid": export_mermaid(vault, center_id=nid, depth=depth, min_weight=min_weight),
            }
        )

    def _call_vault_health(self, args: dict[str, Any]) -> dict[str, Any]:
        thresh = self._opt_float(args, "decay_threshold", 0.50, 0.0, 1.0)
        vault = self._load_vault()
        issues = vault.validate()
        broken = vault.all_broken_links()
        conflicts = vault.detect_conflicts()
        decaying = vault.decaying_notes(threshold=thresh)
        orphans = vault.orphans
        staging = [n.id for n in vault.notes.values() if n.group == STAGING]

        return self._tool_ok(
            {
                "notes_count": len(vault.notes),
                "edges_count": len(vault.edges),
                "clean": len(issues) == 0 and len(broken) == 0,
                "issues": issues,
                "broken_links": [{"source": s, "target": t} for s, t in broken],
                "conflicts": [{"note_id": s, "type": k, "detail": d} for s, k, d in conflicts],
                "decaying_notes": [
                    {"id": n.id, "effective_confidence": round(n.effective_confidence() or 0.0, 3)}
                    for n in decaying
                ],
                "orphans": orphans,
                "staging_notes": sorted(staging),
                "embedding_index": embedding_index_status(vault),
            }
        )

    def _call_list_staging(self, _args: dict[str, Any]) -> dict[str, Any]:
        vault = self._load_vault()
        staged: list[dict[str, Any]] = []
        for nid in sorted(vault.notes):
            n = vault.notes[nid]
            if n.group == STAGING:
                staged.append(
                    {
                        "id": n.id,
                        "title": n.title,
                        "type": n.type,
                        "governance": n.governance or "staging",
                        "file": n.file,
                        "confidence": n.confidence,
                        "claims_count": len(n.claims),
                        "broken_links": vault.broken_links(n.id),
                    }
                )
        return self._tool_ok({"count": len(staged), "staging": staged})

    def _call_stage_note(self, args: dict[str, Any]) -> dict[str, Any]:
        if self.read_only:
            return self._tool_err("Server is running in --read-only mode; 'stage_note' is disabled.")

        vault = self._load_vault()
        if vault.root is None:
            return self._tool_err("Cannot stage a note on an in-memory vault without root directory.")

        title = str(args.get("title") or "").strip()
        body = str(args.get("body") or "").strip()
        if not title:
            return self._tool_err("'title' is required.")
        if not body:
            return self._tool_err("'body' is required.")

        raw_type = str(args.get("note_type") or "note").strip().lower()
        norm_type = ALIASES.get(raw_type, raw_type)
        if norm_type not in TYPES:
            return self._tool_err(f"Invalid note_type '{raw_type}'. Allowed: {', '.join(TYPES.keys())}.")

        raw_id = args.get("note_id")
        if raw_id is not None and str(raw_id).strip():
            ok_id, norm_id, err = validate_note_id(str(raw_id))
            if not ok_id:
                return self._tool_err(err)
        else:
            norm_id = _slugify_from_title(title, norm_type)

        # Reject touching any confirmed/active note or note outside _staging/
        existing = vault.notes.get(norm_id)
        if existing is not None:
            folder_clean = existing.folder.replace("\\", "/").strip("/")
            inside_staging_dir = folder_clean == STAGING or folder_clean.startswith(f"{STAGING}/")
            if not (inside_staging_dir and existing.group == STAGING):
                return self._tool_err(
                    f"Refusing to modify active/confirmed note '{norm_id}'. "
                    "MCP writes are quarantined exclusively to new or existing `_staging/` notes."
                )

        staging_dir = (vault.root / STAGING).resolve()
        dest_path = (staging_dir / f"{norm_id}.md").resolve()
        if dest_path.parent != staging_dir:
            return self._tool_err("Security violation: staged path escaped `_staging/` directory.")

        overwrite = bool(args.get("overwrite_staging", False))
        if dest_path.exists() and not overwrite:
            return self._tool_err(
                f"Staging note '_staging/{norm_id}.md' already exists. Pass overwrite_staging=true to update it."
            )

        raw_tags = args.get("tags")
        if isinstance(raw_tags, str):
            raw_tags_list: list[Any] = [p.strip() for p in raw_tags.split(",") if p.strip()]
        elif isinstance(raw_tags, list):
            raw_tags_list = raw_tags
        elif raw_tags is None:
            raw_tags_list = []
        else:
            return self._tool_err("'tags' must be a list of strings.")
        tags = {normalize_nfc(str(t).strip().lstrip("#")) for t in raw_tags_list if str(t).strip()}

        raw_links = args.get("links")
        if isinstance(raw_links, str):
            raw_links_list: list[Any] = [raw_links] if raw_links.strip() else []
        elif isinstance(raw_links, list):
            raw_links_list = raw_links
        elif raw_links is None:
            raw_links_list = []
        else:
            return self._tool_err("'links' must be a list of targets or link objects.")

        links: dict[str, Link] = {}
        for item in raw_links_list:
            if isinstance(item, dict):
                raw_tgt = str(item.get("target") or "").strip()
                tgt = re.sub(r"^\[\[|\]\]$", "", raw_tgt).split("|", 1)[0].split("#", 1)[0].strip().lower()
                if tgt:
                    rel = str(item.get("relation") or "related").strip() or "related"
                    wt_raw = item.get("weight", 0.80)
                    wt = max(0.0, min(1.0, float(0.80 if wt_raw is None else wt_raw)))
                    links[tgt] = Link(tgt, rel, wt)
            elif isinstance(item, str) and item.strip():
                tgt = re.sub(r"^\[\[|\]\]$", "", item.strip()).split("|", 1)[0].split("#", 1)[0].strip().lower()
                if tgt:
                    links[tgt] = Link(tgt, "related", 0.80)

        raw_claims = args.get("claims")
        if isinstance(raw_claims, str):
            raw_claims_list: list[Any] = [raw_claims] if raw_claims.strip() else []
        elif isinstance(raw_claims, list):
            raw_claims_list = raw_claims
        elif raw_claims is None:
            raw_claims_list = []
        else:
            return self._tool_err("'claims' must be a list of claim strings or objects.")

        claims: list[Claim] = []
        eff_conf = self._opt_float(args, "confidence", 0.60, 0.0, 1.0)
        for idx, item in enumerate(raw_claims_list, start=1):
            if isinstance(item, dict):
                ctext = str(item.get("text") or "").strip()
                if not ctext:
                    continue
                c_conf_raw = item.get("confidence", eff_conf)
                c_conf = max(0.0, min(1.0, float(eff_conf if c_conf_raw is None else c_conf_raw)))
                c_src = str(item.get("source") or "").strip()
                claims.append(Claim(f"c{idx}", ctext, "pending", c_conf, c_src))
            elif isinstance(item, str) and item.strip():
                claims.append(Claim(f"c{idx}", item.strip(), "pending", eff_conf, ""))

        eff_hl = self._opt_int(args, "half_life", 30, 1, 36500)
        now_ts = time.time()
        note = Note(
            id=norm_id,
            title=title,
            body=body,
            tags=tags,
            links=links,
            folder=STAGING,
            type=norm_type,
            confidence=eff_conf,
            half_life=eff_hl,
            governance="staging",
            mtime=now_ts,
            created=now_ts,
            created_explicit=True,
            claims=claims,
            file=f"{STAGING}/{norm_id}.md",
        )
        markdown_text = render_note_markdown(note)
        if dest_path.exists() and existing is not None:
            snapshot_note(vault, existing, reason="pre_mcp_stage_overwrite")
        _atomic_write_text(dest_path, markdown_text)

        return self._tool_ok(
            {
                "status": "staged",
                "note_id": norm_id,
                "path": f"{STAGING}/{norm_id}.md",
                "governance": "staging",
                "claims_pending": len(claims),
            }
        )

    def _call_preview_refactor(self, args: dict[str, Any]) -> dict[str, Any]:
        action = str(args.get("action") or "").strip()
        old_id = str(args.get("old_id") or "").strip()
        new_id = str(args.get("new_id") or "").strip()
        vault = self._load_vault()

        if action == "rename_id":
            plan = plan_rename_note_id(vault, old_id, new_id)
        elif action == "redirect_broken":
            plan = plan_redirect_broken_link(vault, old_id, new_id)
        else:
            return self._tool_err(f"Unknown refactor action '{action}'. Use 'rename_id' or 'redirect_broken'.")

        if plan.error:
            return self._tool_err(plan.error)

        return self._tool_ok(
            {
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
        )

    # ── JSON-RPC 2.0 Dispatcher ────────────────────────────────────────────────

    @staticmethod
    def _rpc_result(req_id: Any, result: Any) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    @staticmethod
    def _rpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}

    def _dispatch_resource_read(self, uri: str) -> dict[str, Any]:
        vault = self._load_vault()
        if uri == "schemarin://vault/summary":
            payload = {
                "vault_root": str(vault.root) if vault.root else "demo_vault",
                "notes_count": len(vault.notes),
                "edges_count": len(vault.edges),
                "broken_links_count": len(vault.all_broken_links()),
                "conflicts_count": len(vault.detect_conflicts()),
                "staging_count": sum(1 for n in vault.notes.values() if n.group == STAGING),
                "embedding_index": embedding_index_status(vault),
            }
            return {
                "contents": [
                    {
                        "uri": uri,
                        "mimeType": "application/json",
                        "text": json.dumps(payload, indent=2, ensure_ascii=False),
                    }
                ]
            }
        if uri.startswith("schemarin://note/"):
            nid = uri[len("schemarin://note/") :].strip().lower()
            note = vault.notes.get(nid)
            if note is None:
                raise KeyError(f"Resource note '{nid}' not found.")
            if vault.root and note.file and (vault.root / note.file).exists():
                text = (vault.root / note.file).read_text(encoding="utf-8", errors="replace")
            else:
                text = render_note_markdown(note)
            return {
                "contents": [
                    {
                        "uri": uri,
                        "mimeType": "text/markdown",
                        "text": text,
                    }
                ]
            }
        raise KeyError(f"Unknown resource URI: {uri}")

    def handle_message(self, raw_msg: dict[str, Any]) -> dict[str, Any] | None:
        """Process one JSON-RPC 2.0 request or notification dictionary."""
        if not isinstance(raw_msg, dict) or raw_msg.get("jsonrpc") != "2.0":
            return self._rpc_error(raw_msg.get("id") if isinstance(raw_msg, dict) else None, -32600, "Invalid JSON-RPC 2.0 request.")

        method = raw_msg.get("method")
        if not isinstance(method, str) or not method:
            return self._rpc_error(raw_msg.get("id"), -32600, "Missing method.")

        # JSON-RPC notifications omit `id` and MUST NOT receive a response
        if "id" not in raw_msg:
            return None

        req_id = raw_msg["id"]
        params = raw_msg.get("params") or {}
        if not isinstance(params, dict):
            return self._rpc_error(req_id, -32602, "Params must be a JSON object.")

        if method == "initialize":
            client_proto = str(params.get("protocolVersion") or SUPPORTED_PROTOCOL_VERSIONS[0])
            chosen = client_proto if client_proto in SUPPORTED_PROTOCOL_VERSIONS else SUPPORTED_PROTOCOL_VERSIONS[0]
            return self._rpc_result(
                req_id,
                {
                    "protocolVersion": chosen,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"listChanged": False},
                    },
                    "serverInfo": {
                        "name": "schemarin-mcp",
                        "version": __version__,
                    },
                    "instructions": (
                        "Schemarin Vault MCP Server. Search & inspect notes safely. "
                        + (
                            "Running in --read-only mode (writes disabled)."
                            if self.read_only
                            else "Write drafts strictly via `stage_note` into `_staging/` for TUI review."
                        )
                    ),
                },
            )

        if method == "ping":
            return self._rpc_result(req_id, {})

        if method == "tools/list":
            return self._rpc_result(req_id, {"tools": self._tool_definitions()})

        if method == "tools/call":
            tname = params.get("name")
            targs = params.get("arguments") or {}
            if not isinstance(tname, str) or not isinstance(targs, dict):
                return self._rpc_error(req_id, -32602, "tools/call requires 'name' string and 'arguments' object.")
            dispatch = {
                "search_vault": self._call_search_vault,
                "read_note": self._call_read_note,
                "list_notes": self._call_list_notes,
                "get_neighborhood": self._call_get_neighborhood,
                "vault_health": self._call_vault_health,
                "list_staging": self._call_list_staging,
                "stage_note": self._call_stage_note,
                "preview_refactor": self._call_preview_refactor,
            }
            handler = dispatch.get(tname)
            if handler is None:
                return self._rpc_error(req_id, -32602, f"Unknown tool: {tname}")
            try:
                return self._rpc_result(req_id, handler(targs))
            except Exception as exc:
                return self._rpc_result(req_id, self._tool_err(f"Tool execution failed: {exc}"))

        if method == "resources/list":
            vault = self._load_vault()
            resources: list[dict[str, Any]] = [
                {
                    "uri": "schemarin://vault/summary",
                    "name": "Vault Summary",
                    "description": "High-level health, graph stats, staging queue, and embedding index status.",
                    "mimeType": "application/json",
                }
            ]
            for nid in sorted(vault.notes)[:200]:
                n = vault.notes[nid]
                resources.append(
                    {
                        "uri": f"schemarin://note/{n.id}",
                        "name": f"{n.id}: {n.title}",
                        "description": f"{n.type} ({n.governance or 'confirmed'})",
                        "mimeType": "text/markdown",
                    }
                )
            return self._rpc_result(req_id, {"resources": resources})

        if method == "resources/read":
            uri = str(params.get("uri") or "").strip()
            if not uri:
                return self._rpc_error(req_id, -32602, "resources/read requires 'uri'.")
            try:
                return self._rpc_result(req_id, self._dispatch_resource_read(uri))
            except KeyError as exc:
                return self._rpc_error(req_id, -32602, str(exc))

        return self._rpc_error(req_id, -32601, f"Method not found: {method}")

    def serve(
        self,
        in_stream: TextIO | None = None,
        out_stream: TextIO | None = None,
    ) -> int:
        """Serve newline-delimited JSON-RPC 2.0 requests over `stdio` until EOF."""
        if in_stream is None:
            if hasattr(sys.stdin, "reconfigure"):
                sys.stdin.reconfigure(encoding="utf-8", errors="replace")
            in_stream = sys.stdin
        if out_stream is None:
            if hasattr(sys.stdout, "reconfigure"):
                sys.stdout.reconfigure(encoding="utf-8", newline="\n")
            out_stream = sys.stdout

        for raw_line in in_stream:
            line = raw_line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError as exc:
                err = self._rpc_error(None, -32700, f"Parse error: {exc}")
                out_stream.write(json.dumps(err, ensure_ascii=False) + "\n")
                out_stream.flush()
                continue

            resp = self.handle_message(msg)
            if resp is not None:
                out_stream.write(json.dumps(resp, ensure_ascii=False) + "\n")
                out_stream.flush()
        return 0
