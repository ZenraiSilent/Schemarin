"""model.py — OKF vault: frontmatter + typed/weighted links + claims + governance + SQLite FTS5"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import html
import json
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import threading
import time
from typing import Any
import unicodedata
import uuid

try:
    import yaml
except ImportError:  # ยังรันได้แม้ไม่มี pyyaml (อ่านได้เฉพาะ key: value แบบง่าย)
    yaml = None

# Precomputed Unicode combining mark ranges (Mn/Mc) for multilingual tag & search tokenization
# Covers Latin/Vietnamese NFD, Cyrillic, Hebrew, Arabic, Devanagari, Thai, Lao, Myanmar, Khmer, Japanese voiced NFD, etc.
COMBINING_MARK_RANGES = (
    "\u0300-\u036f"
    "\u0483-\u0489"
    "\u0591-\u05bd\u05bf\u05c1-\u05c2\u05c4-\u05c5\u05c7"
    "\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed"
    "\u0900-\u0903\u093a-\u094f\u0951-\u0957\u0962-\u0963"
    "\u0e31\u0e34-\u0e3a\u0e47-\u0e4e"
    "\u0eb1\u0eb4-\u0ebc\u0ec8-\u0ecd"
    "\u102b-\u103e\u1056-\u1059"
    "\u17b4-\u17d3\u17dd"
    "\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f"
    "\u3099-\u309a"
)
_LEADING_VOWELS = frozenset("เแโใไເແໂໃໄ")
_FOLLOWING_DEPENDENT_VOWELS = frozenset("ำะาๅຳະາ")

WIKILINK = re.compile(r"(?<!!)\[\[([^\]|#]+)(?:[#|][^\]]*)?\]\]")
LINK_LINE = re.compile(r"(?<!!)\[\[([^\]|#]+)(?:[#|][^\]]*)?\]\][ \t]*(?:\(([^)\n]*)\))?")
CLAIM_LINE = re.compile(r"^[ \t]*[-*•][ \t]*\[(\w+)\][ \t]*(.+?)[ \t]*\(([^)\n]*)\)[ \t]*$", re.M)
TAG = re.compile(rf"(?<![\w#{COMBINING_MARK_RANGES}])#([\w{COMBINING_MARK_RANGES}/-]+)")
_SEARCH_WORD_RE = re.compile(rf"[\w{COMBINING_MARK_RANGES}]+", flags=re.UNICODE)
FRONTMATTER = re.compile(r"^---[ \t]*\r?\n(.*?)(?:\r?\n)?---[ \t]*(?:\r?\n|$)", re.S)
H1_HEADING = re.compile(r"^[ \t]*#[ \t]+(.+?)[ \t]*$", re.M)


def normalize_nfc(text: str) -> str:
    """Fast-path Unicode NFC normalization (no-op for pure ASCII)."""
    if not text or text.isascii():
        return text
    return unicodedata.normalize("NFC", text)


def _has_non_ascii(text: str) -> bool:
    return bool(text) and not text.isascii()


def _is_combining_mark(ch: str) -> bool:
    return unicodedata.category(ch) in ("Mn", "Mc", "Me")


def _extract_context_snippet(text: str, needle_cf: str, before: int = 6, after: int = 28) -> str:
    """Extract a grapheme- and Thai/Lao-vowel-safe contextual snippet keeping `needle_cf` near the front."""
    clean = re.sub(r"\s+", " ", normalize_nfc(text)).strip()
    if not clean:
        return ""
    low = clean.lower()
    pos = low.find(needle_cf)
    match_len = len(needle_cf)
    if pos < 0:
        cf = clean.casefold()
        pos = cf.find(needle_cf)
        if pos < 0:
            return clean[: before + after]
        pos = min(pos, len(clean) - 1)

    start = max(0, pos - before)
    end = min(len(clean), pos + match_len + after)

    # Never start on a combining mark, dependent following vowel, or immediately after an orphan leading vowel
    while start > 0 and (
        _is_combining_mark(clean[start])
        or clean[start] in _FOLLOWING_DEPENDENT_VOWELS
        or clean[start - 1] in _LEADING_VOWELS
    ):
        start -= 1
    # Snap start forward/backward to nearest whitespace within 8 chars so words/Thai phrases aren't chopped mid-syllable
    if start > 0 and not clean[start - 1].isspace():
        back_sp = clean.rfind(" ", max(0, start - 10), start)
        if back_sp >= 0:
            start = back_sp + 1
    # Never cut off combining marks attached to the last visible character
    while end < len(clean) and _is_combining_mark(clean[end]):
        end += 1
    # If the next dropped char is a dependent following vowel (ำ / ะ / า), step back 1 base cluster
    if end < len(clean) and clean[end] in _FOLLOWING_DEPENDENT_VOWELS and end > start + 2:
        step = end - 1
        while step > start and _is_combining_mark(clean[step]):
            step -= 1
        if step > start:
            end = step
    # Trim dangling leading vowels (เ แ โ ใ ไ) and trailing spaces before ellipsis
    if end < len(clean):
        while end > start + 1 and (clean[end - 1] in _LEADING_VOWELS or clean[end - 1].isspace()):
            end -= 1

    snippet = clean[start:end].strip()
    if start > 0:
        snippet = "…" + snippet
    if end < len(clean):
        snippet = snippet + "…"
    return snippet

# type → (ชื่อกลุ่ม, glyph)
TYPES: dict[str, tuple[str, str]] = {
    "entity": ("Entities", "◆"),
    "concept": ("Concepts", "●"),
    "event": ("Events", "▲"),
    "place": ("Places", "■"),
    "procedure": ("Procedures", "▸"),
    "claim": ("Claims", "◈"),
    "source": ("Sources", "◇"),
    "question": ("Questions", "◎"),
    "note": ("Notes", "○"),
}
STAGING = "_staging"
PREFIX = {
    "ent": "entity",
    "con": "concept",
    "evt": "event",
    "plc": "place",
    "prc": "procedure",
    "clm": "claim",
    "src": "source",
    "qst": "question",
    "not": "note",
}
ALIASES = {
    "entities": "entity", "concepts": "concept", "events": "event", "places": "place",
    "procedures": "procedure", "claims": "claim", "sources": "source", "questions": "question", "notes": "note",
}


def group_meta(key: str) -> tuple[str, str]:
    if key == STAGING:
        return "Staging", "◌"
    if key == "rejected":
        return "Rejected", "⊘"
    return TYPES.get(key, (key.title(), "○"))


@dataclass
class Link:
    target: str
    relation: str = "related"
    weight: float = 1.0


@dataclass
class Claim:
    id: str
    text: str
    status: str = "active"
    confidence: float | None = None
    source: str = ""


@dataclass
class Note:
    id: str
    title: str
    body: str = ""
    tags: set[str] = field(default_factory=set)
    links: dict[str, Link] = field(default_factory=dict)   # key = target id
    folder: str = ""
    mtime: float = 0.0
    type: str = "note"
    confidence: float | None = None
    valence: float | None = None
    half_life: float | None = None                          # หน่วย: วัน
    governance: str = ""
    commit: str = ""
    claims: list[Claim] = field(default_factory=list)
    file: str = ""
    pinned: bool = False
    created: float = 0.0
    created_explicit: bool = False

    @property
    def group(self) -> str:
        gov = (self.governance or "").strip().lower()
        if gov == "rejected" and (self.folder.startswith(STAGING) or self.folder == "staging"):
            return "rejected"
        if gov in ("approved", "confirmed", "rejected", "deprecated", "retracted", "superseded"):
            return self.type
        if gov in ("staging", "pending", "draft", "candidate") or self.folder.startswith(STAGING):
            return STAGING
        return self.type

    def effective_confidence(self, now: float | None = None) -> float | None:
        """confidence หลังลดลงตาม half-life (นับจากเวลาแก้ไขล่าสุด)"""
        if self.confidence is None or not self.half_life or not math.isfinite(self.half_life) or self.half_life <= 0:
            return self.confidence
        age_days = max(0.0, ((now or time.time()) - self.mtime) / 86400)
        return self.confidence * 0.5 ** (age_days / self.half_life)


@dataclass
class SearchHit:
    note: Note
    score: float
    snippet: str = ""
    match_field: str = ""   # "id" | "title" | "tag" | "claim" | "body"


@dataclass
class Vault:
    root: Path | None
    notes: dict[str, Note]

    def __post_init__(self) -> None:
        self._fts_conn: sqlite3.Connection | None = None
        self._norm_cache: dict[str, tuple[tuple[Any, ...], dict[str, Any]]] = {}
        self.edges: set[tuple[str, str]] = set()
        self.weights: dict[tuple[str, str], float] = {}
        self.neighbors: dict[str, set[str]] = {nid: set() for nid in self.notes}

        # Tolerant ingestion: resolve folder-qualified wikilinks (e.g. [[folder/note]] -> note)
        stem_map: dict[str, str] = {}
        for nid, note in self.notes.items():
            if note.file:
                stem_map.setdefault(Path(note.file).stem.lower(), nid)
            stem_map.setdefault(nid.replace(" ", "_"), nid)

        def _prefer_link(existing: Link | None, candidate: Link) -> Link:
            if existing is None:
                return candidate
            ex_explicit = existing.relation != "related" or existing.weight != 1.0
            cand_explicit = candidate.relation != "related" or candidate.weight != 1.0
            if ex_explicit and not cand_explicit:
                return existing
            if cand_explicit and not ex_explicit:
                return candidate
            if candidate.weight > existing.weight:
                return candidate
            return existing

        for note in self.notes.values():
            remapped: dict[str, Link] = {}
            changed = False
            for target, link in note.links.items():
                resolved = target
                if resolved not in self.notes and ("/" in resolved or "\\" in resolved):
                    leaf = resolved.replace("\\", "/").rsplit("/", 1)[-1].strip().lower()
                    if leaf in self.notes:
                        resolved = leaf
                    elif leaf in stem_map:
                        resolved = stem_map[leaf]
                elif resolved not in self.notes and resolved in stem_map:
                    resolved = stem_map[resolved]
                if resolved != target:
                    changed = True
                    link = Link(resolved, link.relation, link.weight)
                remapped[resolved] = _prefer_link(remapped.get(resolved), link)
            if changed:
                note.links = remapped

            for target, link in note.links.items():
                if target in self.notes and target != note.id:
                    key = tuple(sorted((note.id, target)))
                    self.edges.add(key)
                    self.weights[key] = max(self.weights.get(key, 0.0), link.weight)
                    self.neighbors[key[0]].add(key[1])
                    self.neighbors[key[1]].add(key[0])

    def _ensure_fts(self) -> sqlite3.Connection | None:
        if self._fts_conn is not None:
            return self._fts_conn
        try:
            conn = sqlite3.connect(":memory:")
            conn.execute(
                "CREATE VIRTUAL TABLE notes_fts USING fts5(id, title, tags, claims, body, tokenize='unicode61')"
            )
            rows = [
                (
                    normalize_nfc(n.id),
                    normalize_nfc(n.title),
                    " ".join(normalize_nfc(t) for t in sorted(n.tags)),
                    " ".join(normalize_nfc(c.text) for c in n.claims),
                    normalize_nfc(n.body),
                )
                for n in self.notes.values()
            ]
            conn.executemany("INSERT INTO notes_fts VALUES (?, ?, ?, ?, ?)", rows)
            self._fts_conn = conn
            return conn
        except Exception:
            self._fts_conn = None
            return None

    def _note_search_entry(self, note: Note) -> dict[str, Any]:
        """Lazy signature-keyed NFC + casefold cache for fast live multilingual search."""
        sig = (
            note.mtime,
            len(note.body),
            hash(note.body),
            len(note.claims),
            tuple(c.text for c in note.claims),
            note.title,
            frozenset(note.tags),
        )
        cached = self._norm_cache.get(note.id)
        if cached is not None and cached[0] == sig:
            return cached[1]
        id_cf = normalize_nfc(note.id).casefold()
        title_cf = normalize_nfc(note.title).casefold()
        tags_cf = tuple(normalize_nfc(t).casefold() for t in note.tags)
        claims_raw = tuple(normalize_nfc(c.text) for c in note.claims)
        claims_cf = tuple(c.casefold() for c in claims_raw)
        body_raw = normalize_nfc(note.body)
        body_cf = body_raw.casefold()
        all_cf = "\n".join((id_cf, title_cf, " ".join(tags_cf), "\n".join(claims_cf), body_cf))
        entry: dict[str, Any] = {
            "id_cf": id_cf,
            "title_cf": title_cf,
            "tags_cf": tags_cf,
            "claims_raw": claims_raw,
            "claims_cf": claims_cf,
            "body_raw": body_raw,
            "body_cf": body_cf,
            "all_cf": all_cf,
        }
        self._norm_cache[note.id] = (sig, entry)
        return entry

    def search(self, raw_query: str, limit: int = 50, full_text_min_len: int = 3) -> list[SearchHit]:
        """Search notes using NFC/casefold id/title/tags + SQLite FTS5 BM25 + multilingual substring fallback."""
        query = normalize_nfc(raw_query.strip()).casefold()
        if not query:
            return []

        hits_by_id: dict[str, SearchHit] = {}
        for n in self.notes.values():
            entry = self._note_search_entry(n)
            id_cf = entry["id_cf"]
            title_cf = entry["title_cf"]
            tags_cf = entry["tags_cf"]
            score = 0.0
            field_name = ""
            if id_cf.startswith(query):
                score, field_name = 100.0, "id"
            elif title_cf.startswith(query):
                score, field_name = 80.0, "title"
            elif query in id_cf:
                score, field_name = 60.0, "id"
            elif query in title_cf:
                score, field_name = 40.0, "title"
            elif any(query in t for t in tags_cf):
                score, field_name = 20.0, "tag"
            if score > 0:
                hits_by_id[n.id] = SearchHit(n, score, "", field_name)

        is_non_ascii = _has_non_ascii(query)
        eff_min_len = min(full_text_min_len, 2) if is_non_ascii else full_text_min_len

        if len(query) >= eff_min_len:
            conn = self._ensure_fts()
            tokens = _SEARCH_WORD_RE.findall(query)
            if conn is not None and tokens:
                fts_q = " ".join(f'"{t}"*' for t in tokens)
                try:
                    cur = conn.execute(
                        """
                        SELECT id,
                               bm25(notes_fts, 10.0, 8.0, 5.0, 4.0, 2.0) AS rank,
                               snippet(notes_fts, 3, '', '', '…', 8) AS claim_snip,
                               snippet(notes_fts, 4, '', '', '…', 8) AS body_snip
                        FROM notes_fts
                        WHERE notes_fts MATCH ?
                        ORDER BY rank
                        LIMIT ?
                        """,
                        (fts_q, limit),
                    )
                    for nid, rank, claim_snip, body_snip in cur.fetchall():
                        note = self.notes.get(nid)
                        if note is None:
                            continue
                        raw_snip = ""
                        m_field = "body"
                        if claim_snip and any(t in normalize_nfc(claim_snip).casefold() for t in tokens):
                            raw_snip = claim_snip
                            m_field = "claim"
                        elif body_snip:
                            raw_snip = body_snip
                            m_field = "body"
                        clean_snip = re.sub(r"\s+", " ", raw_snip).strip()
                        if clean_snip and (clean_snip.startswith("…") or any(ord(ch) > 127 for ch in clean_snip)):
                            if m_field == "claim" and note.claims:
                                for c in note.claims:
                                    c_cf = normalize_nfc(c.text).casefold()
                                    hit_tok = next((t for t in tokens if t in c_cf), "")
                                    if hit_tok:
                                        clean_snip = _extract_context_snippet(c.text, hit_tok, before=10, after=34)
                                        break
                            elif m_field == "body" and note.body:
                                body_plain = re.sub(r"^---[\s\S]*?---\s*", "", note.body)
                                b_cf = normalize_nfc(body_plain).casefold()
                                hit_tok = next((t for t in tokens if t in b_cf), "")
                                if hit_tok:
                                    clean_snip = _extract_context_snippet(body_plain, hit_tok, before=10, after=34)

                        if nid in hits_by_id:
                            if clean_snip and not hits_by_id[nid].snippet:
                                hits_by_id[nid].snippet = clean_snip
                        else:
                            # BM25 rank in SQLite FTS5 is negative (more negative = better match)
                            bm25_boost = min(9.0, max(0.0, -float(rank or 0.0)))
                            hits_by_id[nid] = SearchHit(note, 10.0 + bm25_boost, clean_snip, m_field)
                except sqlite3.Error:
                    pass

            # Script-agnostic substring fallback for non-space-delimited scripts (Thai/CJK/etc.) or FTS5 fallback
            if is_non_ascii or conn is None:
                terms = [t for t in query.split() if t]
                if terms:
                    for n in self.notes.values():
                        entry = self._note_search_entry(n)
                        if not all(t in entry["all_cf"] for t in terms):
                            continue
                        matched_claim_idx = -1
                        matched_claim_term = ""
                        claim_occ = 0
                        for idx, c_cf in enumerate(entry["claims_cf"]):
                            for t in terms:
                                cnt = c_cf.count(t)
                                if cnt:
                                    claim_occ += cnt
                                    if matched_claim_idx < 0:
                                        matched_claim_idx = idx
                                        matched_claim_term = t

                        body_cf = entry["body_cf"]
                        matched_body_term = ""
                        body_occ = 0
                        for t in terms:
                            cnt = body_cf.count(t)
                            if cnt:
                                body_occ += cnt
                                if not matched_body_term:
                                    matched_body_term = t

                        if matched_claim_idx >= 0:
                            clean_snip = _extract_context_snippet(entry["claims_raw"][matched_claim_idx], matched_claim_term)
                            m_field = "claim"
                            sub_score = min(18.5, 14.5 + 0.8 * claim_occ)
                        elif matched_body_term:
                            clean_snip = _extract_context_snippet(entry["body_raw"], matched_body_term)
                            m_field = "body"
                            sub_score = min(16.0, 11.0 + 0.6 * body_occ)
                        else:
                            if n.id not in hits_by_id:
                                matched_field = "title" if any(t in entry["title_cf"] for t in terms) else "tag"
                                hits_by_id[n.id] = SearchHit(n, 19.5 if matched_field == "title" else 19.0, "", matched_field)
                            continue

                        if n.id in hits_by_id:
                            if clean_snip and not hits_by_id[n.id].snippet:
                                hits_by_id[n.id].snippet = clean_snip
                        else:
                            hits_by_id[n.id] = SearchHit(n, sub_score, clean_snip, m_field)

        results = sorted(hits_by_id.values(), key=lambda h: (-h.score, h.note.id))
        return results[:limit]

    def note_matches_field(self, note: Note, query: str, field_name: str) -> bool:
        """Check whether `note` matches `query` inside a specific indexed field ('id'|'title'|'tag'|'claim'|'body')."""
        fld = (field_name or "").strip().lower()
        if fld in ("tags", "tag"):
            fld = "tag"
        elif fld in ("claims", "claim"):
            fld = "claim"
        if not fld:
            return True

        q = normalize_nfc(query or "").casefold().strip()
        if not q:
            return True
        tokens = _SEARCH_WORD_RE.findall(q) or q.split()
        entry = self._note_search_entry(note)

        def _text_matches(target_cf: str) -> bool:
            if q in target_cf:
                return True
            return bool(tokens) and all(t in target_cf for t in tokens)

        if fld == "id":
            return _text_matches(entry["id_cf"])
        if fld == "title":
            return _text_matches(entry["title_cf"])
        if fld == "tag":
            return any(_text_matches(t) for t in entry["tags_cf"])
        if fld == "claim":
            return any(_text_matches(c) for c in entry["claims_cf"])
        if fld == "body":
            plain_cf = _strip_markdown_code(entry["body_raw"]).casefold()
            return _text_matches(plain_cf)
        return False

    def weight(self, a: str, b: str) -> float:
        return self.weights.get(tuple(sorted((a, b))), 0.0)

    def link(self, a: str, b: str) -> Link | None:
        return self.notes[a].links.get(b) or self.notes[b].links.get(a)

    def backlinks(self, nid: str) -> list[str]:
        return sorted(n.id for n in self.notes.values() if nid in n.links)

    def incoming(self, nid: str) -> list[tuple[str, Link]]:
        found = [(n.id, n.links[nid]) for n in self.notes.values() if nid in n.links]
        return sorted(found, key=lambda x: -x[1].weight)

    def broken_links(self, nid: str) -> list[str]:
        return sorted(t for t in self.notes[nid].links if t not in self.notes)

    def all_broken_links(self) -> list[tuple[str, str]]:
        out = []
        for nid, note in self.notes.items():
            for target in note.links:
                if target not in self.notes:
                    out.append((nid, target))
        return sorted(out)

    def decaying_notes(self, threshold: float = 0.50, now: float | None = None) -> list[Note]:
        out = [
            n for n in self.notes.values()
            if (eff := n.effective_confidence(now)) is not None and eff < threshold
        ]
        return sorted(out, key=lambda n: n.effective_confidence(now) or 0.0)

    def detect_conflicts(self) -> list[tuple[str, str, str]]:
        conflicts: list[tuple[str, str, str]] = []
        asym_rels = {"part_of", "parent_of", "causes", "subclass_of", "contains"}
        seen_pairs = set()

        for nid, note in self.notes.items():
            for target, link in note.links.items():
                if target in self.notes and link.relation.lower() in asym_rels:
                    pair = tuple(sorted((nid, target)))
                    if pair not in seen_pairs:
                        seen_pairs.add(pair)
                        back_link = self.notes[target].links.get(nid)
                        if back_link and back_link.relation.lower() == link.relation.lower():
                            conflicts.append((
                                nid,
                                "asymmetric_cycle",
                                f"Mutual '{link.relation}' cycle between [[{nid}]] and [[{target}]]",
                            ))
                if link.relation.lower() in ("contradicts", "disputes"):
                    conflicts.append((
                        nid,
                        "contradiction_link",
                        f"Explicit contradiction link to [[{target}]] ({link.relation})",
                    ))

            if note.confidence is not None:
                for c in note.claims:
                    if c.confidence is not None and c.confidence > note.confidence + 0.30:
                        conflicts.append((
                            nid,
                            "conf_anomaly",
                            f"Claim [{c.id}] confidence ({c.confidence:.2f}) exceeds note ({note.confidence:.2f})",
                        ))

        claim_map: dict[str, list[tuple[str, Claim]]] = {}
        for nid, note in self.notes.items():
            for c in note.claims:
                norm_text = re.sub(r"\s+", " ", c.text.strip().lower())
                if len(norm_text) > 10:
                    claim_map.setdefault(norm_text, []).append((nid, c))

        for text_k, matches in claim_map.items():
            if len(matches) > 1:
                statuses = set(c.status.lower() for _, c in matches)
                if ("active" in statuses) and ({"retracted", "disputed", "rejected"} & statuses):
                    src_list = ", ".join(f"{nid}[{c.id}:{c.status}]" for nid, c in matches)
                    conflicts.append((
                        matches[0][0],
                        "claim_status_clash",
                        f"Opposing claim statuses for statement: {src_list}",
                    ))

        return conflicts

    def validate(self) -> list[str]:
        issues: list[str] = []
        for nid, note in self.notes.items():
            if note.confidence is not None and not (0.0 <= note.confidence <= 1.0):
                issues.append(f"[{nid}] confidence {note.confidence} out of range [0, 1]")
            if note.valence is not None and not (-1.0 <= note.valence <= 1.0):
                issues.append(f"[{nid}] valence {note.valence} out of range [-1, 1]")
            if note.half_life is not None and (not math.isfinite(note.half_life) or note.half_life <= 0):
                issues.append(f"[{nid}] half_life {note.half_life} must be > 0")
            for target, link in note.links.items():
                if not (0.0 <= link.weight <= 1.0):
                    issues.append(f"[{nid} -> {target}] link weight {link.weight} out of range [0, 1]")
                if target not in self.notes:
                    issues.append(f"[{nid}] broken link -> [[{target}]]")
            if self.root and note.file:
                p = Path(note.file)
                if p.stem.lower() != note.id.lower():
                    issues.append(f"[{nid}] id mismatch with file stem '{p.stem}'")

        for src_nid, itype, desc in self.detect_conflicts():
            issues.append(f"[{src_nid}] {itype}: {desc}")

        return issues

    @property
    def orphans(self) -> list[str]:
        return [n for n, nb in self.neighbors.items() if not nb]

    def update_note(self, note: Note) -> None:
        self.notes[note.id] = note
        if getattr(self, "_fts_conn", None) is not None:
            try:
                self._fts_conn.close()
            except Exception:
                pass
            self._fts_conn = None
        self.__post_init__()

    def remove_note(self, nid: str) -> Note | None:
        removed = self.notes.pop(nid, None)
        if removed is not None:
            if getattr(self, "_fts_conn", None) is not None:
                try:
                    self._fts_conn.close()
                except Exception:
                    pass
                self._fts_conn = None
            self.__post_init__()
        return removed


# ── parsing helpers ──────────────────────────────────────────────────────────
def _num(value) -> float | None:
    try:
        return float(str(value).split()[0])
    except (TypeError, ValueError, IndexError):
        return None


def _weight(value) -> float:
    n = _num(value)
    return 1.0 if n is None else max(0.0, min(1.0, n))


def _yaml(text: str) -> dict:
    if yaml is not None:
        try:
            data = yaml.safe_load(text)
            return data if isinstance(data, dict) else {}
        except yaml.YAMLError:
            return {}
    data = {}
    for line in text.splitlines():
        if m := re.match(r"^([\w-]+):\s*(.*)$", line):
            data[m.group(1)] = m.group(2).strip().strip("'\"")
    return data


def _parse_created_ts(raw: Any) -> float:
    """Parse YAML created/date scalar (PyYAML date/datetime, ISO string, or POSIX seconds) into epoch seconds."""
    if raw is None or isinstance(raw, bool):
        return 0.0
    if isinstance(raw, datetime):
        try:
            return raw.timestamp()
        except (OSError, OverflowError, ValueError):
            return 0.0
    if isinstance(raw, date):
        try:
            return datetime(raw.year, raw.month, raw.day).timestamp()
        except (OSError, OverflowError, ValueError):
            return 0.0
    if isinstance(raw, (int, float)):
        val = float(raw)
        return val if math.isfinite(val) and val >= 31_536_000 else 0.0
    s = str(raw).strip().strip("'\"")
    if not s:
        return 0.0
    iso_cand = f"{s[:-1]}+00:00" if s.endswith(("Z", "z")) else s
    try:
        dt = datetime.fromisoformat(iso_cand)
        if dt.year < 1971:
            return 0.0
        return dt.timestamp()
    except (ValueError, OSError, OverflowError):
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt).timestamp()
        except (ValueError, OSError, OverflowError):
            pass
    return 0.0


def _stat_created_ts(st: os.stat_result) -> float:
    """Resolve file creation timestamp from OS stat, clamping against st_mtime."""
    birthtime = getattr(st, "st_birthtime", None)
    if isinstance(birthtime, (int, float)) and birthtime > 0:
        cand = float(birthtime)
    elif sys.platform == "win32" and getattr(st, "st_ctime", 0) > 0:
        cand = float(st.st_ctime)
    else:
        cand = float(getattr(st, "st_mtime", 0.0) or 0.0)
    if st.st_mtime and st.st_mtime > 0 and cand > st.st_mtime:
        cand = float(st.st_mtime)
    return cand


def _tags(raw) -> set[str]:
    if not raw:
        return set()
    if isinstance(raw, str):
        raw = raw.strip("[]").split(",")
    return {normalize_nfc(str(t).strip().strip("'\"#")) for t in raw if str(t).strip()}


def _parse_parens(text: str) -> tuple[str | None, dict[str, str]]:
    """'related, weight: 0.9' หรือ 'related, 0.9' → ('related', {'weight': '0.9'})"""
    bare, keyed = None, {}
    for part in (p.strip() for p in text.split(",")):
        if ":" in part:
            k, v = (x.strip() for x in part.split(":", 1))
            keyed[k.lower()] = v
        elif part:
            if _num(part) is not None:
                keyed.setdefault("weight", part)
            else:
                bare = part
    return bare, keyed


def _links_from_meta(raw) -> dict[str, Link]:
    out: dict[str, Link] = {}
    if isinstance(raw, dict):                      # {target: 0.9} หรือ {target: {relation, weight}}
        items = [({"target": k, **v} if isinstance(v, dict) else {"target": k, "weight": v})
                 for k, v in raw.items()]
    elif isinstance(raw, list):
        items = raw
    else:
        return out
    for item in items:
        if isinstance(item, dict):
            target = item.get("target") or item.get("to") or item.get("id")
            if not target:
                continue
            rel = item.get("relation") or item.get("rel") or item.get("type") or "related"
            link = Link(str(target), str(rel), _weight(item.get("weight", item.get("w"))))
        else:
            link = Link(str(item))
        link.target = link.target.strip("[] ").lower()
        out[link.target] = link
    return out


def split_inline_code_segments(text: str) -> list[tuple[bool, str]]:
    """Split plain Markdown text into `(is_inline_code, segment)` preserving every byte."""
    segments: list[tuple[bool, str]] = []
    n = len(text)
    pos = 0
    plain_start = 0

    while pos < n:
        if text[pos] != "`":
            pos += 1
            continue

        tick_end = pos
        while tick_end < n and text[tick_end] == "`":
            tick_end += 1
        tick_len = tick_end - pos

        scan = tick_end
        found_end = -1
        while scan < n:
            if text[scan] == "\n" and scan + 1 < n and text[scan + 1] == "\n":
                break
            if text[scan] == "`":
                close_end = scan
                while close_end < n and text[close_end] == "`":
                    close_end += 1
                if (close_end - scan) == tick_len:
                    found_end = close_end
                    break
                scan = close_end
                continue
            scan += 1

        if found_end != -1:
            if pos > plain_start:
                segments.append((False, text[plain_start:pos]))
            segments.append((True, text[pos:found_end]))
            pos = found_end
            plain_start = found_end
        else:
            pos = tick_end

    if plain_start < n:
        segments.append((False, text[plain_start:]))
    return segments


def split_markdown_code_segments(body_lf: str) -> list[tuple[bool, str]]:
    """Split Markdown body into `(is_code, segment)` skipping fenced & inline code."""
    out: list[tuple[bool, str]] = []
    fence_char = ""
    fence_len = 0
    chunk: list[str] = []
    in_fence = False

    for line in body_lf.splitlines(keepends=True):
        stripped_indent = line.lstrip(" \t")
        indent_len = len(line) - len(stripped_indent)
        if not in_fence:
            if indent_len <= 3 and (stripped_indent.startswith("```") or stripped_indent.startswith("~~~")):
                marker = stripped_indent[0]
                run = 0
                while run < len(stripped_indent) and stripped_indent[run] == marker:
                    run += 1
                rest = stripped_indent[run:]
                if marker != "`" or "`" not in rest:
                    if chunk:
                        out.extend(split_inline_code_segments("".join(chunk)))
                        chunk.clear()
                    in_fence = True
                    fence_char = marker
                    fence_len = run
                    chunk.append(line)
                    continue
            chunk.append(line)
        else:
            chunk.append(line)
            if indent_len <= 3 and stripped_indent.startswith(fence_char):
                run = 0
                while run < len(stripped_indent) and stripped_indent[run] == fence_char:
                    run += 1
                if run >= fence_len and stripped_indent[run:].strip() == "":
                    out.append((True, "".join(chunk)))
                    chunk.clear()
                    in_fence = False
                    fence_char = ""
                    fence_len = 0

    if chunk:
        joined = "".join(chunk)
        if in_fence:
            out.append((True, joined))
        else:
            out.extend(split_inline_code_segments(joined))
    return out


def _strip_markdown_code(body: str) -> str:
    """Replace fenced and inline code spans with whitespace preserving line boundaries."""
    if not body or ("`" not in body and "~" not in body):
        return body
    body_lf = body.replace("\r\n", "\n")
    parts: list[str] = []
    for is_code, seg in split_markdown_code_segments(body_lf):
        if is_code:
            parts.append("\n" * seg.count("\n") if "\n" in seg else " ")
        else:
            parts.append(seg)
    return "".join(parts)


def _links_from_body(body: str) -> dict[str, Link]:
    out: dict[str, Link] = {}
    clean_body = _strip_markdown_code(body)
    for m in LINK_LINE.finditer(clean_body):
        target = m.group(1).strip().lower()
        rel, w = "related", 1.0
        if m.group(2):
            bare, keyed = _parse_parens(m.group(2))
            rel = keyed.get("relation") or keyed.get("rel") or bare or rel
            w = _weight(keyed.get("weight", keyed.get("w")))
        prev = out.get(target)
        if prev is None or (prev.relation == "related" and prev.weight == 1.0):
            out[target] = Link(target, rel, w)
    return out


def _claims_from_meta(raw) -> list[Claim]:
    if not isinstance(raw, list):
        return []
    out = []
    for i, item in enumerate(raw, 1):
        if isinstance(item, dict):
            text = item.get("text") or item.get("claim") or item.get("statement") or ""
            out.append(Claim(
                str(item.get("id", f"c{i}")), str(text), str(item.get("status", "active")),
                _num(item.get("confidence", item.get("conf"))),
                str(item.get("source", item.get("src", "")) or ""),
            ))
        elif item:
            out.append(Claim(f"c{i}", str(item)))
    return out


def _claims_from_body(body: str) -> list[Claim]:
    out = []
    clean_body = _strip_markdown_code(body.replace("\r\n", "\n"))
    for m in CLAIM_LINE.finditer(clean_body):
        bare, keyed = _parse_parens(m.group(3))
        out.append(Claim(
            m.group(1), m.group(2), bare or "active",
            _num(keyed.get("conf", keyed.get("confidence"))),
            keyed.get("src", keyed.get("source", "")),
        ))
    return out


def _yaml_scalar_str(val: str) -> str:
    """Format a scalar string safely for inline YAML lists (`tags: [...]`)."""
    s = str(val).replace("\r", " ").replace("\n", " ").strip()
    low = s.lower()
    if (
        not s
        or low in ("true", "false", "null", "~", "yes", "no", "on", "off")
        or re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", s)
        or any(ch in s for ch in (":", ",", "[", "]", "{", "}", "#", '"', "'", "&", "*", "!", "|", ">", "%", "@", "`"))
        or any(ch.isspace() for ch in s)
    ):
        escaped = s.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return s


def parse_note_content(text: str, nid: str, file_rel: str = "", mtime: float = 0.0,
                       existing: Note | None = None, created: float = 0.0,
                       preserve_missing_from_existing: bool = True) -> Note:
    meta, body = {}, text
    if m := FRONTMATTER.match(text):
        meta, body = _yaml(m.group(1)), text[m.end():]

    clean_body = _strip_markdown_code(body.replace("\r\n", "\n"))
    stem = nid
    ex = existing if preserve_missing_from_existing else None

    raw_gov = meta.get("governance") if "governance" in meta else (ex.governance if ex else "")
    if raw_gov is None:
        raw_gov = ""
    if isinstance(raw_gov, dict):
        status = str(raw_gov.get("status") or "").strip().lower()
        commit = str(raw_gov.get("commit") or (existing.commit if existing else ""))
    else:
        status = str(raw_gov).strip().lower()
        commit = str(meta.get("commit") or (existing.commit if existing else ""))

    typ = str(meta.get("type") or (ex.type if ex else PREFIX.get(stem.split("_", 1)[0].lower(), "note"))).strip().lower()
    typ = ALIASES.get(typ, typ)

    links = _links_from_body(body)
    links.update(_links_from_meta(meta.get("links") or meta.get("edges")))

    meta_tags = _tags(meta.get("tags"))
    body_tags = {normalize_nfc(t) for t in TAG.findall(clean_body)}
    all_tags = meta_tags | body_tags

    raw_pinned = meta.get("pinned")
    if raw_pinned is not None:
        pinned = bool(raw_pinned)
    elif ex:
        pinned = ex.pinned
    else:
        pinned = ("pinned" in {t.lower() for t in all_tags})

    ext_meta = meta.get("extensions") if isinstance(meta.get("extensions"), dict) else (
        meta.get("metadata") if isinstance(meta.get("metadata"), dict) else {}
    )
    has_val = "valence" in meta or "valence" in ext_meta
    raw_val = meta.get("valence") if "valence" in meta else ext_meta.get("valence")

    if meta.get("title"):
        resolved_title = str(meta["title"])
    elif ex:
        resolved_title = ex.title
    elif h1 := H1_HEADING.search(clean_body):
        resolved_title = h1.group(1).strip()
    else:
        resolved_title = stem

    eff_mtime = mtime or time.time()
    yaml_created = 0.0
    for c_key in ("created", "created_at", "date"):
        if c_key in meta:
            parsed_c = _parse_created_ts(meta.get(c_key))
            if parsed_c > 0:
                yaml_created = parsed_c
                break
    if yaml_created > 0:
        eff_created = yaml_created
        created_explicit = True
    else:
        created_explicit = False
        eff_created = created or (existing.created if existing else 0.0) or eff_mtime

    meta_claims = _claims_from_meta(meta.get("claims"))
    body_claims = _claims_from_body(body)
    if meta_claims and body_claims:
        body_map = {c.id: c for c in body_claims}
        merged_claims: list[Claim] = []
        for mc in meta_claims:
            merged_claims.append(body_map.pop(mc.id, mc))
        for bc in body_claims:
            if bc.id in body_map:
                merged_claims.append(bc)
        claims = merged_claims
    else:
        claims = meta_claims or body_claims

    return Note(
        id=str(meta.get("id") or (existing.id if existing else stem)).lower(),
        title=resolved_title,
        body=body,
        tags=all_tags,
        links=links,
        folder=existing.folder if existing else "",
        mtime=eff_mtime,
        type=typ,
        confidence=_num(meta.get("confidence")) if "confidence" in meta else (ex.confidence if ex else None),
        valence=_num(raw_val) if has_val else (ex.valence if ex else None),
        half_life=_num(meta.get("half_life") or meta.get("half_life_days") or meta.get("halflife")) if (
            "half_life" in meta or "half_life_days" in meta or "halflife" in meta
        ) else (ex.half_life if ex else None),
        governance=status,
        commit=commit,
        claims=claims,
        file=file_rel or (existing.file if existing else f"{stem}.md"),
        pinned=pinned,
        created=eff_created,
        created_explicit=created_explicit,
    )


def _managed_frontmatter_fields(note: Note) -> dict[str, str | None]:
    """Return formatted YAML lines for Schemarin-managed frontmatter fields."""
    safe_title = (
        str(note.title)
        .replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r", " ")
        .replace("\n", " ")
    )
    hl = None
    if note.half_life is not None:
        hl = f"half_life: {int(note.half_life) if float(note.half_life).is_integer() else note.half_life}"
    pinned_line = (
        "pinned: true"
        if note.pinned
        else ("pinned: false" if "pinned" in {t.lower() for t in note.tags} else None)
    )
    return {
        "id": f"id: {note.id}",
        "title": f'title: "{safe_title}"',
        "type": f"type: {note.type}",
        "confidence": f"confidence: {note.confidence:.2f}" if note.confidence is not None else None,
        "valence": f"valence: {note.valence:.2f}" if note.valence is not None else None,
        "half_life": hl,
        "tags": f"tags: [{', '.join(_yaml_scalar_str(t) for t in sorted(note.tags))}]" if note.tags else None,
        "governance": f"governance: {note.governance}" if note.governance else None,
        "pinned": pinned_line,
    }


def _append_body_and_extras(
    lines: list[str], note: Note, skip_claim_ids: set[str] | None = None
) -> str:
    body_clean = note.body.strip()
    if body_clean:
        lines.append(body_clean)
        lines.append("")

    # ถ้า claims ยังไม่ได้เขียนไว้ใน body ให้เติมต่อท้าย
    existing_claims = {c.id for c in _claims_from_body(note.body)} | (skip_claim_ids or set())
    extra_claims = [c for c in note.claims if c.id not in existing_claims]
    if extra_claims:
        lines.append("## Claims\n")
        for c in extra_claims:
            conf_str = f", conf: {c.confidence:.2f}" if c.confidence is not None else ""
            src_str = f", src: {c.source}" if c.source else ""
            lines.append(f"- [{c.id}] {c.text} ({c.status}{conf_str}{src_str})")
        lines.append("")

    # ถ้า links ยังไม่ได้เขียนไว้ใน body ให้เติมต่อท้าย
    existing_links = set(_links_from_body(note.body).keys())
    extra_links = [l for t, l in note.links.items() if t not in existing_links]
    if extra_links:
        lines.append("## Links\n")
        for link in sorted(extra_links, key=lambda l: -l.weight):
            lines.append(f"[[{link.target}]] ({link.relation}, {link.weight:.2f})")
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def dump_note_markdown(note: Note, root: Path | None = None) -> str:
    """แปลง Note กลับเป็น Markdown string พร้อม YAML frontmatter"""
    if root and note.file:
        path = root / note.file
        if path.exists():
            return path.read_text(encoding="utf-8", errors="replace")

    lines = ["---"]
    for val in _managed_frontmatter_fields(note).values():
        if val is not None:
            lines.append(val)
    if note.created_explicit and note.created > 0:
        lines.append(f"created: {datetime.fromtimestamp(note.created).strftime('%Y-%m-%d')}")
    lines.append("---\n")
    return _append_body_and_extras(lines, note)


def render_note_markdown(note: Note, base_text: str | None = None) -> str:
    """Serialize Note to Markdown + YAML frontmatter, preserving unmanaged YAML keys in `base_text`."""
    if not base_text:
        return dump_note_markdown(note, root=None)
    m = FRONTMATTER.match(base_text)
    if not m:
        return dump_note_markdown(note, root=None)

    base_meta = _yaml(m.group(1))
    base_meta_claims = {c.id: c for c in _claims_from_meta(base_meta.get("claims"))}
    skip_claim_ids = {
        c.id
        for c in note.claims
        if c.id in base_meta_claims and base_meta_claims[c.id] == c
    }

    managed = _managed_frontmatter_fields(note)
    seen: set[str] = set()
    fm_lines = ["---"]
    raw_lines = m.group(1).splitlines()
    i = 0
    while i < len(raw_lines):
        line = raw_lines[i]
        km = re.match(r"^([A-Za-z0-9_-]+):(.*)$", line)
        if km:
            key = km.group(1)
            val_rest = km.group(2).strip()
            j = i + 1
            while j < len(raw_lines):
                nxt = raw_lines[j]
                if nxt[:1] in (" ", "\t") and nxt.strip():
                    j += 1
                elif not val_rest and re.match(r"^-(?:[ \t]+.*|$)", nxt):
                    j += 1
                else:
                    break
            if key in managed:
                seen.add(key)
                if managed[key] is not None:
                    fm_lines.append(managed[key])
                i = j
                continue
            fm_lines.extend(raw_lines[i:j])
            i = j
        else:
            fm_lines.append(line)
            i += 1

    for key, val in managed.items():
        if key not in seen and val is not None:
            fm_lines.append(val)
    fm_lines.append("---\n")
    return _append_body_and_extras(fm_lines, note, skip_claim_ids=skip_claim_ids)


def parse_note(path: Path, root: Path) -> Note:
    text = path.read_text(encoding="utf-8", errors="replace")
    rel = path.relative_to(root)
    st = path.stat()
    note = parse_note_content(
        text,
        path.stem,
        file_rel=rel.as_posix(),
        mtime=st.st_mtime,
        created=_stat_created_ts(st),
    )
    note.folder = rel.parent.as_posix() if rel.parent != Path(".") else ""
    return note


def load_vault(root: str | Path) -> Vault:
    root = Path(root).expanduser().resolve()
    notes: dict[str, Note] = {}
    for path in sorted(root.rglob("*.md")):
        if any(part.startswith(".") for part in path.relative_to(root).parts):
            continue
        note = parse_note(path, root)
        notes[note.id] = note
    return Vault(root, notes)


# ── Demo vault (id ชุดเดียวกับระบบเก่า) ─────────────────────────────────────────
# id: (title, type, conf, valence, half_life, status, [(target, relation, weight)], claim, body)
_DEMO = {
    "ent_lab_agent": ("Synthetic Test Subject Alpha", "entity", 0.95, 0.10, 90, "confirmed",
        [("con_cognitive_telemetry", "related", 0.90), ("con_synthetic_memory", "related", 0.85),
         ("plc_chamber_404", "occurs_at", 0.95), ("ent_operator", "related", 0.80)],
        "Subject Alpha demonstrates stable 4 Hz telemetry in simulated environment.",
        "Autonomous synthetic entity used for diagnostic evaluation in lab setting."),
    "ent_lab_agent__sensor": ("Alpha Sensor Array", "entity", 0.82, 0.00, 60, "confirmed",
        [("ent_lab_agent", "part_of", 0.95), ("prc_ping_telemetry", "used_by", 0.70)],
        "Sensor array samples telemetry at 4 Hz.", "Hardware sensor bundle attached to Subject Alpha."),
    "ent_operator": ("Lab Operator", "entity", 0.90, 0.30, 180, "confirmed",
        [("prc_handover_to_papa", "performs", 0.85), ("plc_chamber_404", "located_at", 0.60)],
        "Operator supervises every calibration run.", "Human operator responsible for lab sessions."),
    "con_cognitive_telemetry": ("Cognitive Telemetry", "concept", 0.85, 0.00, 120, "confirmed",
        [("con_synthetic_memory", "related", 0.55), ("prc_ping_telemetry", "measured_by", 0.90)],
        "Telemetry reflects internal cognitive load.", "Signals that describe internal agent state."),
    "con_novel_anomaly": ("Novel Anomaly", "concept", 0.60, -0.40, 30, "confirmed",
        [("evt_calibration_zero", "observed_in", 0.75), ("con_novel_anomaly_iso", "variant_of", 0.65)],
        "Anomaly appears only after calibration reset.", "Unexpected behaviour pattern under review."),
    "con_novel_anomaly_iso": ("Isolated Anomaly", "concept", 0.45, -0.30, 14, "confirmed",
        [("con_quarantine_barrier", "contained_by", 0.80)],
        "Isolated variant does not propagate.", "Contained variant of the novel anomaly."),
    "con_quarantine_barrier": ("Quarantine Barrier", "concept", 0.70, 0.00, 60, "confirmed",
        [("plc_chamber_404", "located_at", 0.70)],
        "Barrier blocks cross-session memory leaks.", "Isolation mechanism for unsafe states."),
    "con_synthetic_memory": ("Synthetic Memory", "concept", 0.75, 0.20, 90, "confirmed", [],
        "Synthetic memory consolidates during sleep cycles.", "Memory model used by synthetic agents."),
    "evt_calibration_zero": ("Calibration Zero", "event", 0.88, 0.05, 45, "confirmed",
        [("ent_lab_agent", "involves", 0.90), ("plc_chamber_404", "occurs_at", 0.85),
         ("ent_operator", "involves", 0.60)],
        "Baseline calibration completed without drift.", "First calibration run of Subject Alpha."),
    "plc_chamber_404": ("Chamber 404", "place", 0.99, 0.00, 365, "confirmed", [],
        "Chamber 404 is electromagnetically shielded.", "Isolated test chamber."),
    "prc_handover_to_papa": ("Handover to Papa", "procedure", 0.70, 0.15, 60, "confirmed",
        [("ent_lab_agent", "targets", 0.50)],
        "Handover requires two-step confirmation.", "Procedure to transfer custody of the agent."),
    "prc_ping_telemetry": ("Ping Telemetry", "procedure", 0.92, 0.00, 90, "confirmed",
        [("con_cognitive_telemetry", "produces", 0.85)],
        "Ping returns within 250 ms under normal load.", "Health-check procedure for telemetry."),
    "con_unreviewed_hint": ("Unreviewed Hint", "concept", 0.30, 0.00, 7, "staging",
        [("con_novel_anomaly", "maybe_related", 0.25), ("con_missing_sensor", "related", 0.40)],
        "Possible link between anomaly and sensor noise.", "Draft insight waiting for review."),
    "con_neural_adaptation": ("Neural Adaptation", "concept", 0.65, 0.10, 45, "candidate",
        [("con_cognitive_telemetry", "related", 0.75)],
        "Neural adaptation dampens repetitive sensor signals.", "Candidate hypothesis under active review."),
}


def demo_vault() -> Vault:
    now = time.time()
    notes: dict[str, Note] = {}
    extra_tags = {
        "ent_lab_agent__sensor": {"concept"},
        "prc_ping_telemetry": {"concept"},
        "evt_calibration_zero": {"procedure", "place"},
        "plc_chamber_404": {"entity"},
        "con_quarantine_barrier": {"place"},
    }
    for i, (nid, (title, typ, conf, val, hl, status, links, claim, body)) in enumerate(_DEMO.items()):
        group = STAGING if status in ("staging", "candidate") else TYPES[typ][0].lower()
        pinned = nid in ("ent_lab_agent", "plc_chamber_404")
        tags = {typ} | extra_tags.get(nid, set())
        note_mtime = now - i * 86400 * 3
        notes[nid] = Note(
            id=nid, title=title, body=body, tags=tags,
            links={t: Link(t, r, w) for t, r, w in links},
            folder=group, mtime=note_mtime, type=typ,
            confidence=conf, valence=val, half_life=hl,
            governance=status, commit=f"sleep_2026-10-{7 + i % 3:02d}_01",
            pinned=pinned,
            created=note_mtime - (10 + i * 2) * 86400,
            claims=[Claim("c1", claim, "active" if status not in ("staging", "candidate") else "pending",
                          conf, f"ep_{i + 1:08d}")],
            file=f"{group}/{nid}.md",
        )
    return Vault(None, notes)


# ── Synthetic vault สำหรับทดสอบ performance ───────────────────────────────────
import random as _random

_RELS = ["related", "part_of", "occurs_at", "involves", "used_by", "measured_by", "variant_of"]
_TAG_POOL = ["idea", "project", "reading", "dev", "ui", "habit", "research", "meta", "pkm", "lab"]


def synthetic_vault(n: int = 1000, seed: int = 42) -> Vault:
    rng = _random.Random(seed)
    types = list(PREFIX.items())
    now = time.time()
    notes: dict[str, Note] = {}
    ids: list[str] = []
    pool: list[str] = []                       # id ซ้ำตามจำนวนลิงก์ → hub ดึงลิงก์ได้มากกว่า
    num_episodes = max(6, n // 25)
    claim_statuses = ("active", "active", "active", "pending", "disputed")
    for i in range(n):
        pre, typ = rng.choice(types)
        nid = f"{pre}_{i:05d}"
        links: dict[str, Link] = {}
        if ids and rng.random() > 0.02:        # ~2% เป็น orphan
            for _ in range(rng.choice((1, 1, 2, 2, 3))):
                t = rng.choice(pool) if pool and rng.random() < 0.7 else rng.choice(ids)
                links.setdefault(t, Link(t, rng.choice(_RELS), round(rng.uniform(0.1, 1.0), 2)))
        staging = rng.random() < 0.03
        conf = round(rng.uniform(0.3, 1.0), 2)
        claims: list[Claim] = []
        if rng.random() < 0.65:
            for c_idx in range(1, rng.choice((2, 2, 3))):
                ep_id = f"ep_{rng.randint(1, num_episodes):08d}"
                c_stat = "pending" if staging else rng.choice(claim_statuses)
                c_conf = round(max(0.1, min(1.0, conf + rng.uniform(-0.15, 0.10))), 2)
                claims.append(Claim(f"c{c_idx}", f"Synthetic claim {c_idx} for {nid}", c_stat, c_conf, ep_id))
        note_mtime = now - i * 600
        notes[nid] = Note(
            id=nid, title=f"{typ.title()} {i}", body=f"Synthetic {typ} #{i}",
            tags=set(rng.sample(_TAG_POOL, rng.choice((1, 1, 2)))), links=links,
            folder=STAGING if staging else TYPES[typ][0].lower(), mtime=note_mtime, type=typ,
            confidence=conf, valence=round(rng.uniform(-0.5, 0.5), 2),
            half_life=rng.choice((14, 30, 60, 90, 180)),
            governance="staging" if staging else "confirmed", commit="bench",
            created=note_mtime - 7 * 86400,
            claims=claims,
            file=f"bench/{nid}.md",
        )
        ids.append(nid)
        pool.extend(links)
        pool.append(nid)
    return Vault(None, notes)


def _write_utf8_atomic(path: Path, text: str) -> None:
    """Atomically write UTF-8 text preserving exact LF/CRLF newlines without Windows crlf translation."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_p = path.with_name(f".{path.name}.tmp.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex[:6]}")
    try:
        tmp_p.write_bytes(text.encode("utf-8"))
        os.replace(tmp_p, path)
    except Exception:
        try:
            tmp_p.unlink(missing_ok=True)
        except OSError:
            pass
        raise


