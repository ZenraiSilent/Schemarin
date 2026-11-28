"""
schemarin.history — Note revision snapshots (.schemarin/history/) and vault recycle bin (.schemarin/trash/).

Supports both on-disk vaults (vault.root Path) and in-memory demo/headless vaults (vault.root is None).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time
from typing import Any
import uuid

try:
    from schemarin.model import STAGING, Note, Vault, parse_note_content, render_note_markdown
except ImportError:
    from model import STAGING, Note, Vault, parse_note_content, render_note_markdown

MAX_REVISIONS_PER_NOTE = 30
_FALLBACK_MEM_HISTORY: dict[str, list["RevisionRecord"]] = {}
_FALLBACK_MEM_TRASH: dict[str, "TrashItem"] = {}


@dataclass
class RevisionRecord:
    """Single saved snapshot of a note."""

    rev_id: str
    note_id: str
    timestamp: str
    reason: str
    sha256: str
    rel_file: str = ""
    content: str = ""
    snapshot_path: str = ""


@dataclass
class TrashItem:
    """Soft-deleted or staging-rejected note stored in .schemarin/trash/."""

    trash_id: str
    note_id: str
    title: str
    orig_rel_path: str
    orig_folder: str
    orig_governance: str
    deleted_at: str
    reason: str
    status: str = "deleted"  # "deleted" | "rejected"
    content: str = ""
    is_legacy: bool = False
    orig_created: float = 0.0


def _safe_slug(name: str) -> str:
    """Return a filesystem-safe directory slug that never collides across Thai/CJK IDs or escapes parent dirs."""
    raw = (name or "").strip()
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", raw).strip(".")
    if not cleaned or cleaned in (".", ".."):
        cleaned = "note"
    if cleaned != raw or raw in ("", ".", ".."):
        digest = hashlib.sha256((raw or "note").encode("utf-8")).hexdigest()[:10]
        prefix = cleaned.strip("_") or "note"
        return f"{prefix}_{digest}"
    return cleaned


def _validate_single_name(value: str) -> str | None:
    """Return `value` if it is a safe single path component (no slashes, NUL, or '.'/'..'), else None."""
    s = str(value or "").strip()
    if not s or s in (".", "..") or "/" in s or "\\" in s or "\x00" in s:
        return None
    return s


def _safe_child_path(base: Path, filename: str) -> Path | None:
    """Resolve `base / filename` strictly inside `base`."""
    safe_name = _validate_single_name(filename)
    if safe_name is None:
        return None
    base_res = base.resolve()
    cand_res = (base / safe_name).resolve()
    if not cand_res.is_relative_to(base_res):
        return None
    return cand_res


def _atomic_write_text(path: Path, text: str) -> None:
    """Atomically write UTF-8 bytes without newline translation (preserving LF & CRLF verbatim)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex[:6]}")
    try:
        tmp.write_bytes(text.encode("utf-8"))
        os.replace(tmp, path)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _atomic_write_json(path: Path, payload: Any) -> None:
    _atomic_write_text(path, json.dumps(payload, indent=2, ensure_ascii=False))


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _mem_history_store(vault: Vault | None) -> dict[str, list[RevisionRecord]]:
    if vault is None:
        return _FALLBACK_MEM_HISTORY
    store = getattr(vault, "_mem_history", None)
    if store is None:
        store = {}
        setattr(vault, "_mem_history", store)
    return store


def _mem_trash_store(vault: Vault | None) -> dict[str, TrashItem]:
    if vault is None:
        return _FALLBACK_MEM_TRASH
    store = getattr(vault, "_mem_trash", None)
    if store is None:
        store = {}
        setattr(vault, "_mem_trash", store)
    return store


def _current_note_text(vault: Vault | None, note: Note) -> str:
    """Read current disk markdown if present on disk, otherwise serialize in-memory Note."""
    if vault and vault.root and note.file:
        path = vault.root / note.file
        if path.exists():
            return path.read_text(encoding="utf-8", errors="replace")
    return render_note_markdown(note)


