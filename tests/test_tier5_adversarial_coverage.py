"""Tier 5 White-Box Adversarial Coverage Hardening Test Suite.

Adversarially stress-tests:
1. Export Formats & Graph Traversal Edge Cases (DOT, Mermaid, SVG, HTML, JSON, empty vaults, isolated nodes, non-existent center, escaping)
2. Migration & Tolerant Frontmatter Ingestion (CRLF line endings, dry-run idempotency, H1 titles, hashtags, path remapping)
3. SQLite FTS5 Full-Text Search & Snippet Escaping (malformed operators, SQL injection, unicode, short query fallback, field filtering)
4. Epistemic Decay Math & Epistemic Conflict Detection (half-life boundaries, future mtime, all 4 conflict types, range validation)
5. Model Parsing & Helper Methods (YAML fallback without PyYAML, _num, _weight, dump roundtrip, synthetic vault, update_note)
6. CLI Subcommand Hardening & Aliases (check/lint aliases, export-graph alias, strict doctor, file output, subgraph CLI flags, TUI routing)
"""

from __future__ import annotations

import io
import json
import math
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time
from typing import Any
import unittest.mock

import pytest

# Ensure repo root is in sys.path
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import schemarin.cli as cli
import schemarin.model as model
from schemarin.model import (
    Claim,
    Link,
    Note,
    SearchHit,
    Vault,
    _compute_export_positions,
    _mermaid_safe_id,
    _num,
    _parse_parens,
    _subgraph_nodes,
    _tags,
    _weight,
    _yaml,
    demo_vault,
    dump_note_markdown,
    export_dot,
    export_html,
    export_json,
    export_mermaid,
    export_svg,
    load_vault,
    migrate_vault_frontmatter,
    parse_note_content,
    synthetic_vault,
)


def run_cli_in_process(args: list[str], input_str: str = "") -> tuple[int, str, str]:
    """Execute schemarin.cli.main in-process with captured stdio and exit code."""
    stdout_buf = io.StringIO()
    stderr_buf = io.StringIO()
    stdin_buf = io.StringIO(input_str)

    exit_code = 0
    orig_stdout, orig_stderr, orig_stdin = sys.stdout, sys.stderr, sys.stdin
    orig_argv = sys.argv
    try:
        sys.stdout = stdout_buf
        sys.stderr = stderr_buf
        sys.stdin = stdin_buf
        sys.argv = ["schemarin"] + args

        try:
            res = cli.main(args)
            if isinstance(res, int):
                exit_code = res
        except TypeError:
            res = cli.main()
            if isinstance(res, int):
                exit_code = res
        except SystemExit as exc:
            exit_code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    finally:
        sys.stdout = orig_stdout
        sys.stderr = orig_stderr
        sys.stdin = orig_stdin
        sys.argv = orig_argv

    return exit_code, stdout_buf.getvalue(), stderr_buf.getvalue()


# ==============================================================================
# 1. Export Formats & Graph Traversal Edge Cases
# ==============================================================================


