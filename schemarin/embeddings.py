"""
schemarin.embeddings — Opt-in zero-dependency semantic embeddings and RRF hybrid search.

Uses only Python's standard library (`urllib.request`, `sqlite3`, `array`, `math`, `operator`):
- Disabled by default (`embedding_model == ""`): zero unsolicited network calls or SQLite files.
- Strict Fail-Loud contract: surfaces exact provider HTTP errors without stale fallback models.
- Stores L2-normalized float32 unit vectors in `<vault>/.schemarin/embeddings.sqlite`.
"""
from __future__ import annotations

import array
from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
import math
import operator
import os
from pathlib import Path
import sqlite3
import sys
import time
from typing import Any
import urllib.error
from urllib.parse import urlparse
import urllib.request

try:
    from schemarin.ai import (
        _extract_http_error_detail,
        _is_local_endpoint,
        _resolve_provider_env_key,
        mask_api_key,
        resolve_active_profile_info,
    )
    from schemarin.model import Note, SearchHit, Vault
    from schemarin.text_utils import truncate_cells
except ImportError:
    from ai import (
        _extract_http_error_detail,
        _is_local_endpoint,
        _resolve_provider_env_key,
        mask_api_key,
        resolve_active_profile_info,
    )
    from model import Note, SearchHit, Vault
    from text_utils import truncate_cells


MAX_EMBED_CHARS = 6000
_DEFAULT_BATCH_SIZE = 16


class EmbeddingError(RuntimeError):
    """Base error raised for semantic embedding configuration or transport failures."""


class EmbeddingConfigError(EmbeddingError):
    """Raised when embeddings are invoked without required model, endpoint, or key."""


class EmbeddingHTTPError(EmbeddingError):
    """Raised on HTTP/network failure from the configured `/embeddings` endpoint."""


class EmbeddingModelMismatchError(EmbeddingError):
    """Raised when the configured embedding model differs from `.schemarin/embeddings.sqlite`."""


@dataclass
class EmbeddingConfig:
    """Resolved settings for an OpenAI-compatible `/embeddings` endpoint."""

    model: str = ""
    base_url: str = "https://api.openai.com/v1"
    api_key: str = ""
    timeout: float = 30.0
    max_retries: int = 2
    batch_size: int = _DEFAULT_BATCH_SIZE

    def __repr__(self) -> str:
        return (
            f"EmbeddingConfig(model={self.model!r}, base_url={self.base_url!r}, "
            f"api_key={mask_api_key(self.api_key)!r}, timeout={self.timeout}, "
            f"max_retries={self.max_retries}, batch_size={self.batch_size})"
        )


@dataclass
class IndexStats:
    """Summary returned after building or synchronizing the vault embedding index."""

    indexed: int
    skipped: int
    deleted: int
    total: int
    model: str
    dims: int
    db_path: str


def _same_origin(url_a: str, url_b: str) -> bool:
    pa = urlparse((url_a or "").strip())
    pb = urlparse((url_b or "").strip())
    return bool(pa.netloc) and (pa.scheme.lower(), pa.netloc.lower()) == (pb.scheme.lower(), pb.netloc.lower())