# ── Tolerant Ingestion Migration & Static Graph Exporters ────────────────────
def migrate_vault_frontmatter(vault: Vault, dry_run: bool = False) -> int:
    """Enrich plain Markdown files (e.g. from Obsidian) that lack YAML frontmatter with OKF metadata."""
    if vault.root is None:
        return 0
    migrated = 0
    for note in vault.notes.values():
        if not note.file:
            continue
        path = vault.root / note.file
        if not path.exists():
            continue
        raw = path.read_text(encoding="utf-8", errors="replace")
        if FRONTMATTER.match(raw):
            continue
        safe_title = (
            str(note.title)
            .replace("\\", "\\\\")
            .replace('"', '\\"')
            .replace("\r", " ")
            .replace("\n", " ")
        )
        fm = ["---", f"id: {note.id}", f'title: "{safe_title}"', f"type: {note.type}"]
        if note.tags:
            fm.append(f"tags: [{', '.join(_yaml_scalar_str(t) for t in sorted(note.tags))}]")
        fm.append("---\n")
        if not dry_run:
            _write_utf8_atomic(path, "\n".join(fm) + raw)
        migrated += 1
    return migrated


def _subgraph_nodes(
    vault: Vault,
    center_id: str | None = None,
    depth: int = 2,
    min_weight: float = 0.0,
) -> list[str]:
    if not vault.notes:
        return []
    if not center_id or center_id not in vault.notes:
        return sorted(vault.notes.keys())
    visited = {center_id}
    q = deque([(center_id, 0)])
    while q:
        cur, d = q.popleft()
        if d >= depth:
            continue
        for nb in vault.neighbors.get(cur, ()):
            if min_weight > 0.0 and vault.weight(cur, nb) < min_weight:
                continue
            if nb not in visited and nb in vault.notes:
                visited.add(nb)
                q.append((nb, d + 1))
    return sorted(visited)