class TestExportAdversarialAndBoundaries:
    """Stress-test export_dot, export_mermaid, export_svg, export_html, export_json."""

    @pytest.fixture
    def empty_vault(self) -> Vault:
        return Vault(None, {})

    @pytest.fixture
    def single_node_vault(self) -> Vault:
        n = Note(id="iso_node", title='Isolated "Special" & <Node>', type="concept")
        return Vault(None, {"iso_node": n})

    @pytest.fixture
    def interconnected_vault(self) -> Vault:
        n1 = Note(
            id="node_a",
            title='Alpha "Note" & <Tag>',
            type="concept",
            links={"node_b": Link("node_b", "causes", 0.85), "node_c": Link("node_c", "related", 0.5)},
        )
        n2 = Note(
            id="node_b",
            title="Beta Note",
            type="procedure",
            links={"node_a": Link("node_a", "causes", 0.85)},
        )
        n3 = Note(
            id="node_c",
            title="Gamma Note",
            type="claim",
            links={"node_a": Link("node_a", "related", 0.5)},
        )
        return Vault(None, {"node_a": n1, "node_b": n2, "node_c": n3})

    def test_export_dot_full_vault(self, interconnected_vault):
        dot = export_dot(interconnected_vault)
        assert dot.startswith("digraph Schemarin {")
        assert "node_a" in dot
        assert "node_b" in dot
        assert "node_c" in dot
        assert '->' in dot
        assert dot.strip().endswith("}")

    def test_export_dot_subgraph_center_and_depth(self, interconnected_vault):
        dot_d1 = export_dot(interconnected_vault, center_id="node_b", depth=1)
        assert "node_b" in dot_d1
        assert "node_a" in dot_d1
        # node_c is distance 2 from node_b, so depth=1 should exclude node_c
        assert "node_c" not in dot_d1

    def test_export_dot_nonexistent_center(self, interconnected_vault):
        # Center ID not in vault should gracefully fall back to full vault without raising KeyError
        dot = export_dot(interconnected_vault, center_id="nonexistent_xyz")
        assert "node_a" in dot
        assert "node_b" in dot
        assert "node_c" in dot

    def test_export_dot_empty_vault(self, empty_vault):
        dot = export_dot(empty_vault)
        assert "digraph Schemarin {" in dot
        assert dot.strip().endswith("}")

    def test_export_dot_title_escaping(self):
        n = Note(id="n_quote", title='He said "Hello" & \\ escaped', type="note")
        v = Vault(None, {"n_quote": n})
        dot = export_dot(v)
        # Double quotes in title should be escaped with backslash
        assert '\\"Hello\\"' in dot

    def test_export_mermaid_empty_vault(self, empty_vault):
        mmd = export_mermaid(empty_vault)
        assert "```mermaid" in mmd
        assert "graph LR" in mmd
        assert "Nodes: 0" in mmd

    def test_export_mermaid_subgraph_and_titles(self, interconnected_vault):
        mmd = export_mermaid(interconnected_vault, center_id="node_a", depth=1)
        assert "node_a" in mmd
        assert "node_b" in mmd
        assert "node_c" in mmd
        assert '["' in mmd
        assert '-- "[causes 0.85]" -->' in mmd

    def test_export_mermaid_safe_id_edge_cases(self):
        # Numeric leading ID, hyphens, spaces, Unicode Thai characters
        assert _mermaid_safe_id("123node").startswith("n_123node")
        assert _mermaid_safe_id("node-with-dash") == "node_with_dash"
        assert _mermaid_safe_id("node with space") == "node_with_space"
        assert _mermaid_safe_id("") == "n_"
        # Non-ASCII characters replaced with underscores
        thai_safe = _mermaid_safe_id("บันทึก")
        assert thai_safe == "______"

    def test_export_svg_empty_vault(self, empty_vault):
        svg = export_svg(empty_vault)
        assert '<svg xmlns="http://www.w3.org/2000/svg"' in svg
        assert "</svg>" in svg

    def test_export_svg_single_node(self, single_node_vault):
        svg = export_svg(single_node_vault)
        assert "<circle" in svg
        # Title is XML-escaped and rendered with glyph
        assert "Isolated &quot;Special&quot; &amp; &lt;Node&gt;" in svg

    def test_export_svg_custom_positions_and_dimensions(self, interconnected_vault):
        custom_pos = {"node_a": (10.0, 20.0), "node_b": (100.0, 200.0), "node_c": (50.0, 75.0)}
        svg = export_svg(interconnected_vault, positions=custom_pos, width=1920, height=1080)
        assert 'viewBox="0 0 1920 1080"' in svg
        assert 'width="1920"' in svg
        assert "<line" in svg

    def test_export_svg_zero_span_positions(self):
        # All positions identical (zero span) to test division by zero guard
        v = Vault(None, {
            "n1": Note(id="n1", title="N1"),
            "n2": Note(id="n2", title="N2"),
        })
        identical_pos = {"n1": (50.0, 50.0), "n2": (50.0, 50.0)}
        # Must not raise ZeroDivisionError
        svg = export_svg(v, positions=identical_pos)
        assert "<svg" in svg

    def test_export_html_empty_vault(self, empty_vault):
        html_out = export_html(empty_vault)
        assert "<!DOCTYPE html>" in html_out
        assert "const DATA = " in html_out
        assert '"nodes": []' in html_out

    def test_export_html_script_and_special_character_safety(self):
        # Verify note containing quotes and special chars parses cleanly
        n = Note(
            id="xss_note",
            title='Note with "Quotes" & <Tags>',
            body="Normal body with `code` and markdown.",
            confidence=0.85,
        )
        v = Vault(None, {"xss_note": n})
        html_out = export_html(v)
        assert "<!DOCTYPE html>" in html_out
        # Extract embedded DATA payload
        m = re.search(r"const DATA = (\{.*?\});\nconst canvas", html_out, re.DOTALL)
        assert m is not None, "DATA JSON payload should be extractable"
        payload = json.loads(m.group(1))
        assert len(payload["nodes"]) == 1
        assert payload["nodes"][0]["id"] == "xss_note"

    def test_export_json_empty_and_subgraph(self, empty_vault, interconnected_vault):
        # Empty vault JSON export
        empty_json = export_json(empty_vault)
        data_empty = json.loads(empty_json)
        assert data_empty["nodes"] == []
        assert data_empty["edges"] == []

        # Subgraph JSON export with depth=1
        sub_json = export_json(interconnected_vault, center_id="node_b", depth=1)
        data_sub = json.loads(sub_json)
        node_ids = {n["id"] for n in data_sub["nodes"]}
        assert "node_b" in node_ids
        assert "node_a" in node_ids
        assert "node_c" not in node_ids
        assert data_sub["center"] == "node_b"