def _history_dir(root: Path, note_id: str) -> Path:
    hist_root = (root / ".schemarin" / "history").resolve()
    slug = _safe_slug(note_id)
    hdir = (hist_root / slug).resolve()
    if not hdir.is_relative_to(hist_root):
        hdir = (hist_root / f"note_{hashlib.sha256(note_id.encode('utf-8')).hexdigest()[:10]}").resolve()
    return hdir


def _load_disk_history_index(hdir: Path) -> list[dict[str, Any]]:
    idx_path = hdir / "index.json"
    if not idx_path.exists():
        return []
    try:
        data = json.loads(idx_path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def list_revisions(vault: Vault | None, note_id: str) -> list[RevisionRecord]:
    """Return saved revisions for note_id ordered newest-first."""
    if vault is None or vault.root is None:
        return list(reversed(_mem_history_store(vault).get(note_id, [])))

    hdir = _history_dir(vault.root, note_id)
    if not hdir.exists():
        return []

    records: list[RevisionRecord] = []
    for entry in _load_disk_history_index(hdir):
        if not isinstance(entry, dict):
            continue
        rev_id = str(entry.get("rev_id", ""))
        raw_fname = str(entry.get("filename") or f"{rev_id}.md")
        snap_file = _safe_child_path(hdir, raw_fname)
        if snap_file is None or not snap_file.is_file():
            continue
        content = snap_file.read_text(encoding="utf-8", errors="replace")
        records.append(
            RevisionRecord(
                rev_id=rev_id,
                note_id=str(entry.get("note_id", note_id)),
                timestamp=str(entry.get("timestamp", "")),
                reason=str(entry.get("reason", "save")),
                sha256=str(entry.get("sha256", "")),
                rel_file=str(entry.get("rel_file", "")),
                content=content,
                snapshot_path=str(snap_file),
            )
        )
    return list(reversed(records))


def get_earliest_revision_timestamp(vault: Vault | None, note_id: str) -> float:
    """Return earliest valid POSIX timestamp from lightweight revision metadata, or 0.0 if none."""
    earliest = 0.0
    if vault is None or vault.root is None:
        raw_timestamps = (rec.timestamp for rec in _mem_history_store(vault).get(note_id, ()))
    else:
        hdir = _history_dir(vault.root, note_id)
        if not hdir.is_dir():
            return 0.0
        raw_timestamps = (
            str(entry.get("timestamp", ""))
            for entry in _load_disk_history_index(hdir)
            if isinstance(entry, dict)
        )
    for raw_ts in raw_timestamps:
        dt = _parse_timestamp_dt(raw_ts)
        if dt is None:
            continue
        try:
            ts = dt.timestamp()
        except (OSError, OverflowError, ValueError):
            continue
        if ts > 0 and (earliest == 0.0 or ts < earliest):
            earliest = ts
    return earliest


def get_revision(vault: Vault | None, note_id: str, rev_id: str) -> RevisionRecord | None:
    """Fetch a specific revision record by rev_id."""
    for rec in list_revisions(vault, note_id):
        if rec.rev_id == rev_id:
            return rec
    return None


def snapshot_note(
    vault: Vault | None,
    note: Note,
    reason: str = "manual_save",
    content_override: str | None = None,
) -> RevisionRecord | None:
    """
    Record a pre-change snapshot for note if content differs from the latest snapshot.

    Returns the newly created RevisionRecord or the existing matching latest RevisionRecord.
    """
    text = content_override if content_override is not None else _current_note_text(vault, note)
    digest = _sha256(text)
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if vault is None or vault.root is None:
        store = _mem_history_store(vault)
        hist = store.setdefault(note.id, [])
        if hist and hist[-1].sha256 == digest:
            if hist[-1].reason == "baseline" and reason.startswith(("pre_", "manual_")):
                hist[-1].reason = reason
                hist[-1].timestamp = ts
            return hist[-1]
        next_num = 1
        if hist:
            try:
                next_num = int(hist[-1].rev_id.split("_")[-1]) + 1
            except ValueError:
                next_num = len(hist) + 1
        rec = RevisionRecord(
            rev_id=f"rev_{next_num:03d}",
            note_id=note.id,
            timestamp=ts,
            reason=reason,
            sha256=digest,
            rel_file=note.file,
            content=text,
        )
        hist.append(rec)
        if len(hist) > MAX_REVISIONS_PER_NOTE:
            del hist[:-MAX_REVISIONS_PER_NOTE]
        return rec

    hdir = _history_dir(vault.root, note.id)
    hdir.mkdir(parents=True, exist_ok=True)
    index = _load_disk_history_index(hdir)
    if index and index[-1].get("sha256") == digest:
        if index[-1].get("reason") == "baseline" and reason.startswith(("pre_", "manual_")):
            index[-1]["reason"] = reason
            index[-1]["timestamp"] = ts
            _atomic_write_json(hdir / "index.json", index)
        existing_id = str(index[-1].get("rev_id", "rev_001"))
        return get_revision(vault, note.id, existing_id)

    next_num = 1
    if index:
        last_id = str(index[-1].get("rev_id", "rev_000"))
        try:
            next_num = int(last_id.split("_")[-1]) + 1
        except ValueError:
            next_num = len(index) + 1

    rev_id = f"rev_{next_num:03d}"
    filename = f"{rev_id}.md"
    snap_path = hdir / filename
    _atomic_write_text(snap_path, text)

    entry = {
        "rev_id": rev_id,
        "note_id": note.id,
        "timestamp": ts,
        "reason": reason,
        "sha256": digest,
        "rel_file": note.file,
        "filename": filename,
    }
    index.append(entry)

    # Prune excess revisions beyond cap
    while len(index) > MAX_REVISIONS_PER_NOTE:
        dropped = index.pop(0)
        old_name = str(dropped.get("filename") or "") if isinstance(dropped, dict) else ""
        old_file = _safe_child_path(hdir, old_name)
        if old_file is not None and old_file.is_file():
            old_file.unlink(missing_ok=True)

    _atomic_write_json(hdir / "index.json", index)
    return RevisionRecord(
        rev_id=rev_id,
        note_id=note.id,
        timestamp=ts,
        reason=reason,
        sha256=digest,
        rel_file=note.file,
        content=text,
        snapshot_path=str(snap_path),
    )


def ensure_baseline_revision(vault: Vault | None, note: Note) -> list[RevisionRecord]:
    """Ensure at least one baseline snapshot exists when inspecting note history."""
    revs = list_revisions(vault, note.id)
    if not revs:
        snapshot_note(vault, note, reason="baseline")
        revs = list_revisions(vault, note.id)
    return revs


def rollback_note_revision(vault: Vault | None, note: Note, rev_id: str) -> Note:
    """
    Restore note to rev_id after auto-snapshotting current state first.

    Updates disk file (when vault.root is present) and updates vault.notes in place.
    """
    target = get_revision(vault, note.id, rev_id)
    if target is None or (vault and vault.root and target.snapshot_path and not Path(target.snapshot_path).is_file()):
        raise FileNotFoundError(f"Revision '{rev_id}' not found for '{note.id}'")

    # Always snapshot the live note state prior to rollback so rollback is reversible
    snapshot_note(vault, note, reason=f"pre_rollback_{rev_id}")

    rel_file = note.file or target.rel_file or f"{note.folder + '/' if note.folder else ''}{note.id}.md"
    now_ts = time.time()
    if vault and vault.root:
        dest = vault.root / rel_file
        _atomic_write_text(dest, target.content)
        now_ts = dest.stat().st_mtime

    restored = parse_note_content(
        target.content,
        note.id,
        file_rel=rel_file,
        mtime=now_ts,
        existing=None,
        created=float(note.created or 0.0),
    )
    if not restored.folder and note.folder:
        restored.folder = note.folder
    if vault is not None:
        vault.update_note(restored)
    return restored


def compute_unified_diff(
    old_text: str,
    new_text: str,
    old_label: str = "saved",
    new_label: str = "proposed",
    context: int = 3,
) -> tuple[list[tuple[str, str]], int, int]:
    """
    Compute tagged unified diff lines between old_text and new_text.

    Returns (rows, added_count, removed_count) where each row is (kind, text)
    with kind in {'meta', 'hunk', 'add', 'del', 'ctx'}.
    """
    old_lines = old_text.splitlines()
    new_lines = new_text.splitlines()
    raw = list(
        difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile=old_label,
            tofile=new_label,
            n=context,
            lineterm="",
        )
    )
    if not raw:
        return [("meta", "(No differences)")], 0, 0

    rows: list[tuple[str, str]] = []
    added = 0
    removed = 0
    for line in raw:
        if line.startswith("---") or line.startswith("+++"):
            rows.append(("meta", line))
        elif line.startswith("@@"):
            rows.append(("hunk", line))
        elif line.startswith("+"):
            added += 1
            rows.append(("add", line))
        elif line.startswith("-"):
            removed += 1
            rows.append(("del", line))
        else:
            rows.append(("ctx", line))
    return rows, added, removed


