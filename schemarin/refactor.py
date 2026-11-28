"""
schemarin.refactor — Deterministic, non-destructive cross-vault refactoring engine.

Supports:
- Safe Note ID Renaming across YAML frontmatter, body wikilinks, and disk files
- Bulk Redirecting of Broken Wikilinks across all vault notes
- Code-block and inline-code immunity (never alters fenced ``` / ~~~ blocks or `...` spans)
- Dry-run unified diff previews, pre-change .schemarin/history/ snapshots,
  atomic UTF-8 writes preserving original LF/CRLF line endings, and lossless Batch Undo.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import difflib
import json
import os
from pathlib import Path
import re
import threading
from typing import Any
import uuid

try:
    from schemarin.history import (
        _atomic_write_json,
        _current_note_text,
        _history_dir,
        _load_disk_history_index,
        _mem_history_store,
        snapshot_note,
    )
    from schemarin.model import (
        Vault,
        parse_note_content,
        split_inline_code_segments as _split_inline_code_segments,
        split_markdown_code_segments as _split_markdown_code_segments,
    )
except ImportError:
    from history import (
        _atomic_write_json,
        _current_note_text,
        _history_dir,
        _load_disk_history_index,
        _mem_history_store,
        snapshot_note,
    )
    from model import (
        Vault,
        parse_note_content,
        split_inline_code_segments as _split_inline_code_segments,
        split_markdown_code_segments as _split_markdown_code_segments,
    )


NOTE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,80}$")
_FRONTMATTER_RE = re.compile(r"^(---[ \t]*\n)([\s\S]*?)(^---[ \t]*(?:\n|\Z))", re.M)
_WIKILINK_RE = re.compile(r"(?<!!)\[\[([^\]|#\n]+)((?:[#|][^\]]*)?)\]\]")
MAX_REFACTOR_LOG = 20


@dataclass
class FileChange:
    """Planned or applied modification to a single note file."""

    note_id: str
    rel_path: str
    new_rel_path: str
    replacements: int
    before_text: str
    after_text: str
    unified_diff: str = ""
    id_changed: bool = False


@dataclass
class RefactorPlan:
    """Dry-run execution plan computed across the entire vault."""

    action: str  # "rename_id" | "redirect_broken"
    old_id: str
    new_id: str
    changes: list[FileChange] = field(default_factory=list)
    file_moves: list[tuple[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    error: str = ""

    @property
    def is_valid(self) -> bool:
        return not self.error

    @property
    def total_replacements(self) -> int:
        return sum(ch.replacements for ch in self.changes)

    @property
    def combined_diff(self) -> str:
        return "\n".join(ch.unified_diff for ch in self.changes if ch.unified_diff)


@dataclass
class RefactorResult:
    """Outcome of executing or undoing a cross-vault refactor transaction."""

    ok: bool
    tx_id: str = ""
    action: str = ""
    old_id: str = ""
    new_id: str = ""
    modified_files: int = 0
    total_replacements: int = 0
    moved_files: list[tuple[str, str]] = field(default_factory=list)
    error: str = ""


# ── Validation & Discovery Helpers ─────────────────────────────────────────────


def validate_note_id(raw_id: str) -> tuple[bool, str, str]:
    """Validate and normalize a Schemarin note ID (`[a-z0-9][a-z0-9_-]{1,80}`)."""
    raw = (raw_id or "").strip()
    if not raw:
        return False, "", "Note ID cannot be empty."
    if any(sep in raw for sep in ("/", "\\", "..")) or any(ch.isspace() for ch in raw):
        return False, "", f"Invalid note ID '{raw}': slashes, '..', and spaces are not allowed."
    norm = raw.lower()
    if not NOTE_ID_RE.fullmatch(norm):
        return (
            False,
            norm,
            f"Invalid note ID '{raw}': must be 2-81 chars [a-z0-9_-], starting with a-z or 0-9.",
        )
    return True, norm, ""


def _closest_note_suggestion(target: str, vault: Vault) -> str:
    try:
        from schemarin.ai import _closest_vault_note_id

        return _closest_vault_note_id(target, vault)
    except Exception:
        candidates = [nid for nid in vault.notes if nid != target]
        matches = difflib.get_close_matches(target, candidates, n=1, cutoff=0.35)
        return matches[0] if matches else ""


def list_broken_link_targets(vault: Vault) -> list[dict[str, Any]]:
    """Group all vault broken link targets with source notes and suggested repairs."""
    by_target: dict[str, list[str]] = {}
    for src_id, broken_target in vault.all_broken_links():
        by_target.setdefault(broken_target, []).append(src_id)

    rows: list[dict[str, Any]] = []
    for target, sources in by_target.items():
        uniq_sources = sorted(set(sources))
        rows.append(
            {
                "target": target,
                "count": len(uniq_sources),
                "sources": uniq_sources,
                "suggested_target": _closest_note_suggestion(target, vault),
            }
        )
    rows.sort(key=lambda r: (-r["count"], r["target"]))
    return rows


# ── Byte-Exact File IO & Newline Preservation ──────────────────────────────────


def _read_note_raw_text(vault: Vault, note: Note) -> str:
    if vault.root and note.file:
        path = vault.root / note.file
        if path.exists() and path.is_file():
            return path.read_bytes().decode("utf-8", errors="replace")
    return _current_note_text(vault, note)


def _atomic_write_raw_utf8(path: Path, text: str) -> None:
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


def _same_disk_file(a: Path, b: Path) -> bool:
    try:
        return a.exists() and b.exists() and os.path.samefile(a, b)
    except OSError:
        return False


def _detect_eol(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def _to_lf(text: str) -> str:
    return text.replace("\r\n", "\n")


def _restore_eol(text_lf: str, eol: str) -> str:
    return text_lf.replace("\n", "\r\n") if eol == "\r\n" else text_lf


# ── Code-Block & Inline-Code Segmenter (imported from schemarin.model) ─────────


# ── Surgical Frontmatter & Body Rewriters ──────────────────────────────────────


def _split_frontmatter_and_body(text_lf: str) -> tuple[str | None, str, str, str]:
    """Return `(open_fence, fm_body, close_fence, body)` or `(None, '', '', text_lf)`."""
    m = _FRONTMATTER_RE.match(text_lf)
    if not m:
        return None, "", "", text_lf
    return m.group(1), m.group(2), m.group(3), text_lf[m.end() :]


def _rewrite_frontmatter_id(fm_body: str, new_id: str) -> tuple[str, bool]:
    lines = fm_body.splitlines(keepends=True)
    replaced = False
    out: list[str] = []
    for line in lines:
        m = re.match(r"^id([ \t]*:[ \t]*)(?:(['\"])([^'\"\n]*?)\2|([^'\"\n#]*?))([ \t]*(?:#[^\n]*)?)(\n?)$", line)
        if m:
            sep = m.group(1)
            if not sep.endswith((" ", "\t")):
                sep = sep + " "
            quote = m.group(2) or ""
            out.append(f"id{sep}{quote}{new_id}{quote}{m.group(5)}{m.group(6)}")
            replaced = True
        else:
            out.append(line)
    if replaced:
        return "".join(out), True
    if lines and not lines[-1].endswith("\n"):
        lines[-1] = lines[-1] + "\n"
    lines.append(f"id: {new_id}\n")
    return "".join(lines), True


def _rewrite_target_token(
    raw_tok: str,
    old_low: str,
    new_id: str,
    *,
    preserve_folder_prefix: bool,
) -> tuple[str, int]:
    """Rewrite a single wikilink/YAML target token if its stem matches `old_low`."""
    has_brackets = raw_tok.startswith("[[") and raw_tok.endswith("]]")
    inner = raw_tok[2:-2] if has_brackets else raw_tok
    suffix = ""
    if has_brackets:
        suf_m = re.match(r"^([^#|]+)([#|].*)$", inner)
        if suf_m:
            inner, suffix = suf_m.group(1), suf_m.group(2)
    cleaned = inner.strip()
    if cleaned.lower() == old_low:
        return (f"[[{new_id}{suffix}]]" if has_brackets else new_id), 1
    if "/" in cleaned or "\\" in cleaned:
        idx = max(cleaned.rfind("/"), cleaned.rfind("\\"))
        leaf = cleaned[idx + 1 :].strip().lower()
        if leaf == old_low:
            rep = f"{cleaned[: idx + 1]}{new_id}" if preserve_folder_prefix else new_id
            return (f"[[{rep}{suffix}]]" if has_brackets else rep), 1
    return raw_tok, 0


def _rewrite_body_wikilinks(
    body_lf: str,
    old_id: str,
    new_id: str,
    *,
    preserve_folder_prefix: bool,
) -> tuple[str, int]:
    old_low = old_id.strip().lower()
    count = 0

    def _replace_match(match: re.Match[str]) -> str:
        nonlocal count
        rep, c = _rewrite_target_token(
            match.group(1),
            old_low,
            new_id,
            preserve_folder_prefix=preserve_folder_prefix,
        )
        if c:
            count += c
            return f"[[{rep}{match.group(2)}]]"
        return match.group(0)

    out_parts: list[str] = []
    for is_code, seg in _split_markdown_code_segments(body_lf):
        out_parts.append(seg if is_code else _WIKILINK_RE.sub(_replace_match, seg))
    return "".join(out_parts), count


_RESERVED_LINK_DICT_KEYS = frozenset({"target", "to", "id", "relation", "rel", "type", "weight", "w"})


def _rewrite_inline_yaml_list_line(
    line: str,
    old_low: str,
    new_id: str,
    *,
    preserve_folder_prefix: bool,
) -> tuple[str, int]:
    """Rewrite targets inside inline YAML lists such as `links: [a, \"[[b]]\", c]`."""
    m = re.match(r"^([A-Za-z0-9_-]+[ \t]*:[ \t]*\[)(.*)(\][ \t]*(?:#[^\n]*)?\n?)$", line)
    if not m:
        return line, 0
    prefix, inner, suffix = m.group(1), m.group(2), m.group(3)
    count = 0

    def _rep_item(im: re.Match[str]) -> str:
        nonlocal count
        lead, quote = im.group(1), im.group(2) or ""
        tok = (im.group(3) or im.group(4) or "").strip()
        tail = im.group(5)
        rep, c = _rewrite_target_token(
            tok,
            old_low,
            new_id,
            preserve_folder_prefix=preserve_folder_prefix,
        )
        if c:
            count += c
            return f"{lead}{quote}{rep}{quote}{tail}"
        return im.group(0)

    # Split respecting [[...]], {...}, and quoted items separated by commas
    parts: list[str] = []
    buf: list[str] = []
    quote_ch = ""
    bracket_depth = 0
    brace_depth = 0
    for ch in inner:
        if quote_ch:
            buf.append(ch)
            if ch == quote_ch:
                quote_ch = ""
        elif ch in ("'", '"'):
            quote_ch = ch
            buf.append(ch)
        elif ch == "[":
            bracket_depth += 1
            buf.append(ch)
        elif ch == "]" and bracket_depth > 0:
            bracket_depth -= 1
            buf.append(ch)
        elif ch == "{":
            brace_depth += 1
            buf.append(ch)
        elif ch == "}" and brace_depth > 0:
            brace_depth -= 1
            buf.append(ch)
        elif ch == "," and bracket_depth == 0 and brace_depth == 0:
            parts.append("".join(buf))
            buf.clear()
        else:
            buf.append(ch)
    parts.append("".join(buf))

    rebuilt: list[str] = []
    for part in parts:
        if "{" in part and ":" in part:
            def _rep_flow_dict_item(dm: re.Match[str]) -> str:
                nonlocal count
                lead, quote, tok = dm.group(1), dm.group(2) or "", (dm.group(3) or dm.group(4) or "").strip()
                rep, c = _rewrite_target_token(tok, old_low, new_id, preserve_folder_prefix=preserve_folder_prefix)
                if c:
                    count += c
                    return f"{lead}{quote}{rep}{quote}"
                return dm.group(0)

            part_new = re.sub(
                r"((?:\{|,)[ \t]*(?:target|to|id)[ \t]*:[ \t]*)(?:(['\"])([^'\"\n}]+)\2|(\[\[[^\]\n]+\]\]|[^'\",}\s]+))",
                _rep_flow_dict_item,
                part,
                flags=re.I,
            )
            rebuilt.append(part_new)
            continue
        rebuilt.append(
            re.sub(
                r"^([ \t]*)(?:(['\"])([^'\"\n]+)\2|(\[\[[^\]\n]+\]\]|[^'\",\s]+))([ \t]*)$",
                _rep_item,
                part,
            )
        )

    return f"{prefix}{','.join(rebuilt)}{suffix}", count


def _rewrite_inline_flow_map_line(
    line: str,
    old_low: str,
    new_id: str,
    *,
    preserve_folder_prefix: bool,
) -> tuple[str, int]:
    """Rewrite target keys inside inline YAML flow mappings such as `links: {con_old: 0.9}`."""
    m = re.match(r"^([A-Za-z0-9_-]+[ \t]*:[ \t]*\{)(.*)(\}[ \t]*(?:#[^\n]*)?\n?)$", line)
    if not m:
        return line, 0
    prefix, inner, suffix = m.group(1), m.group(2), m.group(3)
    count = 0

    def _rep_entry(km: re.Match[str]) -> str:
        nonlocal count
        lead, q, tok, tail = km.group(1), km.group(2) or "", (km.group(3) or km.group(4) or "").strip(), km.group(5)
        rep, c = _rewrite_target_token(tok, old_low, new_id, preserve_folder_prefix=preserve_folder_prefix)
        if c:
            count += c
            return f"{lead}{q}{rep}{q}{tail}"
        return km.group(0)

    new_inner = re.sub(
        r"(^|,[ \t]*)(?:(['\"])([^'\"\n}]+)\2|(\[\[[^\]\n]+\]\]|[^'\",:{}\s]+))([ \t]*:)",
        _rep_entry,
        inner,
    )
    return f"{prefix}{new_inner}{suffix}", count


def _rewrite_frontmatter_links(
    fm_body: str,
    old_id: str,
    new_id: str,
    *,
    preserve_folder_prefix: bool,
) -> tuple[str, int]:
    """Update YAML `links:` / `edges:` entries across all 3 Schemarin formats."""
    old_low = old_id.strip().lower()
    lines = fm_body.splitlines(keepends=True)
    out: list[str] = []
    total_count = 0
    in_links_block = False
    is_list_block = False

    for line in lines:
        top_m = re.match(r"^([A-Za-z0-9_-]+)[ \t]*:(.*)$", line.rstrip("\n"))
        if top_m and not line[:1].isspace():
            key_name = top_m.group(1).lower()
            in_links_block = key_name in ("links", "edges")
            is_list_block = False
            rest_val = top_m.group(2).lstrip()
            if in_links_block and rest_val.startswith("["):
                line, c = _rewrite_inline_yaml_list_line(
                    line,
                    old_low,
                    new_id,
                    preserve_folder_prefix=preserve_folder_prefix,
                )
                total_count += c
            elif in_links_block and rest_val.startswith("{"):
                line, c = _rewrite_inline_flow_map_line(
                    line,
                    old_low,
                    new_id,
                    preserve_folder_prefix=preserve_folder_prefix,
                )
                total_count += c
            out.append(line)
            continue

        if in_links_block:
            if not line.strip() or line.lstrip().startswith("#"):
                out.append(line)
                continue
            if not line[:1].isspace() and not re.match(r"^-[ \t]+", line):
                in_links_block = False
                is_list_block = False
                out.append(line)
                continue

            if re.match(r"^[ \t]*-[ \t]+", line):
                is_list_block = True

            dict_m = re.match(
                r'^([ \t]*(?:-[ \t]+)?(?:target|to|id)[ \t]*:[ \t]*)(?:"([^"\n]+)"|\'([^\'\n]+)\'|(\[\[[^\]\n]+\]\]|[^\'\"\n#]+?))([ \t]*(?:#[^\n]*)?)(\n?)$',
                line,
                flags=re.I,
            )
            if dict_m:
                if dict_m.group(2) is not None:
                    q, raw_val = '"', dict_m.group(2)
                elif dict_m.group(3) is not None:
                    q, raw_val = "'", dict_m.group(3)
                else:
                    q, raw_val = "", dict_m.group(4)
                rep_tok, c = _rewrite_target_token(
                    raw_val.strip(),
                    old_low,
                    new_id,
                    preserve_folder_prefix=preserve_folder_prefix,
                )
                if c:
                    total_count += c
                    line = f"{dict_m.group(1)}{q}{rep_tok}{q}{dict_m.group(5)}{dict_m.group(6)}"
                    out.append(line)
                    continue

            list_m = re.match(
                r'^([ \t]*-[ \t]+)(?:"([^"\n]+)"|\'([^\'\n]+)\'|(\[\[[^\]\n]+\]\]|[^\'\"\n#]+?))([ \t]*(?:#[^\n]*)?)(\n?)$',
                line,
            )
            if list_m:
                if list_m.group(2) is not None:
                    q, raw_val = '"', list_m.group(2)
                elif list_m.group(3) is not None:
                    q, raw_val = "'", list_m.group(3)
                else:
                    q, raw_val = "", list_m.group(4)
                rep_tok, c = _rewrite_target_token(
                    raw_val.strip(),
                    old_low,
                    new_id,
                    preserve_folder_prefix=preserve_folder_prefix,
                )
                if c:
                    total_count += c
                    line = f"{list_m.group(1)}{q}{rep_tok}{q}{list_m.group(5)}{list_m.group(6)}"
                    out.append(line)
                    continue

            if not is_list_block:
                map_m = re.match(r"^([ \t]+)(['\"]?)([^'\"\s:#]+)\2([ \t]*:.*)$", line, flags=re.S)
                if map_m and map_m.group(3).strip().lower() not in _RESERVED_LINK_DICT_KEYS:
                    rep_tok, c = _rewrite_target_token(
                        map_m.group(3).strip(),
                        old_low,
                        new_id,
                        preserve_folder_prefix=preserve_folder_prefix,
                    )
                    if c:
                        total_count += c
                        q = map_m.group(2)
                        line = f"{map_m.group(1)}{q}{rep_tok}{q}{map_m.group(4)}"
                        out.append(line)
                        continue

        out.append(line)

    return "".join(out), total_count


def _format_file_diff(before_text: str, after_text: str, rel_from: str, rel_to: str) -> str:
    return "".join(
        difflib.unified_diff(
            before_text.splitlines(keepends=True),
            after_text.splitlines(keepends=True),
            fromfile=f"a/{rel_from}",
            tofile=f"b/{rel_to}",
            n=2,
        )
    )


def _rewrite_note_references(
    before_text: str,
    old_id: str,
    new_id: str,
    *,
    rename_self_id: bool,
    preserve_folder_prefix: bool,
) -> tuple[str, int, bool]:
    eol = _detect_eol(before_text)
    text_lf = _to_lf(before_text)
    open_f, fm_body, close_f, body_lf = _split_frontmatter_and_body(text_lf)

    id_changed = False
    fm_count = 0
    if open_f is not None:
        if rename_self_id:
            fm_body, id_changed = _rewrite_frontmatter_id(fm_body, new_id)
        fm_body, fm_count = _rewrite_frontmatter_links(
            fm_body,
            old_id,
            new_id,
            preserve_folder_prefix=preserve_folder_prefix,
        )
        new_body_lf, body_count = _rewrite_body_wikilinks(
            body_lf,
            old_id,
            new_id,
            preserve_folder_prefix=preserve_folder_prefix,
        )
        after_lf = f"{open_f}{fm_body}{close_f}{new_body_lf}"
    else:
        fm_block = f"---\nid: {new_id}\n---\n" if rename_self_id else ""
        id_changed = rename_self_id
        new_body_lf, body_count = _rewrite_body_wikilinks(
            body_lf,
            old_id,
            new_id,
            preserve_folder_prefix=preserve_folder_prefix,
        )
        after_lf = f"{fm_block}{new_body_lf}"

    return _restore_eol(after_lf, eol), fm_count + body_count, id_changed


# ── Dry-Run Planners ───────────────────────────────────────────────────────────


def plan_rename_note_id(vault: Vault, old_id: str, new_id: str) -> RefactorPlan:
    """Compute a dry-run RefactorPlan to safely rename a note ID and all inbound/self links."""
    old_norm = (old_id or "").strip().lower()
    if old_norm not in vault.notes:
        return RefactorPlan(
            action="rename_id",
            old_id=old_id,
            new_id=new_id,
            error=f"Source note '{old_id}' does not exist in vault.",
        )

    ok_id, new_norm, err = validate_note_id(new_id)
    if not ok_id:
        return RefactorPlan(action="rename_id", old_id=old_norm, new_id=new_id, error=err)

    if new_norm == old_norm:
        return RefactorPlan(
            action="rename_id",
            old_id=old_norm,
            new_id=new_norm,
            error="New note ID matches the current note ID.",
        )

    if new_norm in vault.notes:
        return RefactorPlan(
            action="rename_id",
            old_id=old_norm,
            new_id=new_norm,
            error=f"Target ID '{new_norm}' already exists in vault (collision).",
        )

    target_note = vault.notes[old_norm]
    old_rel = target_note.file or (f"{target_note.folder}/{old_norm}.md" if target_note.folder else f"{old_norm}.md")
    parent_rel = Path(old_rel).parent
    new_rel = (parent_rel / f"{new_norm}.md").as_posix() if parent_rel != Path(".") else f"{new_norm}.md"

    file_moves: list[tuple[str, str]] = []
    if old_rel != new_rel:
        if vault.root is not None:
            old_abs = (vault.root / old_rel).resolve()
            new_abs = (vault.root / new_rel).resolve()
            if new_abs.exists() and not _same_disk_file(old_abs, new_abs):
                return RefactorPlan(
                    action="rename_id",
                    old_id=old_norm,
                    new_id=new_norm,
                    error=f"Destination file '{new_rel}' already exists on disk.",
                )
        file_moves.append((old_rel, new_rel))

    changes: list[FileChange] = []
    warnings: list[str] = []

    for nid in sorted(vault.notes):
        note = vault.notes[nid]
        before = _read_note_raw_text(vault, note)
        is_target = nid == old_norm
        rel = note.file or (f"{note.folder}/{nid}.md" if note.folder else f"{nid}.md")
        dst_rel = new_rel if is_target else rel

        after, rep_count, id_changed = _rewrite_note_references(
            before,
            old_norm,
            new_norm,
            rename_self_id=is_target,
            preserve_folder_prefix=True,
        )
        if is_target or rep_count > 0 or after != before:
            diff_str = _format_file_diff(before, after, rel, dst_rel)
            changes.append(
                FileChange(
                    note_id=nid,
                    rel_path=rel,
                    new_rel_path=dst_rel,
                    replacements=rep_count,
                    before_text=before,
                    after_text=after,
                    unified_diff=diff_str,
                    id_changed=id_changed,
                )
            )

    if old_norm[:3] != new_norm[:3] and target_note.type != "note":
        warnings.append(f"Prefix changed while YAML `type: {target_note.type}` stays preserved.")

    return RefactorPlan(
        action="rename_id",
        old_id=old_norm,
        new_id=new_norm,
        changes=changes,
        file_moves=file_moves,
        warnings=warnings,
    )


def plan_redirect_broken_link(
    vault: Vault,
    broken_target: str,
    new_target: str,
    *,
    allow_nonexistent: bool = False,
) -> RefactorPlan:
    """Compute a dry-run RefactorPlan redirecting broken wikilinks/edges to `new_target`."""
    old_clean = (broken_target or "").strip().lower()
    if not old_clean:
        return RefactorPlan(
            action="redirect_broken",
            old_id=broken_target,
            new_id=new_target,
            error="Broken link target cannot be empty.",
        )

    ok_id, new_norm, err = validate_note_id(new_target)
    if not ok_id:
        return RefactorPlan(action="redirect_broken", old_id=old_clean, new_id=new_target, error=err)

    if not allow_nonexistent and new_norm not in vault.notes:
        return RefactorPlan(
            action="redirect_broken",
            old_id=old_clean,
            new_id=new_norm,
            error=f"Destination note '{new_norm}' does not exist in vault.",
        )

    if old_clean == new_norm:
        return RefactorPlan(
            action="redirect_broken",
            old_id=old_clean,
            new_id=new_norm,
            error="Broken target and destination target are identical.",
        )

    changes: list[FileChange] = []
    warnings: list[str] = []
    for nid in sorted(vault.notes):
        note = vault.notes[nid]
        before = _read_note_raw_text(vault, note)
        rel = note.file or (f"{note.folder}/{nid}.md" if note.folder else f"{nid}.md")
        after, rep_count, _ = _rewrite_note_references(
            before,
            old_clean,
            new_norm,
            rename_self_id=False,
            preserve_folder_prefix=False,
        )
        if rep_count > 0 and after != before:
            diff_str = _format_file_diff(before, after, rel, rel)
            changes.append(
                FileChange(
                    note_id=nid,
                    rel_path=rel,
                    new_rel_path=rel,
                    replacements=rep_count,
                    before_text=before,
                    after_text=after,
                    unified_diff=diff_str,
                    id_changed=False,
                )
            )

    if not changes:
        warnings.append(f"No references to '[[{old_clean}]]' found outside code blocks.")

    return RefactorPlan(
        action="redirect_broken",
        old_id=old_clean,
        new_id=new_norm,
        changes=changes,
        file_moves=[],
        warnings=warnings,
    )


# ── Transaction Log, Execution & Lossless Undo ─────────────────────────────────


def _refactor_log_path(root: Path) -> Path:
    return root / ".schemarin" / "refactor_log.json"


def _load_refactor_log(vault: Vault) -> list[dict[str, Any]]:
    if vault.root is None:
        store = getattr(vault, "_mem_refactor_log", None)
        return store if isinstance(store, list) else []
    p = _refactor_log_path(vault.root)
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_refactor_log(vault: Vault, entries: list[dict[str, Any]]) -> None:
    trimmed = entries[-MAX_REFACTOR_LOG:]
    if vault.root is None:
        setattr(vault, "_mem_refactor_log", trimmed)
        return
    _atomic_write_json(_refactor_log_path(vault.root), trimmed)


def has_refactor_undo(vault: Vault | None) -> bool:
    """Return True if at least one reversible cross-vault refactor transaction exists."""
    if vault is None:
        return False
    return bool(_load_refactor_log(vault))


def _maybe_rename_embedding(vault: Vault, old_id: str, new_id: str) -> None:
    try:
        from schemarin.embeddings import rename_embedding_note_id

        rename_embedding_note_id(vault, old_id, new_id)
    except Exception:
        pass


def _rebuild_vault_from_texts(vault: Vault) -> None:
    if getattr(vault, "_fts_conn", None) is not None:
        try:
            vault._fts_conn.close()
        except Exception:
            pass
        vault._fts_conn = None
    vault.__post_init__()


def _migrate_note_history(vault: Vault, old_id: str, new_id: str) -> None:
    """Migrate .schemarin/history/<slug>/ (or in-memory history) across rename_id & undo."""
    if not old_id or not new_id or old_id == new_id:
        return
    if vault.root is None:
        store = _mem_history_store(vault)
        recs = store.pop(old_id, None)
        if recs:
            target_recs = store.setdefault(new_id, [])
            for r in recs:
                r.note_id = new_id
            target_recs[:0] = recs
        return

    old_hdir = _history_dir(vault.root, old_id)
    new_hdir = _history_dir(vault.root, new_id)
    if not old_hdir.is_dir() or new_hdir.exists():
        return
    try:
        new_hdir.parent.mkdir(parents=True, exist_ok=True)
        os.replace(old_hdir, new_hdir)
        idx_entries = _load_disk_history_index(new_hdir)
        if idx_entries:
            for entry in idx_entries:
                if isinstance(entry, dict):
                    entry["note_id"] = new_id
            _atomic_write_json(new_hdir / "index.json", idx_entries)
    except OSError:
        pass


def _apply_tx_to_vault_memory(
    vault: Vault,
    action: str,
    old_id: str,
    new_id: str,
    records: list[dict[str, str]],
) -> None:
    """Refresh in-memory Note objects after applying or reverting a refactor batch."""
    old_note = vault.notes.pop(old_id, None) if (action == "rename_id" and old_id != new_id) else None

    for rec in records:
        nid = rec["note_id"]
        target_rel = rec["new_rel"]
        text = rec["text"]
        target_id = new_id if (action == "rename_id" and nid == old_id) else nid
        prev = old_note if (action == "rename_id" and nid == old_id) else vault.notes.get(nid)
        mtime = prev.mtime if prev else 0.0
        folder = prev.folder if prev else ""
        if vault.root is not None:
            abs_p = vault.root / target_rel
            if abs_p.exists():
                mtime = abs_p.stat().st_mtime
            par = Path(target_rel).parent
            folder = par.as_posix() if par != Path(".") else ""

        parsed = parse_note_content(
            _to_lf(text),
            target_id,
            file_rel=target_rel,
            mtime=mtime,
            existing=None,
            created=float(prev.created if prev else 0.0),
        )
        if prev and prev.commit and not parsed.commit:
            parsed.commit = prev.commit
        if prev and prev.pinned and not parsed.pinned and "pinned" not in _to_lf(text).lower():
            parsed.pinned = prev.pinned
        if not parsed.folder and folder:
            parsed.folder = folder
        vault.notes[parsed.id] = parsed

    _rebuild_vault_from_texts(vault)


def execute_refactor_plan(vault: Vault, plan: RefactorPlan) -> RefactorResult:
    """Snapshot affected notes, apply atomic disk & memory writes, and record Undo log."""
    if plan.error:
        return RefactorResult(
            ok=False,
            action=plan.action,
            old_id=plan.old_id,
            new_id=plan.new_id,
            error=plan.error,
        )
    if not plan.changes and not plan.file_moves:
        return RefactorResult(
            ok=False,
            action=plan.action,
            old_id=plan.old_id,
            new_id=plan.new_id,
            error=plan.warnings[0] if plan.warnings else "No changes to apply.",
        )

    for ch in plan.changes:
        note = vault.notes.get(ch.note_id)
        if note is not None:
            snapshot_note(
                vault,
                note,
                reason=f"pre_refactor_{plan.action}",
                content_override=ch.before_text,
            )

    tx_id = f"ref_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"
    backups: list[dict[str, str]] = []
    mem_updates: list[dict[str, str]] = []

    if vault.root is not None:
        try:
            for ch in plan.changes:
                src_abs = vault.root / ch.rel_path
                dst_abs = vault.root / ch.new_rel_path
                _atomic_write_raw_utf8(dst_abs, ch.after_text)
                backups.append(
                    {
                        "note_id": ch.note_id,
                        "old_rel": ch.rel_path,
                        "new_rel": ch.new_rel_path,
                        "before_text": ch.before_text,
                    }
                )
                if ch.rel_path != ch.new_rel_path and src_abs.exists() and not _same_disk_file(src_abs, dst_abs):
                    src_abs.unlink()
                mem_updates.append(
                    {"note_id": ch.note_id, "new_rel": ch.new_rel_path, "text": ch.after_text}
                )
        except OSError as exc:
            for b in reversed(backups):
                try:
                    old_p = vault.root / b["old_rel"]
                    new_p = vault.root / b["new_rel"]
                    if b["old_rel"] != b["new_rel"] and new_p.exists() and not _same_disk_file(old_p, new_p):
                        new_p.unlink()
                    _atomic_write_raw_utf8(old_p, b["before_text"])
                except OSError:
                    pass
            return RefactorResult(
                ok=False,
                action=plan.action,
                old_id=plan.old_id,
                new_id=plan.new_id,
                error=f"Atomic write failed and was rolled back: {exc}",
            )
    else:
        for ch in plan.changes:
            backups.append(
                {
                    "note_id": ch.note_id,
                    "old_rel": ch.rel_path,
                    "new_rel": ch.new_rel_path,
                    "before_text": ch.before_text,
                }
            )
            mem_updates.append(
                {"note_id": ch.note_id, "new_rel": ch.new_rel_path, "text": ch.after_text}
            )

    _apply_tx_to_vault_memory(vault, plan.action, plan.old_id, plan.new_id, mem_updates)

    log = _load_refactor_log(vault)
    log.append(
        {
            "tx_id": tx_id,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "action": plan.action,
            "old_id": plan.old_id,
            "new_id": plan.new_id,
            "total_replacements": plan.total_replacements,
            "file_moves": [list(pair) for pair in plan.file_moves],
            "backups": backups,
        }
    )
    _save_refactor_log(vault, log)

    if plan.action == "rename_id":
        _migrate_note_history(vault, plan.old_id, plan.new_id)
        _maybe_rename_embedding(vault, plan.old_id, plan.new_id)

    return RefactorResult(
        ok=True,
        tx_id=tx_id,
        action=plan.action,
        old_id=plan.old_id,
        new_id=plan.new_id,
        modified_files=len(plan.changes),
        total_replacements=plan.total_replacements,
        moved_files=list(plan.file_moves),
    )


def undo_last_refactor(vault: Vault) -> RefactorResult:
    """Revert the most recent cross-vault refactor transaction cleanly."""
    log = _load_refactor_log(vault)
    if not log:
        return RefactorResult(ok=False, error="No refactor transaction available to undo.")

    tx = log[-1]
    tx_id = str(tx.get("tx_id") or "")
    action = str(tx.get("action") or "")
    old_id = str(tx.get("old_id") or "")
    new_id = str(tx.get("new_id") or "")
    backups: list[dict[str, str]] = list(tx.get("backups") or [])
    mem_updates: list[dict[str, str]] = []
    reverted_moves: list[tuple[str, str]] = []

    if action == "rename_id" and old_id and old_id != new_id and old_id in vault.notes:
        return RefactorResult(
            ok=False,
            tx_id=tx_id,
            action=action,
            error=f"Cannot undo rename: target ID '{old_id}' already exists in vault.",
        )

    if vault.root is not None:
        # Pre-check collisions before mutating any file on disk or popping the undo log
        for b in backups:
            old_rel = b["old_rel"]
            new_rel = b["new_rel"]
            if old_rel != new_rel:
                old_abs = vault.root / old_rel
                new_abs = vault.root / new_rel
                if old_abs.exists() and not _same_disk_file(old_abs, new_abs):
                    return RefactorResult(
                        ok=False,
                        tx_id=tx_id,
                        action=action,
                        error=f"Cannot undo rename: destination '{old_rel}' already exists on disk.",
                    )

        pre_undo_disk: list[tuple[str, str, str | None]] = []
        try:
            for b in backups:
                old_rel = b["old_rel"]
                new_rel = b["new_rel"]
                before_text = b["before_text"]
                old_abs = vault.root / old_rel
                new_abs = vault.root / new_rel
                cur_text: str | None = None
                if new_abs.exists() and new_abs.is_file():
                    cur_text = new_abs.read_bytes().decode("utf-8", errors="replace")
                elif old_abs.exists() and old_abs.is_file():
                    cur_text = old_abs.read_bytes().decode("utf-8", errors="replace")

                nid = new_id if (action == "rename_id" and b["note_id"] == old_id) else b["note_id"]
                if cur_text is not None and _to_lf(cur_text) != _to_lf(before_text):
                    cur_note = vault.notes.get(nid)
                    if cur_note is not None:
                        snapshot_note(
                            vault,
                            cur_note,
                            reason="pre_refactor_undo",
                            content_override=cur_text,
                        )

                _atomic_write_raw_utf8(old_abs, before_text)
                pre_undo_disk.append((old_rel, new_rel, cur_text))
                if old_rel != new_rel:
                    if new_abs.exists() and not _same_disk_file(old_abs, new_abs):
                        new_abs.unlink()
                    reverted_moves.append((new_rel, old_rel))
                mem_updates.append({"note_id": nid, "new_rel": old_rel, "text": before_text})
        except OSError as exc:
            for old_rel, new_rel, prev_text in reversed(pre_undo_disk):
                if prev_text is None:
                    continue
                try:
                    old_p = vault.root / old_rel
                    new_p = vault.root / new_rel
                    _atomic_write_raw_utf8(new_p, prev_text)
                    if old_rel != new_rel and old_p.exists() and not _same_disk_file(old_p, new_p):
                        old_p.unlink()
                except OSError:
                    pass
            return RefactorResult(ok=False, tx_id=tx_id, action=action, error=f"Undo failed and was rolled back: {exc}")
    else:
        for b in backups:
            nid = new_id if (action == "rename_id" and b["note_id"] == old_id) else b["note_id"]
            cur_note = vault.notes.get(nid)
            if cur_note is not None:
                cur_text = _current_note_text(vault, cur_note)
                if _to_lf(cur_text) != _to_lf(b["before_text"]):
                    snapshot_note(
                        vault,
                        cur_note,
                        reason="pre_refactor_undo",
                        content_override=cur_text,
                    )
            if b["old_rel"] != b["new_rel"]:
                reverted_moves.append((b["new_rel"], b["old_rel"]))
            mem_updates.append({"note_id": nid, "new_rel": b["old_rel"], "text": b["before_text"]})

    log.pop()
    _apply_tx_to_vault_memory(vault, action, new_id if action == "rename_id" else old_id, old_id, mem_updates)
    _save_refactor_log(vault, log)

    if action == "rename_id":
        _migrate_note_history(vault, new_id, old_id)
        _maybe_rename_embedding(vault, new_id, old_id)

    return RefactorResult(
        ok=True,
        tx_id=tx_id,
        action=f"undo_{action}",
        old_id=new_id,
        new_id=old_id,
        modified_files=len(backups),
        total_replacements=int(tx.get("total_replacements", 0)),
        moved_files=reverted_moves,
    )