# ==============================================================================
# 2. Migration & Tolerant Frontmatter Ingestion
# ==============================================================================


class TestMigrationAndIngestionAdversarial:
    """Stress-test migrate_vault_frontmatter and tolerant ingestion edge cases."""

    def test_migrate_vault_root_none(self):
        v = demo_vault()
        v.root = None
        count = migrate_vault_frontmatter(v)
        assert count == 0

    def test_migrate_plain_markdown_crlf_and_lf(self, tmp_path):
        # Windows CRLF line endings
        crlf_note = tmp_path / "crlf_note.md"
        crlf_note.write_bytes(b"# Windows CRLF Note\r\n\r\nBody with [[other_note]].\r\n")

        # Unix LF line endings
        lf_note = tmp_path / "lf_note.md"
        lf_note.write_bytes(b"# Unix LF Note\n\nBody with #tag1.\n")

        # Existing note with frontmatter
        fm_note = tmp_path / "fm_note.md"
        fm_note.write_text("---\nid: fm_note\ntitle: Already Has FM\n---\n# Already FM\n", encoding="utf-8")

        vault = load_vault(tmp_path)
        assert len(vault.notes) == 3

        # Run migration
        migrated = migrate_vault_frontmatter(vault, dry_run=False)
        assert migrated == 2

        # Verify CRLF note now has frontmatter
        crlf_text = crlf_note.read_text(encoding="utf-8")
        assert crlf_text.startswith("---\n")
        assert "id: crlf_note" in crlf_text
        assert 'title: "Windows CRLF Note"' in crlf_text

        # Verify LF note now has frontmatter
        lf_text = lf_note.read_text(encoding="utf-8")
        assert lf_text.startswith("---\n")
        assert "id: lf_note" in lf_text

        # Re-running migration must be idempotent (0 candidates)
        re_migrated = migrate_vault_frontmatter(vault, dry_run=False)
        assert re_migrated == 0

    def test_migrate_dry_run_preserves_disk_bytes(self, tmp_path):
        plain_note = tmp_path / "plain_note.md"
        raw_bytes = b"# Header Title\n\nSome plain content.\n"
        plain_note.write_bytes(raw_bytes)

        vault = load_vault(tmp_path)
        migrated = migrate_vault_frontmatter(vault, dry_run=True)
        assert migrated == 1

        # File on disk must remain unchanged
        assert plain_note.read_bytes() == raw_bytes

    def test_tolerant_ingestion_path_resolution(self, tmp_path):
        sub = tmp_path / "subfolder"
        sub.mkdir()
        (sub / "nested_target.md").write_text(
            "---\nid: nested_target\ntitle: Nested Target\n---\nTarget note\n", encoding="utf-8"
        )
        # Note with folder-qualified wikilink [[subfolder/nested_target]] and Windows backslash [[subfolder\nested_target]]
        (tmp_path / "source_note.md").write_text(
            "---\nid: source_note\ntitle: Source Note\n---\nLink [[subfolder/nested_target]] and [[subfolder\\nested_target]]\n",
            encoding="utf-8",
        )

        vault = load_vault(tmp_path)
        assert "source_note" in vault.notes
        assert "nested_target" in vault.notes
        # Both folder-qualified wikilinks must resolve to nested_target
        assert "nested_target" in vault.notes["source_note"].links
        assert ("nested_target", "source_note") in vault.edges or ("source_note", "nested_target") in vault.edges