def _mermaid_safe_id(nid: str) -> str:
    safe = re.sub(r"[^a-zA-Z0-9_]", "_", nid)
    return f"n_{safe}" if not safe or safe[0].isdigit() else safe


def export_mermaid(
    vault: Vault,
    center_id: str | None = None,
    depth: int = 2,
    min_weight: float = 0.0,
) -> str:
    """Export vault or local neighborhood subgraph as a Markdown document with a Mermaid.js diagram."""
    sub_nodes = _subgraph_nodes(vault, center_id, depth, min_weight=min_weight)
    sub_set = set(sub_nodes)
    scope = center_id if (center_id and center_id in vault.notes) else "full_vault"
    lines = [
        f"# Subgraph Export: {scope}",
        f"Nodes: {len(sub_nodes)} | Center: {scope}\n",
        "```mermaid",
        "graph LR",
    ]
    for n in sub_nodes:
        note = vault.notes.get(n)
        title = (note.title if note else n).replace('"', "'")
        glyph = TYPES.get(note.type if note else "note", TYPES["note"])[1]
        mid = _mermaid_safe_id(n)
        lines.append(f'    {mid}["{glyph} {title}"]')
    for s in sub_nodes:
        for t in sorted(vault.neighbors.get(s, ())):
            if t in sub_set and s < t:
                if min_weight > 0.0 and vault.weight(s, t) < min_weight:
                    continue
                link = vault.link(s, t)
                rel = link.relation if link else "related"
                wt = f"{link.weight:.2f}" if link else "1.00"
                lines.append(f'    {_mermaid_safe_id(s)} -- "[{rel} {wt}]" --> {_mermaid_safe_id(t)}')
    lines.append("```\n")
    lines.append("## Notes in Subgraph\n")
    for n in sub_nodes:
        note = vault.notes.get(n)
        if note:
            lines.append(f"- **{note.id}**: {note.title} (type: `{note.type}`, conf: `{note.confidence}`)")
    return "\n".join(lines) + "\n"


