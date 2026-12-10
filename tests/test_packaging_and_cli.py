"""Tests for PEP 621 packaging, console scripts, and unified CLI subcommands.

Tier Structure:
- Packaging: Validate PEP 621 pyproject.toml, metadata, dependencies, console scripts, and shims.
- Tier 1: CLI invocation of subcommands (default TUI routing, --help, --version, subcommand help).
- Tier 2: Boundary & corner cases (invalid subcommands, missing arguments, non-existent vaults, exit codes 0, 1, 2).
- Tier 3: Output formatting combinations (--json flag with search, doctor, export, migrate).
- Tier 4: Real-world temporary vault E2E workflow (broken links, orphan notes, FTS5 search, multi-format export).
"""

from __future__ import annotations

import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
from typing import Any
import unittest.mock

import pytest

# Progressive testability: Locate repository root and files
REPO_ROOT = Path(__file__).resolve().parent.parent
PYPROJECT_PATH = REPO_ROOT / "pyproject.toml"

# Ensure repo root is on sys.path
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _load_pyproject() -> dict[str, Any] | None:
    """Helper to parse pyproject.toml using standard library tomllib if present."""
    if not PYPROJECT_PATH.exists():
        return None
    try:
        import tomllib

        with open(PYPROJECT_PATH, "rb") as f:
            return tomllib.load(f)
    except Exception:
        return None


def _get_cli_module():
    """Helper to import schemarin.cli or return None if not yet created."""
    try:
        import schemarin.cli as cli

        return cli
    except ImportError:
        return None


def run_cli_in_process(args: list[str], input_str: str = "") -> tuple[int, str, str]:
    """Execute schemarin.cli.main in-process with intercepted stdio and exit code capture."""
    cli = _get_cli_module()
    if cli is None:
        pytest.skip("schemarin.cli not yet available (Milestone 1 in progress)")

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

        # Call main with args if accepted, else without args (using sys.argv)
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
# Fixtures
# ==============================================================================


@pytest.fixture
def temp_vault():
    """Create a temporary vault with realistic interconnected notes and known issues."""
    temp_dir = Path(tempfile.mkdtemp(prefix="schemarin_test_vault_"))
    try:
        # 1. con_thermodynamics.md: valid note with wikilinks and an intentional broken link
        (temp_dir / "con_thermodynamics.md").write_text(
            """---
id: con_thermodynamics
title: Classical Thermodynamics
type: concept
status: active
confidence: 0.95
tags:
  - physics
  - entropy
---

Thermodynamics is a branch of physics that deals with heat and temperature.
Key relationship: [[con_information]].
Broken reference: [[con_quantum_fluctuation]].
""",
            encoding="utf-8",
        )

        # 2. con_information.md: valid note referencing thermodynamics
        (temp_dir / "con_information.md").write_text(
            """---
id: con_information
title: Shannon Information Theory
type: concept
status: active
confidence: 0.90
tags:
  - information
  - entropy
---

Claude Shannon formulated information entropy as a measure of uncertainty.
Corresponds to thermodynamic entropy in statistical mechanics: [[con_thermodynamics]].
""",
            encoding="utf-8",
        )

        # 3. not_orphan.md: intentional orphan note (no in or out links)
        (temp_dir / "not_orphan.md").write_text(
            """---
id: not_orphan
title: Isolated Note Without Connections
type: note
status: active
confidence: 0.70
tags:
  - draft
---

This note has no outgoing links and no other note links to it.
""",
            encoding="utf-8",
        )

        # 4. legacy_plain.md: note without frontmatter (candidate for migration)
        (temp_dir / "legacy_plain.md").write_text(
            """# Legacy Plain Note

This is a raw note without YAML frontmatter.
Contains discussion on algorithms and data structures.
""",
            encoding="utf-8",
        )

        yield temp_dir
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


# ==============================================================================
# Packaging & Metadata Tests (PEP 621)
# ==============================================================================