# ==============================================================================
# 3. SQLite FTS5 Full-Text Search & Snippet Escaping
# ==============================================================================


class TestFTS5SearchAdversarialAndEscaping:
    """Stress-test SQLite FTS5 search with adversarial queries, operators, and Unicode."""

    @pytest.fixture
    def fts_vault(self) -> Vault:
        n1 = Note(
            id="con_quantum",
            title="Quantum Superposition",
            body="Particles exist in linear combinations of states until measurement.",
            tags={"physics", "quantum"},
            claims=[Claim("c1", "State vectors collapse upon observation", "active", 0.95)],
        )
        n2 = Note(
            id="clm_entanglement",
            title="Quantum Entanglement Non-Locality",
            body="EPR paradox demonstrated non-local correlations in entangled spin pairs.",
            tags={"physics", "epr"},
            claims=[Claim("c1", "Spooky action at a distance verified by Bell tests", "active", 0.98)],
        )
        n3 = Note(
            id="thai_note",
            title="ทฤษฎีควอนตัม",
            body="กลศาสตร์ควอนตัมอธิบายพฤติกรรมของอนุภาคระดับอะตอม",
            tags={"ควอนตัม"},
            claims=[Claim("c1", "อนุภาคมีคุณสมบัติเป็นทั้งคลื่นและอนุภาค", "active", 0.90)],
        )
        return Vault(None, {"con_quantum": n1, "clm_entanglement": n2, "thai_note": n3})

    def test_fts5_malformed_syntax_and_operators(self, fts_vault):
        adversarial_queries = [
            "AND",
            "OR",
            "NOT",
            "NEAR",
            "AND OR NOT",
            '"""',
            '"*"',
            "***",
            "---",
            "()",
            "{}",
            "[]",
            "?!@#$%^&*()",
            "::*",
            "^%$#@",
        ]
        for q in adversarial_queries:
            # None of these queries should raise an unhandled sqlite3.OperationalError
            hits = fts_vault.search(q)
            assert isinstance(hits, list)

    def test_fts5_sql_injection_attempts(self, fts_vault):
        sql_injections = [
            "' OR '1'='1' --",
            "'; DROP TABLE notes_fts; --",
            '"" OR 1=1; --',
            "UNION SELECT * FROM sqlite_master --",
        ]
        for q in sql_injections:
            hits = fts_vault.search(q)
            assert isinstance(hits, list)
            # FTS table must not have been dropped
            conn = fts_vault._ensure_fts()
            assert conn is not None
            cur = conn.execute("SELECT count(*) FROM notes_fts")
            assert cur.fetchone()[0] == 3

    def test_fts5_empty_and_whitespace(self, fts_vault):
        assert fts_vault.search("") == []
        assert fts_vault.search("   \t\n  ") == []

    def test_fts5_unicode_multilingual(self, fts_vault):
        # Thai search query
        hits = fts_vault.search("กลศาสตร์")
        assert len(hits) >= 1
        assert hits[0].note.id == "thai_note"

    def test_fts5_very_long_query(self, fts_vault):
        long_q = "quantum " * 200
        hits = fts_vault.search(long_q)
        assert isinstance(hits, list)
        assert len(hits) >= 1

    def test_fts5_short_query_exact_fallback(self, fts_vault):
        # 2-letter query 'th' should match 'thai_note' via ID exact prefix scoring
        hits = fts_vault.search("th", full_text_min_len=3)
        assert any(h.note.id == "thai_note" for h in hits)

    def test_search_score_ordering(self, fts_vault):
        # Exact ID match (100) vs body FTS match (~10-19)
        hits = fts_vault.search("con_quantum")
        assert hits[0].note.id == "con_quantum"
        assert hits[0].score >= 60.0
        assert hits[0].match_field == "id"


# ==============================================================================
# 4. Epistemic Decay Math & Epistemic Conflict Detection
# ==============================================================================