def resolve_embedding_config(
    vault_path: str | Path | None = None,
    model: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    profile_id: str | None = None,
    profiles_path: str | Path | None = None,
) -> EmbeddingConfig:
    """Resolve EmbeddingConfig cleanly from overrides, active AI profile, env vars, and vault config."""
    ai_cfg, _, _ = resolve_active_profile_info(
        vault_path=vault_path,
        profile_id=profile_id,
        profiles_path=profiles_path,
    )

    eff_model = (
        model
        if model is not None
        else getattr(ai_cfg, "embedding_model", "")
    ).strip()

    eff_url = (
        base_url
        if base_url is not None
        else (getattr(ai_cfg, "embedding_base_url", "") or ai_cfg.base_url or "https://api.openai.com/v1")
    ).strip()

    env_key = (os.environ.get("SCHEMARIN_EMBED_KEY") or "").strip()
    if api_key is not None:
        eff_key = api_key
    elif env_key:
        eff_key = env_key
    elif _is_local_endpoint(eff_url):
        eff_key = ""
    elif _same_origin(eff_url, ai_cfg.base_url):
        eff_key = ai_cfg.api_key
    else:
        eff_key = _resolve_provider_env_key(eff_url)

    return EmbeddingConfig(
        model=eff_model,
        base_url=eff_url,
        api_key=eff_key or "",
        timeout=float(getattr(ai_cfg, "timeout", 30.0) or 30.0),
        max_retries=int(getattr(ai_cfg, "max_retries", 2) or 0),
        batch_size=_DEFAULT_BATCH_SIZE,
    )


def _normalize_l2(raw_vec: list[Any]) -> list[float]:
    floats = [float(v) for v in raw_vec]
    if not floats or not all(math.isfinite(x) for x in floats):
        raise EmbeddingHTTPError("Embedding endpoint returned an empty or non-finite vector.")
    norm = math.sqrt(sum(x * x for x in floats))
    if not math.isfinite(norm) or norm <= 0.0:
        raise EmbeddingHTTPError("Embedding endpoint returned an empty or zero-norm vector.")
    inv = 1.0 / norm
    return [x * inv for x in floats]