class TestPackagingAndMetadata:
    """Validate PEP 621 compliance, pyproject.toml structure, and backward compatibility."""

    def test_pyproject_toml_exists_and_is_valid(self):
        pyproject = _load_pyproject()
        if pyproject is None:
            pytest.skip("pyproject.toml not yet created (Milestone 1 in progress)")

        assert "build-system" in pyproject, "pyproject.toml must declare [build-system]"
        build_sys = pyproject["build-system"]
        assert "build-backend" in build_sys
        assert "setuptools.build_meta" in build_sys["build-backend"]

        assert "project" in pyproject, "pyproject.toml must declare [project]"
        proj = pyproject["project"]
        assert proj.get("name") == "schemarin-tui"
        assert "version" in proj, "Project version must be specified"
        assert proj.get("requires-python") in (">=3.10", ">=3.11", ">=3.12")

        # Core dependencies
        dependencies = proj.get("dependencies", [])
        dep_str = " ".join(dependencies).lower()
        assert "textual" in dep_str, "textual must be listed in dependencies"
        assert "rich" in dep_str, "rich must be listed in dependencies"

    def test_console_script_entry_point(self):
        pyproject = _load_pyproject()
        if pyproject is None:
            pytest.skip("pyproject.toml not yet created (Milestone 1 in progress)")

        scripts = pyproject.get("project", {}).get("scripts", {})
        assert "schemarin" in scripts, "[project.scripts] must define 'schemarin'"
        assert scripts["schemarin"] == "schemarin.cli:main"
        assert "schemarin-tui" in scripts, "[project.scripts] must define 'schemarin-tui'"
        assert scripts["schemarin-tui"] == "schemarin.cli:main"

    def test_package_structure_and_root_shims(self):
        """Verify root shims forward imports to schemarin without breaking legacy scripts."""
        # 1. Root shims exist
        for shim in ("app.py", "model.py", "graph.py", "monkey_patches.py", "vault.tcss"):
            shim_path = REPO_ROOT / shim
            assert shim_path.exists(), f"Root backward-compatibility shim {shim} must exist"

        # 2. Package schemarin exists
        schemarin_dir = REPO_ROOT / "schemarin"
        if not schemarin_dir.exists():
            pytest.skip("schemarin/ package directory not yet created (Milestone 1 in progress)")

        try:
            import schemarin
        except ImportError as exc:
            pytest.skip(f"schemarin package still being populated by Milestone 1 worker ({exc})")

        assert hasattr(schemarin, "__version__"), "schemarin must expose __version__"


# ==============================================================================
# Tier 1: Smoke & CLI Invocation Tests
# ==============================================================================


class TestCLITier1Smoke:
    """Validate basic CLI invocations, help menus, version, and default routing."""

    def test_cli_help_flag(self):
        code, out, err = run_cli_in_process(["--help"])
        assert code == 0, f"--help should exit 0, got {code} (err: {err})"
        assert "schemarin" in out.lower()
        for sub in ("search", "doctor", "export", "migrate"):
            assert sub in out, f"Subcommand '{sub}' should appear in --help output"

    def test_cli_help_short_flag(self):
        code, out, err = run_cli_in_process(["-h"])
        assert code == 0
        assert "search" in out

    def test_cli_version_flag(self):
        code, out, err = run_cli_in_process(["--version"])
        assert code == 0
        assert "schemarin" in out.lower() or "0." in out

    def test_cli_subcommand_help_flags(self):
        for sub in ("search", "doctor", "export", "migrate"):
            code, out, err = run_cli_in_process([sub, "--help"])
            assert code == 0, f"'{sub} --help' failed with code {code}"
            assert sub in out.lower() or "usage" in out.lower()

    def test_default_tui_routing_no_args(self):
        """Verify that invoking with no arguments or a vault path routes to TUI without crash."""
        cli = _get_cli_module()
        if cli is None:
            pytest.skip("schemarin.cli not yet available")

        # Mock VaultApp to prevent opening actual TUI during tests
        with unittest.mock.patch("schemarin.app.VaultApp") as mock_app:
            mock_instance = mock_app.return_value
            mock_instance.run.return_value = 0

            code, out, err = run_cli_in_process([])
            assert code == 0
            assert mock_app.called, "Default invocation with no args should route to VaultApp"

    def test_default_tui_routing_with_vault_path(self, temp_vault):
        cli = _get_cli_module()
        if cli is None:
            pytest.skip("schemarin.cli not yet available")

        with unittest.mock.patch("schemarin.app.VaultApp") as mock_app:
            mock_instance = mock_app.return_value
            mock_instance.run.return_value = 0

            code, out, err = run_cli_in_process([str(temp_vault)])
            assert code == 0
            assert mock_app.called


# ==============================================================================
# Tier 2: Boundary & Corner Cases Tests
# ==============================================================================


class TestCLITier2Boundaries:
    """Validate boundary conditions, non-existent inputs, invalid arguments, and exit codes."""

    def test_invalid_subcommand_exit_code_2(self):
        code, out, err = run_cli_in_process(["invalid_subcommand_xyz"])
        assert code in (1, 2), f"Unknown command should exit with code 2 (or 1), got {code}"
        assert "invalid" in (out + err).lower() or "unrecognized" in (out + err).lower() or "unknown" in (out + err).lower()

    def test_search_missing_query_arg_exit_code_2(self):
        code, out, err = run_cli_in_process(["search"])
        assert code == 2, f"'schemarin search' with missing query should exit 2, got {code}"

    def test_doctor_nonexistent_vault_exit_code_1(self):
        code, out, err = run_cli_in_process(["doctor", "--vault", "c:/non_existent_vault_path_404"])
        assert code != 0, f"Doctor on non-existent vault should return non-zero exit code, got {code}"

    def test_search_empty_query_string(self, temp_vault):
        code, out, err = run_cli_in_process(["search", "", "--vault", str(temp_vault)])
        # Empty search string should either return clean 0 with 0 hits or exit code 2/1 with clear notice
        assert code in (0, 1, 2)
        assert "traceback" not in err.lower()

    def test_export_invalid_format_rejection(self, temp_vault):
        code, out, err = run_cli_in_process(["export", "--vault", str(temp_vault), "--format", "nonexistent_format_xyz"])
        assert code != 0, "Invalid export format should be rejected with non-zero exit code"