class TestDecayMathAndEpistemicConflicts:
    """Stress-test confidence decay modeling, boundary conditions, and 4 conflict types."""

    def test_decay_boundary_conditions(self):
        # 1. confidence=None
        n1 = Note(id="n1", title="N1", confidence=None, half_life=30)
        assert n1.effective_confidence() is None

        # 2. half_life=None
        n2 = Note(id="n2", title="N2", confidence=0.80, half_life=None)
        assert n2.effective_confidence() == 0.80

        # 3. half_life=0 (must not divide by zero)
        n3 = Note(id="n3", title="N3", confidence=0.80, half_life=0)
        assert n3.effective_confidence() == 0.80

        # 4. future mtime (now < mtime) -> age_days clamped to 0.0
        now = time.time()
        n4 = Note(id="n4", title="N4", confidence=0.90, half_life=30, mtime=now + 10000)
        assert n4.effective_confidence(now=now) == 0.90

    def test_decay_exact_half_life_intervals(self):
        mtime = 1_000_000.0
        half_life_days = 10.0
        note = Note(id="n", title="N", confidence=1.0, half_life=half_life_days, mtime=mtime)

        # At t = mtime (age = 0 days)
        assert note.effective_confidence(now=mtime) == 1.0

        # At 1 half-life (10 days later)
        t_1 = mtime + half_life_days * 86400
        assert pytest.approx(note.effective_confidence(now=t_1), 1e-4) == 0.50

        # At 2 half-lives (20 days later)
        t_2 = mtime + 2 * half_life_days * 86400
        assert pytest.approx(note.effective_confidence(now=t_2), 1e-4) == 0.25

        # Extreme age (1000 half-lives later) -> approaches 0.0 without underflow crash
        t_extreme = mtime + 1000 * half_life_days * 86400
        eff = note.effective_confidence(now=t_extreme)
        assert eff is not None and eff >= 0.0 and eff < 1e-10

    def test_decaying_notes_filtering_and_sorting(self):
        now = 2_000_000.0
        # n_decayed: confidence 0.8, half_life 10, age 30 days -> eff = 0.8 * 0.125 = 0.10
        n_decayed = Note(id="n_dec", title="Decayed", confidence=0.8, half_life=10, mtime=now - 30 * 86400)
        # n_fresh: confidence 0.9, half_life 100, age 1 day -> eff = ~0.89
        n_fresh = Note(id="n_fresh", title="Fresh", confidence=0.9, half_life=100, mtime=now - 1 * 86400)
        # n_none: no half-life
        n_none = Note(id="n_none", title="None", confidence=0.5, half_life=None)

        v = Vault(None, {"n_dec": n_decayed, "n_fresh": n_fresh, "n_none": n_none})
        decaying = v.decaying_notes(threshold=0.50, now=now)
        assert len(decaying) == 1
        assert decaying[0].id == "n_dec"

    def test_conflict_detection_all_types(self):
        # 1. Asymmetric cycle: A has part_of B, and B has part_of A
        na = Note(id="na", title="A", links={"nb": Link("nb", "part_of", 0.9)})
        nb = Note(id="nb", title="B", links={"na": Link("na", "part_of", 0.9)})

        # 2. Contradiction link: C has contradicts D
        nc = Note(id="nc", title="C", links={"nd": Link("nd", "contradicts", 0.8)})
        nd = Note(id="nd", title="D")

        # 3. Confidence anomaly: note conf 0.50, but claim conf 0.90 (> note + 0.30)
        ne = Note(
            id="ne",
            title="E",
            confidence=0.50,
            claims=[Claim("c1", "Overconfident statement", "active", 0.90)],
        )

        # 4. Opposing claim statuses: NF has statement with active, NG has same statement with rejected
        stmt = "The speed of light in vacuum is constant for all inertial observers."
        nf = Note(id="nf", title="F", claims=[Claim("c1", stmt, "active")])
        ng = Note(id="ng", title="G", claims=[Claim("c2", stmt, "rejected")])

        v = Vault(None, {"na": na, "nb": nb, "nc": nc, "nd": nd, "ne": ne, "nf": nf, "ng": ng})
        conflicts = v.detect_conflicts()

        conflict_types = {c[1] for c in conflicts}
        assert "asymmetric_cycle" in conflict_types
        assert "contradiction_link" in conflict_types
        assert "conf_anomaly" in conflict_types
        assert "claim_status_clash" in conflict_types

    def test_vault_validation_ranges(self):
        # Out of range confidence (> 1.0) and valence (< -1.0)
        n_bad = Note(
            id="bad_note",
            title="Bad Note",
            confidence=1.5,
            valence=-2.0,
            links={"target_404": Link("target_404", "related", 1.5)},
        )
        v = Vault(None, {"bad_note": n_bad})
        issues = v.validate()
        issue_str = " ".join(issues)
        assert "confidence 1.5 out of range" in issue_str
        assert "valence -2.0 out of range" in issue_str
        assert "link weight 1.5 out of range" in issue_str
        assert "broken link -> [[target_404]]" in issue_str