class EmbeddingClient:
    """Zero-dependency HTTP client for OpenAI-compatible `/embeddings` endpoints."""

    def __init__(self, config: EmbeddingConfig) -> None:
        self.config = config
        if not (config.model or "").strip():
            raise EmbeddingConfigError(
                "No embedding model configured. Set an Embedding Model in AI Profile Advanced Settings, "
                "SCHEMARIN_EMBED_MODEL, or pass --model."
            )
        if not (config.base_url or "").strip():
            raise EmbeddingConfigError("Embedding Base URL cannot be empty.")
        if not (config.api_key or "").strip() and not _is_local_endpoint(config.base_url):
            raise EmbeddingConfigError(
                f"No API key configured for remote embedding endpoint ({config.base_url})."
            )

    def _endpoint_url(self) -> str:
        base = self.config.base_url.rstrip("/")
        if base.endswith("/embeddings"):
            return base
        return f"{base}/embeddings"

    def _post_embeddings(self, inp: str | list[str]) -> list[list[float]]:
        url = self._endpoint_url()
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "Schemarin-Embeddings/1.0",
        }
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"

        payload = {"model": self.config.model, "input": inp}
        retries = max(0, int(self.config.max_retries))
        attempt = 0

        while True:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=self.config.timeout) as resp:
                    raw = json.loads(resp.read().decode("utf-8"))
                items = raw.get("data") if isinstance(raw, dict) else None
                if not isinstance(items, list) or not items:
                    raise EmbeddingHTTPError("Embedding endpoint returned empty 'data' list.")
                def _item_order_key(pair: tuple[int, Any]) -> int:
                    pos, obj = pair
                    if isinstance(obj, dict):
                        idx_val = obj.get("index")
                        if idx_val is not None:
                            return int(idx_val)
                    return pos

                ordered = sorted(enumerate(items), key=_item_order_key)
                vectors: list[list[float]] = []
                for _, item in ordered:
                    vec = item.get("embedding") if isinstance(item, dict) else None
                    if not isinstance(vec, list):
                        raise EmbeddingHTTPError("Embedding response entry missing 'embedding' vector list.")
                    vectors.append(_normalize_l2(vec))
                return vectors
            except urllib.error.HTTPError as exc:
                if exc.code in (429, 500, 503) and attempt < retries:
                    retry_after = exc.headers.get("Retry-After") if exc.headers else None
                    try:
                        sleep_s = float(retry_after) if retry_after else (0.5 * (2 ** attempt))
                    except (ValueError, TypeError):
                        sleep_s = 0.5 * (2 ** attempt)
                    time.sleep(min(max(0.05, sleep_s), 5.0))
                    attempt += 1
                    continue
                if exc.code in (400, 422) and isinstance(inp, list):
                    # Retry once with single-string payload on the exact same model
                    if len(inp) > 1:
                        out: list[list[float]] = []
                        for single in inp:
                            out.extend(self._post_embeddings(single))
                        return out
                    return self._post_embeddings(inp[0])
                raise EmbeddingHTTPError(_extract_http_error_detail(exc)) from exc
            except EmbeddingHTTPError:
                raise
            except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, ValueError, TypeError) as exc:
                raise EmbeddingHTTPError(f"Embedding request failed: {exc}") from exc

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Embed a list of strings in bounded batches, returning L2-normalized vectors."""
        if not texts:
            return []
        cleaned = [(t.strip() or " ")[:MAX_EMBED_CHARS] for t in texts]
        bsize = max(1, int(self.config.batch_size or _DEFAULT_BATCH_SIZE))
        out: list[list[float]] = []
        for i in range(0, len(cleaned), bsize):
            batch = cleaned[i : i + bsize]
            vecs = self._post_embeddings(batch)
            if len(vecs) != len(batch):
                raise EmbeddingHTTPError(
                    f"Embedding endpoint returned {len(vecs)} vectors for batch of {len(batch)} inputs."
                )
            out.extend(vecs)
        return out


# ── SQLite Vector Storage Helpers ──────────────────────────────────────────────


def embeddings_db_path(vault: Vault | None) -> Path | None:
    if vault is None or vault.root is None:
        return None
    return vault.root / ".schemarin" / "embeddings.sqlite"


def _pack_vec(vec: list[float]) -> bytes:
    arr = array.array("f", vec)
    if sys.byteorder != "little":
        arr.byteswap()
    return arr.tobytes()


def _unpack_vec(blob: bytes) -> array.array:
    arr = array.array("f")
    arr.frombytes(blob)
    if sys.byteorder != "little":
        arr.byteswap()
    return arr


def _note_embed_text(note: Note) -> str:
    parts = [f"Title: {note.title}", f"Type: {note.type}"]
    if note.tags:
        parts.append("Tags: " + ", ".join(sorted(note.tags)))
    if note.claims:
        parts.append("Claims:\n" + "\n".join(f"- {c.text}" for c in note.claims))
    if note.body.strip():
        parts.append(note.body.strip())
    return "\n\n".join(parts)[:MAX_EMBED_CHARS]


def _note_content_hash(note: Note) -> str:
    return hashlib.sha256(_note_embed_text(note).encode("utf-8")).hexdigest()[:16]


def _ensure_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS note_embeddings (
            note_id TEXT PRIMARY KEY,
            content_hash TEXT NOT NULL,
            model TEXT NOT NULL,
            dims INTEGER NOT NULL,
            vec BLOB NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )


def _read_meta(conn: sqlite3.Connection) -> dict[str, str]:
    cur = conn.execute("SELECT key, value FROM meta")
    return {str(k): str(v) for k, v in cur.fetchall()}


def _write_meta(conn: sqlite3.Connection, mapping: dict[str, str]) -> None:
    for k, v in mapping.items():
        conn.execute(
            "INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (k, str(v)),
        )


def embedding_index_status(vault: Vault | None) -> dict[str, Any]:
    """Inspect `.schemarin/embeddings.sqlite` without creating it or making HTTP calls."""
    dbp = embeddings_db_path(vault)
    vault_count = len(vault.notes) if vault else 0
    empty_status = {
        "exists": False,
        "indexed_count": 0,
        "vault_notes": vault_count,
        "model": "",
        "base_url": "",
        "dims": 0,
        "updated_at": "",
        "size_bytes": 0,
        "db_path": str(dbp) if dbp else "",
    }
    if dbp is None or not dbp.exists():
        return empty_status

    conn = sqlite3.connect(str(dbp))
    try:
        meta = _read_meta(conn)
        cnt_row = conn.execute("SELECT COUNT(*) FROM note_embeddings").fetchone()
        cnt = int(cnt_row[0]) if cnt_row else 0
        dims = int(meta.get("dims") or 0)
        return {
            "exists": True,
            "indexed_count": cnt,
            "vault_notes": vault_count,
            "model": meta.get("model", ""),
            "base_url": meta.get("base_url", ""),
            "dims": dims,
            "updated_at": meta.get("updated_at", ""),
            "size_bytes": dbp.stat().st_size if dbp.exists() else 0,
            "db_path": str(dbp),
        }
    except sqlite3.Error:
        return empty_status
    finally:
        conn.close()


def clear_embedding_index(vault: Vault | None) -> bool:
    """Delete `.schemarin/embeddings.sqlite` (and any sidecar WAL/SHM files)."""
    dbp = embeddings_db_path(vault)
    if dbp is None or not dbp.exists():
        return False
    for suffix in ("", "-wal", "-shm"):
        cand = Path(str(dbp) + suffix)
        if cand.exists():
            cand.unlink()
    return True


def rename_embedding_note_id(vault: Vault | None, old_id: str, new_id: str) -> bool:
    """Update a note's primary key inside `.schemarin/embeddings.sqlite` without re-embedding."""
    if not old_id or not new_id or old_id == new_id:
        return False
    dbp = embeddings_db_path(vault)
    if dbp is None or not dbp.exists():
        return False
    conn = sqlite3.connect(str(dbp))
    try:
        conn.execute("DELETE FROM note_embeddings WHERE note_id = ?", (new_id,))
        cur = conn.execute("UPDATE note_embeddings SET note_id = ? WHERE note_id = ?", (new_id, old_id))
        conn.commit()
        return cur.rowcount > 0
    except sqlite3.Error:
        return False
    finally:
        conn.close()