def _trash_dir(root: Path) -> Path:
    return root / ".schemarin" / "trash"


def move_note_to_trash(vault: Vault | None, note: Note, reason: str = "user_delete") -> TrashItem:
    """
    Soft-delete a note into .schemarin/trash/ (or memory store for demo vault).

    Removes the source note file from disk (if backed by vault.root) and removes
    the note from vault.notes so graph & search indices stay consistent.
    """
    if vault is None:
        raise ValueError("Cannot trash note without a Vault")

    text = _current_note_text(vault, note)
    orig_rel = note.file or (f"{note.folder}/{note.id}.md" if note.folder else f"{note.id}.md")
    deleted_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    if vault.root is None:
        store = _mem_trash_store(vault)
        seq = 1
        trash_id = f"{_safe_slug(note.id)}__{stamp}"
        while trash_id in store:
            seq += 1
            trash_id = f"{_safe_slug(note.id)}__{stamp}_{seq}"
        item = TrashItem(
            trash_id=trash_id,
            note_id=note.id,
            title=note.title,
            orig_rel_path=orig_rel,
            orig_folder=note.folder,
            orig_governance=note.governance,
            deleted_at=deleted_at,
            reason=reason,
            status="deleted",
            content=text,
            is_legacy=False,
            orig_created=float(note.created or 0.0),
        )
        store[trash_id] = item
        vault.remove_note(note.id)
        return item

    tdir = _trash_dir(vault.root)
    tdir.mkdir(parents=True, exist_ok=True)
    seq = 1
    trash_id = f"{_safe_slug(note.id)}__{stamp}"
    while (tdir / f"{trash_id}.meta.json").exists() or (tdir / f"{trash_id}.md").exists():
        seq += 1
        trash_id = f"{_safe_slug(note.id)}__{stamp}_{seq}"

    md_path = tdir / f"{trash_id}.md"
    meta_path = tdir / f"{trash_id}.meta.json"
    _atomic_write_text(md_path, text)

    item = TrashItem(
        trash_id=trash_id,
        note_id=note.id,
        title=note.title,
        orig_rel_path=orig_rel,
        orig_folder=note.folder,
        orig_governance=note.governance,
        deleted_at=deleted_at,
        reason=reason,
        status="deleted",
        content=text,
        is_legacy=False,
        orig_created=float(note.created or 0.0),
    )
    meta_dict = asdict(item)
    meta_dict.pop("content", None)
    meta_dict.pop("is_legacy", None)
    _atomic_write_json(meta_path, meta_dict)

    if note.file:
        src_path = vault.root / note.file
        if src_path.exists():
            src_path.unlink()

    vault.remove_note(note.id)
    return item