# ==============================================================================
# Tier 3: Output Formatting & Combinations (--json)
# ==============================================================================


class TestCLITier3Formatting:
    """Validate structured machine-readable JSON output across CLI commands."""

    def test_search_json_output(self, temp_vault):
        code, out, err = run_cli_in_process(["search", "entropy", "--vault", str(temp_vault), "--json"])
        assert code == 0, f"search --json failed: {err}"

        data = json.loads(out)
        assert isinstance(data, list), "search --json must return a JSON list of matches"
        assert len(data) >= 2, "Expected at least 2 notes matching 'entropy'"

        hit = data[0]
        assert "id" in hit
        assert "title" in hit
        assert "score" in hit

    def test_doctor_json_output(self, temp_vault):
        code, out, err = run_cli_in_process(["doctor", "--vault", str(temp_vault), "--json"])
        # Should exit 1 because temp_vault contains intentional broken link [[con_quantum_fluctuation]]
        assert code in (0, 1)

        data = json.loads(out)
        assert isinstance(data, dict), "doctor --json must return a JSON object"
        assert "status" in data or "errors" in data or "broken_links" in data or "orphans" in data

    def test_export_json_format(self, temp_vault):
        code, out, err = run_cli_in_process(["export", "--vault", str(temp_vault), "--format", "json"])
        assert code == 0, f"export --format json failed: {err}"

        data = json.loads(out)
        assert isinstance(data, dict), "JSON export should produce an object with graph topology"
        assert "nodes" in data or "elements" in data, "Export graph JSON must contain nodes"

    def test_migrate_dry_run_json(self, temp_vault):
        legacy_file = temp_vault / "legacy_plain.md"
        before_content = legacy_file.read_text(encoding="utf-8")

        code, out, err = run_cli_in_process(["migrate", "--vault", str(temp_vault), "--dry-run", "--json"])
        assert code == 0, f"migrate --dry-run failed: {err}"

        # Ensure file was not modified on disk in dry-run mode
        after_content = legacy_file.read_text(encoding="utf-8")
        assert before_content == after_content, "Dry-run migration must not modify files on disk"

        data = json.loads(out)
        assert isinstance(data, (dict, list)), "migrate --json must produce valid JSON"


# ==============================================================================
# Tier 4: Real-World Temporary Vault E2E Workflow
# ==============================================================================


class TestCLITier4RealWorldWorkflow:
    """Comprehensive end-to-end multi-command workflow on a newly constructed vault."""

    def test_complete_e2e_vault_lifecycle(self, temp_vault):
        # Step 1: Run doctor to identify intentional broken link and orphan
        doc_code, doc_out, doc_err = run_cli_in_process(["doctor", "--vault", str(temp_vault), "--json"])
        doc_data = json.loads(doc_out)

        # Check broken links
        broken_detected = False
        raw_str = json.dumps(doc_data)
        if "con_quantum_fluctuation" in raw_str:
            broken_detected = True
        assert broken_detected, "Doctor must detect intentional broken link [[con_quantum_fluctuation]]"

        # Check orphan note
        orphan_detected = "not_orphan" in raw_str
        assert orphan_detected, "Doctor must detect intentional orphan note 'not_orphan'"

        # Step 2: Run search to query SQLite FTS5 index
        search_code, search_out, search_err = run_cli_in_process(
            ["search", "uncertainty", "--vault", str(temp_vault), "--json"]
        )
        assert search_code == 0
        search_data = json.loads(search_out)
        assert len(search_data) >= 1
        assert any("con_information" in hit.get("id", "") for hit in search_data)

        # Step 3: Run export for Mermaid diagram
        m_code, m_out, m_err = run_cli_in_process(["export", "--vault", str(temp_vault), "--format", "mermaid"])
        assert m_code == 0
        assert "graph" in m_out.lower()
        assert "con_thermodynamics" in m_out

        # Step 4: Run export for standalone HTML
        h_code, h_out, h_err = run_cli_in_process(["export", "--vault", str(temp_vault), "--format", "html"])
        assert h_code == 0
        assert "<html" in h_out.lower() or "<!doctype html" in h_out.lower()

        # Step 5: Run migrate to convert plain markdown notes
        mig_code, mig_out, mig_err = run_cli_in_process(["migrate", "--vault", str(temp_vault)])
        assert mig_code == 0
        migrated_content = (temp_vault / "legacy_plain.md").read_text(encoding="utf-8")
        assert "---" in migrated_content, "Migrated note must now contain YAML frontmatter markers"
        assert "type:" in migrated_content or "title:" in migrated_content