# ── Indexing & Retrieval Public API ────────────────────────────────────────────


def index_vault(
    vault: Vault,
    cfg: EmbeddingConfig,
    *,
    rebuild: bool = False,
    client: EmbeddingClient | None = None,
) -> IndexStats:
    """Incrementally index vault notes into `.schemarin/embeddings.sqlite`."""
    dbp = embeddings_db_path(vault)
    if dbp is None:
        raise EmbeddingConfigError(
            "Embedding index requires an on-disk vault directory (not in-memory demo vault)."
        )

    eff_client = client or EmbeddingClient(cfg)

    meta: dict[str, str] = {}
    existing_hashes: dict[str, tuple[str, str]] = {}
    if dbp.exists():
        ro_conn = sqlite3.connect(str(dbp))
        try:
            _ensure_schema(ro_conn)
            meta = _read_meta(ro_conn)
            existing_model = meta.get("model", "")
            if existing_model and existing_model != cfg.model and not rebuild:
                raise EmbeddingModelMismatchError(
                    f"Existing embedding index uses model '{existing_model}', but '{cfg.model}' is configured. "
                    "Re-run with --rebuild (or Rebuild Index) to switch models."
                )
            if not rebuild:
                for nid, chash, nmodel in ro_conn.execute(
                    "SELECT note_id, content_hash, model FROM note_embeddings"
                ).fetchall():
                    existing_hashes[str(nid)] = (str(chash), str(nmodel))
        finally:
            ro_conn.close()

    stale_ids = sorted(nid for nid in existing_hashes if nid not in vault.notes)
    to_embed: list[tuple[Note, str]] = []
    skipped = 0
    for nid in sorted(vault.notes):
        note = vault.notes[nid]
        chash = _note_content_hash(note)
        prev = None if rebuild else existing_hashes.get(nid)
        if prev is not None and prev[0] == chash and prev[1] == cfg.model:
            skipped += 1
        else:
            to_embed.append((note, chash))

    dims = int(meta.get("dims") or 0)
    vecs: list[list[float]] = []
    if to_embed:
        # Execute all network HTTP calls BEFORE creating or locking embeddings.sqlite
        texts = [_note_embed_text(note) for note, _ in to_embed]
        vecs = eff_client.embed_texts(texts)
        if vecs:
            dims = len(vecs[0])

    now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    dbp.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(dbp))
    try:
        _ensure_schema(conn)
        if rebuild:
            conn.execute("DELETE FROM note_embeddings")
        for nid in stale_ids:
            conn.execute("DELETE FROM note_embeddings WHERE note_id = ?", (nid,))

        indexed_cnt = 0
        if to_embed and vecs:
            rows = [
                (note.id, chash, cfg.model, len(vec), _pack_vec(vec), now_ts)
                for (note, chash), vec in zip(to_embed, vecs)
            ]
            conn.executemany(
                """
                INSERT INTO note_embeddings(note_id, content_hash, model, dims, vec, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(note_id) DO UPDATE SET
                    content_hash=excluded.content_hash,
                    model=excluded.model,
                    dims=excluded.dims,
                    vec=excluded.vec,
                    updated_at=excluded.updated_at
                """,
                rows,
            )
            indexed_cnt = len(rows)

        _write_meta(
            conn,
            {
                "model": cfg.model,
                "base_url": cfg.base_url,
                "dims": str(dims),
                "updated_at": now_ts,
            },
        )
        conn.commit()
        total_row = conn.execute("SELECT COUNT(*) FROM note_embeddings").fetchone()
        total_cnt = int(total_row[0]) if total_row else 0
        return IndexStats(
            indexed=indexed_cnt,
            skipped=skipped,
            deleted=len(stale_ids),
            total=total_cnt,
            model=cfg.model,
            dims=dims,
            db_path=str(dbp),
        )
    except Exception:
        try:
            conn.rollback()
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def _dot_similarity(vec_a: array.array, vec_b: array.array) -> float:
    if len(vec_a) != len(vec_b) or not len(vec_a):
        return 0.0
    return float(sum(map(operator.mul, vec_a, vec_b)))