# ==============================================================================
# 5. Model Parsing & Helper Methods
# ==============================================================================


class TestModelParsingAndHelperMethods:
    """White-box testing of helper parsers, roundtripping, and synthetic vault."""

    def test_num_and_weight_helpers(self):
        assert _num(0.5) == 0.5
        assert _num("0.75") == 0.75
        assert _num("90 days") == 90.0
        assert _num(None) is None
        assert _num("invalid") is None

        assert _weight(1.5) == 1.0
        assert _weight(-0.5) == 0.0
        assert _weight("0.7") == 0.7
        assert _weight(None) == 1.0

    def test_tags_and_parens_helpers(self):
        assert _tags("['ai', 'ml']") == {"ai", "ml"}
        assert _tags("tag1, tag2") == {"tag1", "tag2"}
        assert _tags(["#tagA", "tagB"]) == {"tagA", "tagB"}
        assert _tags(None) == set()

        bare, keyed = _parse_parens("related, weight: 0.85, conf: 0.9")
        assert bare == "related"
        assert keyed.get("weight") == "0.85"
        assert keyed.get("conf") == "0.9"

        bare2, keyed2 = _parse_parens("causes, 0.75")
        assert bare2 == "causes"
        assert keyed2.get("weight") == "0.75"

    def test_yaml_fallback_without_pyyaml(self):
        sample_yaml = "id: fallback_note\ntitle: Fallback Title\ntype: concept\nconfidence: 0.88\n"
        with unittest.mock.patch("schemarin.model.yaml", None):
            parsed = _yaml(sample_yaml)
            assert parsed.get("id") == "fallback_note"
            assert parsed.get("title") == "Fallback Title"
            assert parsed.get("type") == "concept"

    def test_dump_note_markdown_roundtrip(self):
        note = Note(
            id="clm_roundtrip",
            title="Roundtrip Test",
            body="This is note body.\n[[con_target]] (related, 0.80)\n",
            tags={"tag1", "tag2"},
            type="claim",
            confidence=0.92,
            valence=-0.15,
            half_life=60.0,
            pinned=True,
            claims=[Claim("c1", "Roundtrip claim statement", "active", 0.90, "src_01")],
        )
        md = dump_note_markdown(note)
        re_parsed = parse_note_content(md, "clm_roundtrip")
        assert re_parsed.id == note.id
        assert re_parsed.title == note.title
        assert re_parsed.type == note.type
        assert re_parsed.confidence == note.confidence
        assert re_parsed.valence == note.valence
        assert re_parsed.half_life == note.half_life
        assert re_parsed.pinned is True
        assert "tag1" in re_parsed.tags and "tag2" in re_parsed.tags

    def test_synthetic_vault_determinism(self):
        v1 = synthetic_vault(n=25, seed=42)
        v2 = synthetic_vault(n=25, seed=42)
        assert len(v1.notes) == 25
        assert len(v2.notes) == 25
        assert set(v1.notes.keys()) == set(v2.notes.keys())

    def test_vault_update_note_refreshes_graph(self):
        v = Vault(None, {"n1": Note(id="n1", title="N1")})
        assert len(v.edges) == 0
        # Add link to n2
        n1_updated = Note(id="n1", title="N1 Updated", links={"n2": Link("n2", "related", 0.8)})
        n2 = Note(id="n2", title="N2")
        v.notes["n2"] = n2
        v.update_note(n1_updated)
        assert ("n1", "n2") in v.edges or ("n2", "n1") in v.edges
        assert v.weight("n1", "n2") == 0.8


# ==============================================================================
# 6. CLI Subcommand Hardening & Aliases
# ==============================================================================