def _compute_export_positions(
    vault: Vault, sub_nodes: list[str], center_id: str | None = None, width: int = 960, height: int = 640
) -> dict[str, tuple[float, float]]:
    cx, cy = width / 2.0, height / 2.0
    if not sub_nodes:
        return {}
    if len(sub_nodes) == 1:
        return {sub_nodes[0]: (cx, cy)}
    pos: dict[str, tuple[float, float]] = {}
    anchor = center_id if (center_id and center_id in sub_nodes) else sub_nodes[0]
    pos[anchor] = (cx, cy)
    others = [n for n in sub_nodes if n != anchor]
    rx, ry = width * 0.36, height * 0.36
    for i, nid in enumerate(others):
        ang = 2.0 * math.pi * i / len(others) - math.pi / 2.0
        pos[nid] = (cx + rx * math.cos(ang), cy + ry * math.sin(ang))
    return pos


def export_svg(
    vault: Vault,
    positions: dict[str, tuple[float, float]] | None = None,
    center_id: str | None = None,
    depth: int = 2,
    width: int = 960,
    height: int = 640,
) -> str:
    """Export vault or subgraph as a standalone dark-themed SVG vector graphic."""
    sub_nodes = _subgraph_nodes(vault, center_id, depth)
    sub_set = set(sub_nodes)
    pos = _compute_export_positions(vault, sub_nodes, center_id, width, height)
    if positions:
        xs = [positions[n][0] for n in sub_nodes if n in positions]
        ys = [positions[n][1] for n in sub_nodes if n in positions]
        if len(xs) >= 2:
            min_x, max_x = min(xs), max(xs)
            min_y, max_y = min(ys), max(ys)
            span_x = max(max_x - min_x, 1e-3)
            span_y = max(max_y - min_y, 1e-3)
            pad_x, pad_y = 110.0, 70.0
            for n in sub_nodes:
                if n in positions:
                    px = pad_x + (positions[n][0] - min_x) / span_x * (width - 2 * pad_x)
                    py = pad_y + (positions[n][1] - min_y) / span_y * (height - 2 * pad_y)
                    pos[n] = (px, py)

    type_colors = {
        "entity": "#7CE0C3",
        "concept": "#8B9CFF",
        "event": "#E5C07B",
        "place": "#F07178",
        "procedure": "#C792EA",
        "claim": "#89DDFF",
        "source": "#F78C6C",
        "question": "#FFCB6B",
        "note": "#9BA3B8",
    }

    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}">',
        '  <rect width="100%" height="100%" fill="#0F1115"/>',
        '  <g id="edges">',
    ]
    badges = []
    for s in sub_nodes:
        for t in sorted(vault.neighbors.get(s, ())):
            if t in sub_set and s < t and s in pos and t in pos:
                x1, y1 = pos[s]
                x2, y2 = pos[t]
                link = vault.link(s, t)
                rel = html.escape(link.relation if link else "related")
                wt = f"{link.weight:.2f}" if link else "1.00"
                svg.append(
                    f'    <line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                    f'stroke="#2C3240" stroke-width="1.5"/>'
                )
                mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
                badges.append(
                    f'    <text x="{mx:.1f}" y="{my:.1f}" text-anchor="middle" font-family="monospace" font-size="11">'
                    f'<tspan fill="#3A4050" font-style="italic">[{rel} </tspan>'
                    f'<tspan fill="#8B9CFF" font-weight="bold">{wt}</tspan>'
                    f'<tspan fill="#3A4050" font-style="italic">]</tspan></text>'
                )
    svg.append("  </g>")
    svg.append('  <g id="edge-badges">')
    svg.extend(badges)
    svg.append("  </g>")
    svg.append('  <g id="nodes">')
    for n in sub_nodes:
        if n not in pos:
            continue
        x, y = pos[n]
        note = vault.notes.get(n)
        col = type_colors.get(note.type if note else "note", "#8B9CFF")
        title = html.escape(note.title if note else n)
        glyph = TYPES.get(note.type if note else "note", TYPES["note"])[1]
        is_center = n == center_id
        r = 7 if is_center else 5
        svg.append(f'    <circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{col}" stroke="#0F1115" stroke-width="2"/>')
        svg.append(
            f'    <text x="{x + 10:.1f}" y="{y + 4:.1f}" fill="#E6E8EE" font-family="monospace" '
            f'font-size="12" font-weight="{"bold" if is_center else "normal"}">{glyph} {title}</text>'
        )
    svg.append("  </g>")
    svg.append("</svg>\n")
    return "\n".join(svg)