def _note_preview_snippet(note: Note) -> str:
    if note.claims:
        return truncate_cells(note.claims[0].text, 110)
    body_line = next((ln.strip() for ln in note.body.splitlines() if ln.strip()), "")
    return truncate_cells(body_line, 110)


def similar_notes(
    vault: Vault | None,
    note_id: str,
    *,
    limit: int = 5,
    min_score: float = 0.35,
) -> list[tuple[str, float]]:
    """Return top similar notes using locally stored vectors (zero HTTP calls)."""
    dbp = embeddings_db_path(vault)
    if vault is None or dbp is None or not dbp.exists():
        return []

    conn = sqlite3.connect(str(dbp))
    try:
        rows = conn.execute("SELECT note_id, vec FROM note_embeddings").fetchall()
    except sqlite3.Error:
        return []
    finally:
        conn.close()

    vecs: dict[str, array.array] = {str(nid): _unpack_vec(blob) for nid, blob in rows}
    base_vec = vecs.get(note_id)
    if base_vec is None:
        return []

    scored: list[tuple[str, float]] = []
    for nid, other_vec in vecs.items():
        if nid == note_id or nid not in vault.notes:
            continue
        sim = _dot_similarity(base_vec, other_vec)
        if sim >= min_score:
            scored.append((nid, round(sim, 4)))
    scored.sort(key=lambda item: (-item[1], item[0]))
    return scored[:limit]