def list_trash(vault: Vault | None) -> list[TrashItem]:
    """List structured deleted notes and legacy rejected staging files newest-first."""
    if vault is None or vault.root is None:
        return sorted(_mem_trash_store(vault).values(), key=lambda x: x.deleted_at, reverse=True)

    tdir = _trash_dir(vault.root)
    if not tdir.exists():
        return []

    items: list[TrashItem] = []
    managed_stems: set[str] = set()

    for meta_path in sorted(tdir.glob("*.meta.json")):
        try:
            data = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        raw_tid = str(data.get("trash_id") or meta_path.name[:-len(".meta.json")])
        trash_id = _validate_single_name(raw_tid) or _validate_single_name(meta_path.name[:-len(".meta.json")])
        if trash_id is None:
            continue
        managed_stems.add(trash_id)
        md_path = _safe_child_path(tdir, f"{trash_id}.md")
        content = md_path.read_text(encoding="utf-8", errors="replace") if (md_path and md_path.is_file()) else ""
        items.append(
            TrashItem(
                trash_id=trash_id,
                note_id=str(data.get("note_id", trash_id)),
                title=str(data.get("title", trash_id)),
                orig_rel_path=str(data.get("orig_rel_path", f"{trash_id}.md")),
                orig_folder=str(data.get("orig_folder", "")),
                orig_governance=str(data.get("orig_governance", "")),
                deleted_at=str(data.get("deleted_at", "")),
                reason=str(data.get("reason", "user_delete")),
                status=str(data.get("status", "deleted")),
                content=content,
                is_legacy=False,
                orig_created=float(data.get("orig_created", 0.0) or 0.0),
            )
        )

    # Also expose legacy copies written by action_reject_staging (<filename>.md without .meta.json)
    for md_path in sorted(tdir.glob("*.md")):
        if md_path.stem in managed_stems:
            continue
        content = md_path.read_text(encoding="utf-8", errors="replace")
        parsed = parse_note_content(content, md_path.stem, file_rel=f"{STAGING}/{md_path.name}")
        mtime_str = datetime.fromtimestamp(md_path.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        items.append(
            TrashItem(
                trash_id=md_path.stem,
                note_id=parsed.id,
                title=parsed.title,
                orig_rel_path=f"{STAGING}/{md_path.name}",
                orig_folder=STAGING,
                orig_governance="rejected",
                deleted_at=mtime_str,
                reason="staging_rejected",
                status="rejected",
                content=content,
                is_legacy=True,
            )
        )

    return sorted(items, key=lambda x: x.deleted_at, reverse=True)


def trash_count(vault: Vault | None) -> int:
    return len(list_trash(vault))


_FM_BLOCK_RE = re.compile(r"^(---[ \t]*\r?\n)([\s\S]*?)(^---[ \t]*(?:\r?\n|\Z))", re.M)


def _rewrite_governance_if_rejected(text: str, restored_gov: str) -> str:
    target_gov = restored_gov if restored_gov and restored_gov.lower() != "rejected" else "staging"
    m = _FM_BLOCK_RE.match(text)
    if not m:
        return re.sub(r"(?m)^governance:\s*rejected[ \t]*\r?$", f"governance: {target_gov}", text, count=1)
    fm = re.sub(r"(?m)^governance:\s*rejected[ \t]*(?=\r?$)", f"governance: {target_gov}", m.group(2))
    return f"{m.group(1)}{fm}{m.group(3)}{text[m.end():]}"


def _replace_frontmatter_id(text: str, new_id: str) -> str:
    """Update `id:` strictly inside the opening YAML frontmatter block."""
    m = _FM_BLOCK_RE.match(text)
    if not m:
        return text
    if re.search(r"(?m)^id:[ \t]*", m.group(2)):
        fm = re.sub(r"(?m)^id:[ \t]*.*(?=\r?$)", f"id: {new_id}", m.group(2), count=1)
    else:
        eol = "\r\n" if "\r\n" in m.group(1) else "\n"
        sep = "" if (not m.group(2) or m.group(2).endswith(("\n", "\r\n"))) else eol
        fm = f"{m.group(2)}{sep}id: {new_id}{eol}"
    return f"{m.group(1)}{fm}{m.group(3)}{text[m.end():]}"


def restore_trash_item(vault: Vault | None, trash_id: str) -> Note:
    """Restore a trashed or rejected note back into the vault."""
    if vault is None:
        raise ValueError("Cannot restore trash without a Vault")

    target = next((it for it in list_trash(vault) if it.trash_id == trash_id), None)
    if target is None:
        raise FileNotFoundError(f"Trash item '{trash_id}' not found")

    restored_text = _rewrite_governance_if_rejected(target.content, target.orig_governance)
    if target.status == "rejected" and target.note_id in vault.notes and vault.notes[target.note_id].governance == "rejected":
        # Existing note still sitting in _staging with governance='rejected': un-reject cleanly
        existing_note = vault.notes[target.note_id]
        existing_note.governance = "staging"
        if vault.root and existing_note.file:
            ep = vault.root / existing_note.file
            if ep.exists():
                updated = _rewrite_governance_if_rejected(
                    ep.read_text(encoding="utf-8", errors="replace"),
                    "staging",
                )
                _atomic_write_text(ep, updated)
                existing_note = parse_note_content(updated, existing_note.id, file_rel=existing_note.file, mtime=ep.stat().st_mtime, existing=existing_note)
        vault.update_note(existing_note)
        purge_trash_item(vault, trash_id)
        return existing_note

    if vault.root is None:
        restored = parse_note_content(
            restored_text,
            target.note_id,
            file_rel=target.orig_rel_path,
            mtime=time.time(),
            created=float(getattr(target, "orig_created", 0.0) or 0.0),
        )
        if target.orig_folder and not restored.folder:
            restored.folder = target.orig_folder
        if restored.id in vault.notes:
            base_id = restored.id
            candidate_id = f"{base_id}_restored"
            idx = 1
            while candidate_id in vault.notes:
                idx += 1
                candidate_id = f"{base_id}_restored_{idx}"
            restored.id = candidate_id
        vault.update_note(restored)
        _mem_trash_store(vault).pop(trash_id, None)
        return restored

    orig_rel = target.orig_rel_path or f"{target.note_id}.md"
    vault_root_res = vault.root.resolve()
    orig_path = Path(orig_rel)
    if orig_path.is_absolute():
        raise ValueError(f"Unsafe absolute restore path '{orig_rel}'.")
    dest = (vault_root_res / orig_path).resolve()
    if not dest.is_relative_to(vault_root_res):
        raise ValueError(f"Trash restore path '{orig_rel}' escapes vault root.")

    parsed_probe = parse_note_content(restored_text, dest.stem)
    need_rename = dest.exists() or parsed_probe.id in vault.notes
    if need_rename:
        stem = dest.stem
        idx = 0
        while True:
            suffix = "_restored" if idx == 0 else f"_restored_{idx + 1}"
            candidate = dest.with_name(f"{stem}{suffix}.md")
            cand_id = f"{parsed_probe.id}{suffix}".lower() if parsed_probe.id == dest.stem.lower() else candidate.stem.lower()
            if not candidate.exists() and cand_id not in vault.notes and candidate.stem.lower() not in vault.notes:
                dest = candidate
                new_id = candidate.stem.lower()
                restored_text = _replace_frontmatter_id(restored_text, new_id)
                break
            idx += 1

    _atomic_write_text(dest, restored_text)
    rel = dest.relative_to(vault_root_res)
    restored = parse_note_content(
        restored_text,
        dest.stem,
        file_rel=rel.as_posix(),
        mtime=dest.stat().st_mtime,
        created=float(getattr(target, "orig_created", 0.0) or 0.0),
    )
    restored.folder = rel.parent.as_posix() if rel.parent != Path(".") else ""
    vault.update_note(restored)
    purge_trash_item(vault, trash_id)
    return restored


def purge_trash_item(vault: Vault | None, trash_id: str) -> bool:
    """Permanently delete a single trash item."""
    if vault is None or vault.root is None:
        return _mem_trash_store(vault).pop(trash_id, None) is not None

    tdir = _trash_dir(vault.root)
    removed = False
    for suffix in (".md", ".meta.json"):
        path = _safe_child_path(tdir, f"{trash_id}{suffix}")
        if path is not None and path.is_file():
            path.unlink()
            removed = True
    return removed


def empty_trash(vault: Vault | None) -> int:
    """Permanently remove all items in the vault recycle bin and return count deleted."""
    items = list_trash(vault)
    count = 0
    for it in items:
        if purge_trash_item(vault, it.trash_id):
            count += 1
    return count


@dataclass
class DayActivityItem:
    """Single note modification record attributed to a calendar date."""

    note_id: str
    title: str
    timestamp: str
    time_hhmm: str
    reason: str
    exists_in_vault: bool = True


def _parse_timestamp_dt(raw: str) -> datetime | None:
    s = (raw or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def _collect_git_daily_activity(vault: Vault) -> dict[tuple[date, str], tuple[datetime, str]]:
    """Collect cached 365-day git log note commit timestamps without spawning git redundantly."""
    if not vault.root:
        return {}
    git_entry = vault.root / ".git"
    if not git_entry.exists():
        return {}
    sig_parts: list[float] = []
    for rel in (".git/HEAD", ".git/logs/HEAD"):
        p = vault.root / rel
        try:
            sig_parts.append(p.stat().st_mtime if p.exists() else 0.0)
        except OSError:
            sig_parts.append(0.0)
    sig = tuple(sig_parts)
    cached = getattr(vault, "_git_activity_cache", None)
    if isinstance(cached, tuple) and len(cached) == 2 and cached[0] == sig:
        return cached[1]

    path_to_id: dict[str, str] = {}
    stem_to_id: dict[str, str] = {}
    for nid, note in vault.notes.items():
        if note.file:
            norm = note.file.replace("\\", "/").lstrip("./").lower()
            path_to_id[norm] = nid
            stem_to_id.setdefault(Path(norm).stem.lower(), nid)

    results: dict[tuple[date, str], tuple[datetime, str]] = {}
    try:
        proc = subprocess.run(
            ["git", "-C", str(vault.root), "log", "--since=365 days ago", "--name-only", "--pretty=format:@@%ct"],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=1.5,
        )
        if proc.returncode != 0:
            setattr(vault, "_git_activity_cache", (sig, results))
            return results
        cur_dt: datetime | None = None
        for line in proc.stdout.splitlines():
            s = line.strip()
            if not s:
                continue
            if s.startswith("@@"):
                try:
                    cur_dt = datetime.fromtimestamp(int(s[2:]))
                except (ValueError, OSError, OverflowError):
                    cur_dt = None
                continue
            if cur_dt is None:
                continue
            norm = s.replace("\\", "/").lstrip("./")
            if not norm.lower().endswith(".md") or any(part.startswith(".") for part in Path(norm).parts):
                continue
            low = norm.lower()
            nid = path_to_id.get(low) or stem_to_id.get(Path(low).stem.lower()) or Path(low).stem
            key = (cur_dt.date(), nid)
            prev = results.get(key)
            if prev is None or cur_dt > prev[0]:
                results[key] = (cur_dt, "git_commit")
    except (OSError, subprocess.SubprocessError):
        pass
    setattr(vault, "_git_activity_cache", (sig, results))
    return results


def collect_vault_daily_activity(
    vault: Vault | None,
    *,
    include_git: bool = True,
) -> dict[date, list[DayActivityItem]]:
    """Aggregate daily note edits across .schemarin/history/, note.mtime, and optional git log."""
    if vault is None:
        return {}
    merged: dict[tuple[date, str], tuple[datetime, str]] = {}
    generic_reasons = frozenset({"", "modified", "git_commit", "baseline"})

    def _record(dt: datetime | None, nid: str, reason: str) -> None:
        if dt is None or not nid or reason == "baseline":
            return
        key = (dt.date(), nid)
        existing = merged.get(key)
        if existing is None:
            merged[key] = (dt, reason)
            return
        prev_dt, prev_reason = existing
        cur_spec = reason not in generic_reasons
        prev_spec = prev_reason not in generic_reasons
        if cur_spec and not prev_spec:
            merged[key] = (max(dt, prev_dt), reason)
        elif prev_spec and not cur_spec:
            merged[key] = (max(dt, prev_dt), prev_reason)
        elif dt >= prev_dt:
            merged[key] = (dt, reason)

    # 1. Revision snapshot metadata (.schemarin/history/ or in-memory store)
    if vault.root is None:
        for nid, recs in _mem_history_store(vault).items():
            for rec in recs:
                _record(_parse_timestamp_dt(rec.timestamp), rec.note_id or nid, rec.reason or "save")
    else:
        hist_root = (vault.root / ".schemarin" / "history").resolve()
        if hist_root.is_dir():
            try:
                subdirs = list(hist_root.iterdir())
            except OSError:
                subdirs = []
            for hdir in subdirs:
                if not hdir.is_dir():
                    continue
                for entry in _load_disk_history_index(hdir):
                    if not isinstance(entry, dict):
                        continue
                    nid = str(entry.get("note_id", "")).strip() or hdir.name
                    reason = str(entry.get("reason", "save") or "save")
                    _record(_parse_timestamp_dt(str(entry.get("timestamp", ""))), nid, reason)

    # 2. Live note modification timestamps
    for nid, note in vault.notes.items():
        if note.mtime and note.mtime > 0:
            try:
                _record(datetime.fromtimestamp(note.mtime), nid, "modified")
            except (OSError, OverflowError, ValueError):
                pass

    # 3. Optional cached git log history
    if include_git and vault.root is not None:
        for (_, nid), (dt, reason) in _collect_git_daily_activity(vault).items():
            _record(dt, nid, reason)

    grouped: dict[date, list[tuple[datetime, DayActivityItem]]] = {}
    for (d, nid), (dt, reason) in merged.items():
        note_obj = vault.notes.get(nid)
        title = note_obj.title if note_obj is not None else nid
        item = DayActivityItem(
            note_id=nid,
            title=title,
            timestamp=dt.strftime("%Y-%m-%d %H:%M:%S"),
            time_hhmm=dt.strftime("%H:%M"),
            reason=reason,
            exists_in_vault=note_obj is not None,
        )
        grouped.setdefault(d, []).append((dt, item))

    out: dict[date, list[DayActivityItem]] = {}
    for d, pairs in grouped.items():
        pairs.sort(key=lambda pair: (-pair[0].timestamp(), pair[1].note_id))
        out[d] = [item for _, item in pairs]
    return out


def compute_activity_streak(activity: dict[date, list[DayActivityItem]], today: date | None = None) -> int:
    """Compute consecutive active editing days ending today (or yesterday if today has no edits)."""
    cur = today or date.today()
    if not activity.get(cur):
        cur = cur - timedelta(days=1)
    streak = 0
    while activity.get(cur):
        streak += 1
        cur = cur - timedelta(days=1)
    return streak