def export_html(
    vault: Vault,
    positions: dict[str, tuple[float, float]] | None = None,
    center_id: str | None = None,
    depth: int = 2,
) -> str:
    """Export vault or subgraph as a zero-dependency standalone interactive 2D Canvas HTML viewer."""
    sub_nodes = _subgraph_nodes(vault, center_id, depth)
    sub_set = set(sub_nodes)
    pos = _compute_export_positions(vault, sub_nodes, center_id, 960, 640)
    if positions:
        for n in sub_nodes:
            if n in positions:
                pos[n] = (float(positions[n][0]) * 18.0 + 480.0, float(positions[n][1]) * 18.0 + 320.0)

    nodes_data = []
    for n in sub_nodes:
        note = vault.notes.get(n)
        if not note:
            continue
        x, y = pos.get(n, (480.0, 320.0))
        nodes_data.append({
            "id": note.id,
            "title": note.title,
            "type": note.type,
            "glyph": TYPES.get(note.type, TYPES["note"])[1],
            "confidence": note.confidence,
            "effective_confidence": round(note.effective_confidence() or 0.0, 2) if note.confidence is not None else None,
            "governance": note.governance or "confirmed",
            "tags": sorted(note.tags),
            "claims": [{"id": c.id, "text": c.text, "status": c.status} for c in note.claims],
            "body": note.body[:600],
            "x": round(x, 1),
            "y": round(y, 1),
        })

    edges_data = []
    for s in sub_nodes:
        for t in sorted(vault.neighbors.get(s, ())):
            if t in sub_set and s < t:
                link = vault.link(s, t)
                edges_data.append({
                    "source": s,
                    "target": t,
                    "relation": link.relation if link else "related",
                    "weight": round(link.weight if link else 1.0, 2),
                })

    payload = json.dumps(
        {"nodes": nodes_data, "edges": edges_data, "center": center_id},
        ensure_ascii=False,
    ).replace("</", "<\\/")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>Schemarin Interactive Graph — {html.escape(center_id or "Vault")}</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ background: #0F1115; color: #E6E8EE; font-family: ui-monospace, SFMono-Regular, Consolas, monospace; display: flex; height: 100vh; overflow: hidden; }}
  #sidebar {{ width: 340px; background: #161921; border-right: 1px solid #252A35; padding: 16px; display: flex; flex-direction: column; gap: 12px; overflow-y: auto; }}
  #brand {{ color: #7CE0C3; font-weight: bold; font-size: 16px; letter-spacing: 0.5px; }}
  #search {{ background: #0F1115; border: 1px solid #252A35; color: #E6E8EE; padding: 8px 10px; border-radius: 6px; font-family: inherit; }}
  #search:focus {{ outline: none; border-color: #7CE0C3; }}
  .meta-label {{ color: #7A8194; font-size: 12px; text-transform: uppercase; margin-top: 8px; }}
  #detail-title {{ color: #7CE0C3; font-size: 15px; font-weight: bold; }}
  #detail-body {{ color: #E6E8EE; font-size: 12px; white-space: pre-wrap; line-height: 1.5; background: #0F1115; padding: 10px; border-radius: 6px; border: 1px solid #252A35; }}
  .tag {{ display: inline-block; color: #8B9CFF; margin-right: 6px; font-size: 12px; }}
  #canvas-wrap {{ flex: 1; position: relative; }}
  canvas {{ width: 100%; height: 100%; display: block; cursor: grab; }}
  canvas:active {{ cursor: grabbing; }}
</style>
</head>
<body>
<div id="sidebar">
  <div id="brand">◆ Schemarin 2D Graph</div>
  <input id="search" placeholder="⌕ Filter nodes..."/>
  <div class="meta-label">Selected Note</div>
  <div id="detail-title">Click a node to inspect</div>
  <div id="detail-meta" style="font-size:12px;color:#7A8194;"></div>
  <div id="detail-tags"></div>
  <div class="meta-label">Preview</div>
  <div id="detail-body">Select any node on the canvas to view its Markdown content and epistemic metadata.</div>
</div>
<div id="canvas-wrap"><canvas id="graph"></canvas></div>
<script>
const DATA = {payload};
const canvas = document.getElementById('graph');
const ctx = canvas.getContext('2d');
let camX = 0, camY = 0, zoom = 1.0, dragging = false, lastX = 0, lastY = 0, selected = DATA.center, query = '';
const nodeMap = Object.fromEntries(DATA.nodes.map(n => [n.id, n]));
function resize() {{ canvas.width = canvas.clientWidth; canvas.height = canvas.clientHeight; draw(); }}
window.addEventListener('resize', resize);
function selectNode(n) {{
  if (!n) return;
  selected = n.id;
  document.getElementById('detail-title').textContent = n.glyph + ' ' + n.title;
  document.getElementById('detail-meta').textContent = `ID: ${{n.id}} · Type: ${{n.type}} · Conf: ${{n.confidence ?? '—'}}`;
  const tagsEl = document.getElementById('detail-tags');
  tagsEl.replaceChildren(...n.tags.map(t => {{
    const sp = document.createElement('span');
    sp.className = 'tag';
    sp.textContent = `#${{t}}`;
    return sp;
  }}));
  document.getElementById('detail-body').textContent = n.body || '(empty)';
  draw();
}}
function draw() {{
  ctx.fillStyle = '#0F1115'; ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.save();
  ctx.translate(canvas.width / 2 + camX, canvas.height / 2 + camY);
  ctx.scale(zoom, zoom);
  ctx.translate(-480, -320);
  ctx.font = '11px monospace';
  for (const e of DATA.edges) {{
    const a = nodeMap[e.source], b = nodeMap[e.target];
    if (!a || !b) continue;
    ctx.strokeStyle = (selected === a.id || selected === b.id) ? '#7CE0C3' : '#2C3240';
    ctx.lineWidth = (selected === a.id || selected === b.id) ? 2 : 1.2;
    ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
    const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
    ctx.fillStyle = '#3A4050'; ctx.fillText(`[${{e.relation}} `, mx - 24, my - 4);
    ctx.fillStyle = '#8B9CFF'; ctx.fillText(`${{e.weight.toFixed(2)}}]`, mx + 18, my - 4);
  }}
  for (const n of DATA.nodes) {{
    const match = !query || n.id.toLowerCase().includes(query) || n.title.toLowerCase().includes(query);
    ctx.fillStyle = n.id === selected ? '#7CE0C3' : (match ? '#8B9CFF' : '#3A4050');
    ctx.beginPath(); ctx.arc(n.x, n.y, n.id === selected ? 7 : 5, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = match ? '#E6E8EE' : '#3A4050';
    ctx.fillText(`${{n.glyph}} ${{n.title}}`, n.x + 10, n.y + 4);
  }}
  ctx.restore();
}}
canvas.addEventListener('mousedown', e => {{
  const rect = canvas.getBoundingClientRect();
  const wx = (e.clientX - rect.left - canvas.width / 2 - camX) / zoom + 480;
  const wy = (e.clientY - rect.top - canvas.height / 2 - camY) / zoom + 320;
  const hit = DATA.nodes.find(n => Math.hypot(n.x - wx, n.y - wy) < 14);
  if (hit) {{ selectNode(hit); }} else {{ dragging = true; lastX = e.clientX; lastY = e.clientY; }}
}});
window.addEventListener('mousemove', e => {{ if (dragging) {{ camX += e.clientX - lastX; camY += e.clientY - lastY; lastX = e.clientX; lastY = e.clientY; draw(); }} }});
window.addEventListener('mouseup', () => dragging = false);
canvas.addEventListener('wheel', e => {{ e.preventDefault(); zoom = Math.min(4, Math.max(0.25, zoom * (e.deltaY < 0 ? 1.12 : 0.9))); draw(); }});
document.getElementById('search').addEventListener('input', e => {{ query = e.target.value.toLowerCase(); draw(); }});
resize();
if (selected && nodeMap[selected]) selectNode(nodeMap[selected]);
</script>
</body>
</html>
"""


def export_json(vault: Vault, center_id: str | None = None, depth: int = 2, indent: int = 2) -> str:
    """Export vault or local neighborhood subgraph as structured JSON."""
    sub_nodes = _subgraph_nodes(vault, center_id, depth)
    sub_set = set(sub_nodes)
    nodes_data = []
    for n in sub_nodes:
        note = vault.notes.get(n)
        if not note:
            continue
        nodes_data.append({
            "id": note.id,
            "title": note.title,
            "type": note.type,
            "confidence": note.confidence,
            "effective_confidence": round(note.effective_confidence() or 0.0, 2) if note.confidence is not None else None,
            "governance": note.governance or "confirmed",
            "tags": sorted(note.tags),
            "claims": [{"id": c.id, "text": c.text, "status": c.status} for c in note.claims],
            "body": note.body,
        })
    edges_data = []
    for s in sub_nodes:
        for t in sorted(vault.neighbors.get(s, ())):
            if t in sub_set and s < t:
                link = vault.link(s, t)
                edges_data.append({
                    "source": s,
                    "target": t,
                    "relation": link.relation if link else "related",
                    "weight": round(link.weight if link else 1.0, 2),
                })
    data = {
        "center": center_id,
        "nodes": nodes_data,
        "edges": edges_data,
    }
    return json.dumps(data, indent=indent, ensure_ascii=False)


def export_dot(vault: Vault, center_id: str | None = None, depth: int = 2) -> str:
    """Export vault or local neighborhood subgraph as a Graphviz DOT script."""
    sub_nodes = _subgraph_nodes(vault, center_id, depth)
    sub_set = set(sub_nodes)
    lines = [
        "digraph Schemarin {",
        '    graph [bgcolor="#0F1115", fontname="monospace"];',
        '    node [shape=box, style="rounded,filled", fillcolor="#161921", fontcolor="#E6E8EE", color="#7CE0C3", fontname="monospace"];',
        '    edge [color="#8B9CFF", fontcolor="#7A8194", fontname="monospace", fontsize=10];',
    ]
    def _dot_esc(val: str) -> str:
        return str(val).replace("\\", "\\\\").replace('"', '\\"').replace("\r", " ").replace("\n", "\\n")

    for n in sub_nodes:
        note = vault.notes.get(n)
        title = _dot_esc(note.title if note else n)
        glyph = TYPES.get(note.type if note else "note", TYPES["note"])[1]
        mid = _mermaid_safe_id(n)
        lines.append(f'    {mid} [label="{glyph} {title}"];')
    for s in sub_nodes:
        for t in sorted(vault.neighbors.get(s, ())):
            if t in sub_set and s < t:
                link = vault.link(s, t)
                rel = _dot_esc(link.relation if link else "related")
                wt = f"{link.weight:.2f}" if link else "1.00"
                lines.append(f'    {_mermaid_safe_id(s)} -> {_mermaid_safe_id(t)} [label="{rel} ({wt})"];')
    lines.append("}\n")
    return "\n".join(lines)


# ==============================================================================
# Vault Profiles Registry & Interactive Guide Vault / Templates
# ==============================================================================

DEFAULT_VAULTS_PATH = Path.home() / ".schemarin" / "vaults.json"
DEFAULT_GUIDE_VAULT_DIR = Path.home() / ".schemarin" / "guide_vault"
DEFAULT_DIARY_VAULT_DIR = Path.home() / ".schemarin" / "diary_vault"
BUILT_IN_SANDBOX_IDS: frozenset[str] = frozenset({"guide", "diary"})

try:
    from schemarin.templates import VAULT_TEMPLATES, build_template_files
except ImportError:
    from templates import VAULT_TEMPLATES, build_template_files


def _get_vaults_path(vaults_path: str | Path | None = None) -> Path:
    if vaults_path is not None:
        return Path(vaults_path).expanduser().resolve()
    env_p = os.environ.get("SCHEMARIN_VAULTS_PATH")
    if env_p:
        return Path(env_p).expanduser().resolve()
    return DEFAULT_VAULTS_PATH


def _get_guide_vault_dir(vaults_path: str | Path | None = None) -> Path:
    env_g = os.environ.get("SCHEMARIN_GUIDE_VAULT_PATH")
    if env_g:
        return Path(env_g).expanduser().resolve()
    if vaults_path is not None or os.environ.get("SCHEMARIN_VAULTS_PATH"):
        return _get_vaults_path(vaults_path).parent / "guide_vault"
    return DEFAULT_GUIDE_VAULT_DIR


def _get_diary_vault_dir(vaults_path: str | Path | None = None) -> Path:
    env_d = os.environ.get("SCHEMARIN_DIARY_VAULT_PATH")
    if env_d:
        return Path(env_d).expanduser().resolve()
    if vaults_path is not None or os.environ.get("SCHEMARIN_VAULTS_PATH"):
        return _get_vaults_path(vaults_path).parent / "diary_vault"
    return DEFAULT_DIARY_VAULT_DIR


def slugify_vault_id(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return slug or "vault"


@dataclass
class VaultProfile:
    """Named vault profile persisted in ~/.schemarin/vaults.json."""

    id: str
    name: str
    path: str
    template: str = "guide"
    is_guide: bool = False
    created_at: str = ""

    @property
    def is_sandbox(self) -> bool:
        return bool(self.is_guide or self.id in BUILT_IN_SANDBOX_IDS)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "path": self.path,
            "template": self.template,
            "is_guide": self.is_guide,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, vid: str, data: dict[str, Any]) -> "VaultProfile":
        default_tmpl = "guide" if data.get("is_guide") or vid == "guide" else ("diary" if vid == "diary" else "starter")
        return cls(
            id=str(data.get("id") or vid),
            name=str(data.get("name") or vid),
            path=str(data.get("path") or ""),
            template=str(data.get("template") or default_tmpl),
            is_guide=bool(data.get("is_guide", vid == "guide")),
            created_at=str(data.get("created_at") or ""),
        )


def create_vault_from_template(target_dir: str | Path, template: str = "guide") -> Vault:
    """Provision a vault directory using 'guide', 'diary', 'starter', or 'empty' template."""
    root = Path(target_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    (root / STAGING).mkdir(parents=True, exist_ok=True)
    (root / ".schemarin").mkdir(parents=True, exist_ok=True)

    tmpl = (template or "empty").strip().lower()
    now_ts = time.time()
    today = date.today()
    for idx, tf in enumerate(build_template_files(tmpl)):
        fpath = root / tf.rel_path
        _write_utf8_atomic(fpath, tf.content.lstrip("\n"))
        target_day = today - timedelta(days=tf.mtime_days_ago)
        day_start = datetime(target_day.year, target_day.month, target_day.day, 0, 0, 0).timestamp()
        noon_ts = datetime(target_day.year, target_day.month, target_day.day, 12, 0, 0).timestamp()
        ts = max(day_start, min(now_ts, noon_ts) - idx * 0.01)
        try:
            os.utime(fpath, (ts, ts))
        except OSError:
            pass

    return load_vault(root)


def ensure_sandbox_vault(
    sandbox_id: str,
    sandbox_dir: str | Path | None = None,
    vaults_path: str | Path | None = None,
) -> Path:
    """Ensure a built-in sandbox directory ('guide' or 'diary') exists with its template notes."""
    sid = "diary" if sandbox_id == "diary" else "guide"
    if sandbox_dir:
        sdir = Path(sandbox_dir).expanduser().resolve()
    elif sid == "diary":
        sdir = _get_diary_vault_dir(vaults_path)
    else:
        sdir = _get_guide_vault_dir(vaults_path)
    if not sdir.exists() or not any(sdir.rglob("*.md")):
        create_vault_from_template(sdir, sid)
    return sdir


def reset_sandbox_vault(
    sandbox_id: str,
    sandbox_dir: str | Path | None = None,
    vaults_path: str | Path | None = None,
) -> Vault:
    """Reset a built-in sandbox ('guide' or 'diary') cleanly back to its initial 15-note template."""
    sid = "diary" if sandbox_id == "diary" else "guide"
    if sandbox_dir:
        sdir = Path(sandbox_dir).expanduser().resolve()
    elif sid == "diary":
        sdir = _get_diary_vault_dir(vaults_path)
    else:
        sdir = _get_guide_vault_dir(vaults_path)
    if sdir.exists():
        for child in list(sdir.iterdir()):
            try:
                if child.is_dir():
                    shutil.rmtree(child, ignore_errors=True)
                else:
                    child.unlink(missing_ok=True)
            except OSError:
                pass
    return create_vault_from_template(sdir, sid)


def ensure_guide_vault(
    guide_dir: str | Path | None = None,
    vaults_path: str | Path | None = None,
) -> Path:
    """Ensure the built-in Guide Vault sandbox directory exists with tutorial notes."""
    return ensure_sandbox_vault("guide", sandbox_dir=guide_dir, vaults_path=vaults_path)


def reset_guide_vault(
    guide_dir: str | Path | None = None,
    vaults_path: str | Path | None = None,
) -> Vault:
    """Reset the built-in Guide Vault sandbox cleanly back to its initial tutorial state."""
    return reset_sandbox_vault("guide", sandbox_dir=guide_dir, vaults_path=vaults_path)


def ensure_diary_vault(
    diary_dir: str | Path | None = None,
    vaults_path: str | Path | None = None,
) -> Path:
    """Ensure the built-in Holiday Diary Sandbox directory exists with seasonal sample notes."""
    return ensure_sandbox_vault("diary", sandbox_dir=diary_dir, vaults_path=vaults_path)


def reset_diary_vault(
    diary_dir: str | Path | None = None,
    vaults_path: str | Path | None = None,
) -> Vault:
    """Reset the built-in Holiday Diary Sandbox cleanly back to its initial seasonal state."""
    return reset_sandbox_vault("diary", sandbox_dir=diary_dir, vaults_path=vaults_path)


def load_vault_profiles_store(
    vaults_path: str | Path | None = None,
) -> tuple[str, dict[str, VaultProfile]]:
    """Load `(active_vault_id, vaults_dict)` from ~/.schemarin/vaults.json, guaranteeing built-in sandboxes."""
    path = _get_vaults_path(vaults_path)
    guide_dir = _get_guide_vault_dir(vaults_path)
    diary_dir = _get_diary_vault_dir(vaults_path)
    active = "guide"
    vaults: dict[str, VaultProfile] = {}

    if path.exists() and path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                active = str(raw.get("active_vault") or "guide")
                raw_vaults = raw.get("vaults") or {}
                if isinstance(raw_vaults, dict):
                    for vid, vdata in raw_vaults.items():
                        if isinstance(vdata, dict):
                            vaults[str(vid)] = VaultProfile.from_dict(str(vid), vdata)
        except Exception:
            vaults = {}
            active = "guide"

    ordered: dict[str, VaultProfile] = {}
    if "guide" in vaults:
        vaults["guide"].is_guide = True
        if not vaults["guide"].path:
            vaults["guide"].path = str(guide_dir)
        ordered["guide"] = vaults["guide"]
    else:
        ordered["guide"] = VaultProfile(
            id="guide",
            name="Schemarin Guide (Sandbox)",
            path=str(guide_dir),
            template="guide",
            is_guide=True,
            created_at=time.strftime("%Y-%m-%d %H:%M:%S"),
        )

    if "diary" in vaults:
        if not vaults["diary"].path:
            vaults["diary"].path = str(diary_dir)
        if not vaults["diary"].template:
            vaults["diary"].template = "diary"
        ordered["diary"] = vaults["diary"]
    else:
        ordered["diary"] = VaultProfile(
            id="diary",
            name="Holiday Diary (Sandbox)",
            path=str(diary_dir),
            template="diary",
            is_guide=False,
            created_at=time.strftime("%Y-%m-%d %H:%M:%S"),
        )

    for vid, prof in vaults.items():
        if vid not in ordered:
            ordered[vid] = prof
    vaults = ordered

    if active not in vaults:
        active = "guide"
    return active, vaults


def save_vault_profiles_store(
    active_vault: str,
    vaults: dict[str, VaultProfile],
    vaults_path: str | Path | None = None,
) -> Path:
    """Persist vault profiles cleanly to ~/.schemarin/vaults.json."""
    path = _get_vaults_path(vaults_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "active_vault": active_vault if active_vault in vaults else "guide",
        "vaults": {vid: prof.to_dict() for vid, prof in vaults.items()},
    }
    _write_utf8_atomic(path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    return path


def upsert_vault_profile(
    profile: VaultProfile,
    activate: bool = True,
    vaults_path: str | Path | None = None,
) -> Path:
    active, vaults = load_vault_profiles_store(vaults_path)
    if not profile.created_at:
        profile.created_at = time.strftime("%Y-%m-%d %H:%M:%S")
    vaults[profile.id] = profile
    if activate:
        active = profile.id
    return save_vault_profiles_store(active, vaults, vaults_path)


def set_active_vault_profile(
    profile_id: str,
    vaults_path: str | Path | None = None,
) -> Path:
    _, vaults = load_vault_profiles_store(vaults_path)
    active = profile_id if profile_id in vaults else "guide"
    return save_vault_profiles_store(active, vaults, vaults_path)


def delete_vault_profile(
    profile_id: str,
    vaults_path: str | Path | None = None,
) -> bool:
    """Remove a non-sandbox vault profile from registry (keeps disk files intact)."""
    active, vaults = load_vault_profiles_store(vaults_path)
    prof = vaults.get(profile_id)
    if prof is None or profile_id in BUILT_IN_SANDBOX_IDS or prof.is_sandbox:
        return False
    vaults.pop(profile_id, None)
    if active == profile_id:
        active = "guide"
    save_vault_profiles_store(active, vaults, vaults_path)
    return True