class TestCLISubcommandsCoverageHardening:
    """Stress-test CLI aliases (check, lint, export-graph), strict doctor, and output options."""

    @pytest.fixture
    def temp_cli_vault(self, tmp_path):
        # Create note with broken link
        (tmp_path / "n1.md").write_text(
            "---\nid: n1\ntitle: Note 1\ntype: note\n---\nLink to [[n_missing]].\n", encoding="utf-8"
        )
        # Orphan note
        (tmp_path / "n_orphan.md").write_text(
            "---\nid: n_orphan\ntitle: Orphan Note\ntype: note\n---\nNo links here.\n", encoding="utf-8"
        )
        return tmp_path

    def test_cli_doctor_aliases(self, temp_cli_vault):
        # 'check' and 'lint' should both invoke cmd_doctor
        code_check, out_check, _ = run_cli_in_process(["check", "--vault", str(temp_cli_vault), "--json"])
        code_lint, out_lint, _ = run_cli_in_process(["lint", "--vault", str(temp_cli_vault), "--json"])

        assert code_check in (0, 1)
        assert code_lint in (0, 1)
        data_check = json.loads(out_check)
        data_lint = json.loads(out_lint)
        assert data_check["clean"] is False
        assert data_lint["clean"] is False

    def test_cli_doctor_strict_mode(self, tmp_path):
        # Vault with orphan note but NO broken links
        (tmp_path / "orphan_clean.md").write_text(
            "---\nid: orphan_clean\ntitle: Orphan Clean\ntype: note\n---\nNo links.\n", encoding="utf-8"
        )
        # Normal doctor: broken_links == 0, issues == 0 -> clean=True
        code_norm, out_norm, _ = run_cli_in_process(["doctor", "--vault", str(tmp_path), "--json"])
        assert json.loads(out_norm)["clean"] is True

        # Strict doctor: orphans exist -> clean=False, exits 1
        code_strict, out_strict, _ = run_cli_in_process(["doctor", "--vault", str(tmp_path), "--strict", "--json"])
        assert code_strict == 1
        assert json.loads(out_strict)["clean"] is False

    def test_cli_export_graph_alias(self, temp_cli_vault):
        # 'export-graph' should work identically to 'export'
        code, out, err = run_cli_in_process(["export-graph", "--vault", str(temp_cli_vault), "--format", "mermaid"])
        assert code == 0
        assert "```mermaid" in out

    def test_cli_export_to_file(self, temp_cli_vault, tmp_path):
        out_dot = tmp_path / "out.dot"
        code_dot, out_msg, _ = run_cli_in_process(
            ["export", "--vault", str(temp_cli_vault), "--format", "dot", "-o", str(out_dot)]
        )
        assert code_dot == 0
        assert out_dot.exists()
        assert "digraph Schemarin" in out_dot.read_text(encoding="utf-8")

        out_svg = tmp_path / "out.svg"
        code_svg, _, _ = run_cli_in_process(
            ["export", "--vault", str(temp_cli_vault), "--format", "svg", "-o", str(out_svg)]
        )
        assert code_svg == 0
        assert out_svg.exists()
        assert "<svg" in out_svg.read_text(encoding="utf-8")

    def test_cli_export_subgraph_node_and_depth(self, temp_cli_vault):
        code, out, _ = run_cli_in_process(
            ["export", "--vault", str(temp_cli_vault), "--format", "json", "-n", "n1", "-d", "1"]
        )
        assert code == 0
        data = json.loads(out)
        assert data["center"] == "n1"

    def test_cli_search_field_and_limit(self, temp_cli_vault):
        code, out, _ = run_cli_in_process(
            ["search", "note", "--vault", str(temp_cli_vault), "--field", "title", "--limit", "1", "--json"]
        )
        assert code == 0
        data = json.loads(out)
        assert len(data) <= 1
        if data:
            assert data[0]["match_field"] == "title"

    def test_cli_tui_demo_and_bench_routing(self):
        with unittest.mock.patch("schemarin.app.VaultApp") as mock_app:
            mock_inst = mock_app.return_value
            mock_inst.run.return_value = 0

            # schemarin --demo
            code1, _, _ = run_cli_in_process(["--demo"])
            assert code1 == 0
            assert mock_app.called

            # schemarin tui --bench 50
            code2, _, _ = run_cli_in_process(["tui", "--bench", "50"])
            assert code2 == 0
            assert mock_app.called

    def test_cli_nonexistent_vault_path_for_tui(self):
        code, out, err = run_cli_in_process(["c:/non_existent_path_404_xyz"])
        assert code == 1
        assert "does not exist" in (out + err).lower()