def semantic_search(
    vault: Vault,
    query: str,
    cfg: EmbeddingConfig,
    *,
    limit: int = 20,
    client: EmbeddingClient | None = None,
) -> list[SearchHit]:
    """Search vault notes purely by cosine similarity against `.schemarin/embeddings.sqlite`."""
    q_clean = (query or "").strip()
    if not q_clean:
        return []

    eff_client = client or EmbeddingClient(cfg)
    dbp = embeddings_db_path(vault)
    if dbp is None or not dbp.exists():
        raise EmbeddingConfigError(
            "No semantic embedding index found for this vault. Run 'schemarin embed index' or click 'Sync Index' first."
        )

    conn = sqlite3.connect(str(dbp))
    try:
        meta = _read_meta(conn)
        indexed_model = meta.get("model", "")
        if indexed_model and indexed_model != cfg.model:
            raise EmbeddingModelMismatchError(
                f"Embedding index model '{indexed_model}' does not match configured '{cfg.model}'. Rebuild the index first."
            )
        rows = conn.execute("SELECT note_id, vec FROM note_embeddings").fetchall()
    finally:
        conn.close()

    if not rows:
        raise EmbeddingConfigError(
            "Semantic embedding index contains 0 indexed notes. Run 'schemarin embed index' or click 'Sync Index' first."
        )

    q_vec = array.array("f", eff_client.embed_texts([q_clean])[0])
    hits: list[SearchHit] = []
    for nid, blob in rows:
        note = vault.notes.get(str(nid))
        if note is None:
            continue
        sim = _dot_similarity(q_vec, _unpack_vec(blob))
        hits.append(
            SearchHit(
                note=note,
                score=round(max(0.0, sim) * 100.0, 2),
                snippet=_note_preview_snippet(note),
                match_field="semantic",
            )
        )
    hits.sort(key=lambda h: (-h.score, h.note.id))
    return hits[:limit]


def hybrid_search(
    vault: Vault,
    query: str,
    cfg: EmbeddingConfig | None = None,
    *,
    limit: int = 20,
    mode: str = "hybrid",
    client: EmbeddingClient | None = None,
) -> list[SearchHit]:
    """Run lexical, semantic, or Reciprocal Rank Fusion (RRF, k=60) hybrid search."""
    q_clean = (query or "").strip()
    if not q_clean:
        return []

    norm_mode = (mode or "hybrid").strip().lower()
    if norm_mode == "lexical":
        return vault.search(q_clean, limit=limit)

    eff_cfg = cfg or resolve_embedding_config(vault_path=vault.root)
    if norm_mode == "semantic":
        return semantic_search(vault, q_clean, eff_cfg, limit=limit, client=client)

    lex_hits = vault.search(q_clean, limit=max(limit * 2, 20))
    sem_hits = semantic_search(vault, q_clean, eff_cfg, limit=max(limit * 2, 20), client=client)

    k = 60.0
    lex_by_id: dict[str, tuple[int, SearchHit]] = {
        h.note.id: (rank, h) for rank, h in enumerate(lex_hits, start=1)
    }
    sem_by_id: dict[str, tuple[int, SearchHit]] = {
        h.note.id: (rank, h) for rank, h in enumerate(sem_hits, start=1)
    }

    fused: list[SearchHit] = []
    for nid in set(lex_by_id) | set(sem_by_id):
        in_lex = lex_by_id.get(nid)
        in_sem = sem_by_id.get(nid)
        rrf_score = (1.0 / (k + in_lex[0]) if in_lex else 0.0) + (1.0 / (k + in_sem[0]) if in_sem else 0.0)
        note = in_lex[1].note if in_lex else in_sem[1].note
        if in_lex and in_sem:
            field_lbl = "hybrid"
            snip = in_lex[1].snippet or in_sem[1].snippet
        elif in_lex:
            field_lbl = in_lex[1].match_field
            snip = in_lex[1].snippet
        else:
            field_lbl = "semantic"
            snip = in_sem[1].snippet
        fused.append(
            SearchHit(
                note=note,
                score=round(rrf_score * 3000.0, 2),
                snippet=snip,
                match_field=field_lbl,
            )
        )

    fused.sort(key=lambda h: (-h.score, h.note.id))
    return fused[:limit]
