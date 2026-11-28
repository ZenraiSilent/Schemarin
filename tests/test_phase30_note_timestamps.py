"""Regression tests for Phase 30 — Note Created & Updated Timestamps in Notes Info."""

from __future__ import annotations

from datetime import date, datetime, timezone
import json
import os
from pathlib import Path
import sys
import time
from types import SimpleNamespace

import pytest
from rich.console import Console
from textual.widgets import Static

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import schemarin.model as model_mod
from schemarin.app import VaultApp
from schemarin.history import RevisionRecord, get_earliest_revision_timestamp, snapshot_note
from schemarin.mcp_server import SchemarinMCPServer
from schemarin.model import (
    Note,
    Vault,
    _parse_created_ts,
    _stat_created_ts,
    demo_vault,
    dump_note_markdown,
    load_vault,
    parse_note_content,
    render_note_markdown,
)


def _render_meta_text(renderable, width: int = 80) -> str:
    buf = Console(width=width, color_system=None)
    with buf.capture() as cap:
        buf.print(renderable)
    return cap.get()


def _rpc(server: SchemarinMCPServer, req: dict) -> dict:
    res = server.handle_message(req)
    assert res is not None
    return res


class TestPhase30CreatedParsingAndFallbacks:
    def test_parse_created_ts_variants_and_rejections(self):
        # PyYAML returns datetime.date / datetime.datetime for unquoted YAML dates
        d_ts = _parse_created_ts(date(2026, 11, 21))
        assert datetime.fromtimestamp(d_ts).strftime("%Y-%m-%d") == "2026-11-21"

        dt_ts = _parse_created_ts(datetime(2026, 11, 21, 14, 30, 5))
        assert datetime.fromtimestamp(dt_ts).strftime("%Y-%m-%d %H:%M:%S") == "2026-11-21 14:30:05"

        # ISO string with trailing Z (Python 3.10+ compatible)
        z_ts = _parse_created_ts("2026-11-21T10:15:00Z")
        assert abs(z_ts - datetime(2026, 11, 21, 10, 15, 0, tzinfo=timezone.utc).timestamp()) < 1.0

        # Slash and space date strings
        assert datetime.fromtimestamp(_parse_created_ts("2026/11/20")).strftime("%Y-%m-%d") == "2026-11-20"
        assert datetime.fromtimestamp(_parse_created_ts("2026-11-19 08:45")).strftime("%Y-%m-%d %H:%M") == "2026-11-19 08:45"

        # Reject invalid scalars, booleans, and bare integers (e.g. year 2026)
        assert _parse_created_ts(None) == 0.0
        assert _parse_created_ts(True) == 0.0
        assert _parse_created_ts(False) == 0.0
        assert _parse_created_ts(2026) == 0.0
        assert _parse_created_ts("not-a-date") == 0.0
        assert _parse_created_ts("1969-01-01") == 0.0

    def test_parse_note_content_priority_and_regex_fallback(self, monkeypatch):
        # Priority: created > created_at > date
        md = (
            "---\n"
            "id: con_prio\n"
            "title: Priority\n"
            "date: 2026-01-01\n"
            "created_at: 2026-05-05\n"
            "created: 2026-10-10\n"
            "---\nBody\n"
        )
        n1 = parse_note_content(md, "con_prio", mtime=1_800_000_000.0)
        assert n1.created_explicit is True
        assert datetime.fromtimestamp(n1.created).strftime("%Y-%m-%d") == "2026-10-10"

        # Fallback from created_at when created missing/invalid
        md2 = "---\nid: con_p2\ntitle: P2\ncreated: bad\ncreated_at: 2026-05-05\n---\n"
        n2 = parse_note_content(md2, "con_p2", mtime=1_800_000_000.0)
        assert n2.created_explicit is True
        assert datetime.fromtimestamp(n2.created).strftime("%Y-%m-%d") == "2026-05-05"

        # Regex fallback when PyYAML is unavailable (yaml = None)
        monkeypatch.setattr(model_mod, "yaml", None)
        md3 = '---\nid: con_noyaml\ntitle: "No YAML"\ncreated: "2026-07-15"\n---\nText\n'
        n3 = parse_note_content(md3, "con_noyaml", mtime=1_800_000_000.0)
        assert n3.created_explicit is True
        assert datetime.fromtimestamp(n3.created).strftime("%Y-%m-%d") == "2026-07-15"

    def test_stat_created_clamp_and_history_fallback(self, tmp_path: Path):
        # OS birthtime newer than mtime must clamp down to mtime
        st_clamped = SimpleNamespace(st_birthtime=2_000_000_000.0, st_ctime=2_000_000_000.0, st_mtime=1_750_000_000.0)
        assert _stat_created_ts(st_clamped) == 1_750_000_000.0

        # Earliest history revision timestamp beats newer OS stat when created_explicit=False
        vdir = tmp_path / "vault_hist"
        (vdir / "concept").mkdir(parents=True)
        note_path = vdir / "concept" / "con_old.md"
        note_path.write_text("---\nid: con_old\ntitle: Legacy Note\ntype: concept\n---\nBody\n", encoding="utf-8")
        vault = load_vault(vdir)
        note = vault.notes["con_old"]
        assert note.created_explicit is False

        snap = snapshot_note(vault, note, reason="manual_save")
        assert snap is not None
        idx_file = vdir / ".schemarin" / "history" / "con_old" / "index.json"
        idx_data = json.loads(idx_file.read_text(encoding="utf-8"))
        idx_data[0]["timestamp"] = "2025-03-14 09:00:00"
        idx_file.write_text(json.dumps(idx_data, indent=2), encoding="utf-8")

        earliest = get_earliest_revision_timestamp(vault, "con_old")
        assert datetime.fromtimestamp(earliest).strftime("%Y-%m-%d") == "2025-03-14"

        app = VaultApp(vault)
        resolved = app._resolve_note_created(note)
        assert datetime.fromtimestamp(resolved).strftime("%Y-%m-%d") == "2025-03-14"

        # Explicit YAML created: always wins over even earlier history
        note_explicit = parse_note_content(
            "---\nid: con_old\ntitle: Explicit Note\ncreated: 2026-02-02\n---\nBody\n",
            "con_old",
            mtime=note.mtime,
        )
        assert datetime.fromtimestamp(app._resolve_note_created(note_explicit)).strftime("%Y-%m-%d") == "2026-02-02"


class TestPhase30HybridYAMLAndMCP:
    @pytest.mark.asyncio
    async def test_hybrid_yaml_policy_new_save_pin_and_legacy_preservation(self, tmp_path: Path):
        vdir = tmp_path / "vault_hybrid"
        (vdir / "concept").mkdir(parents=True)
        legacy_path = vdir / "concept" / "con_legacy.md"
        legacy_raw = (
            "---\n"
            "id: con_legacy\n"
            'title: "Legacy Note"\n'
            "type: concept\n"
            "governance: confirmed\n"
            "---\nLegacy body.\n"
        )
        legacy_path.write_text(legacy_raw, encoding="utf-8")

        explicit_path = vdir / "concept" / "con_explicit.md"
        explicit_raw = (
            "---\n"
            "id: con_explicit\n"
            'title: "Explicit Note"\n'
            "type: concept\n"
            "governance: confirmed\n"
            "created: 2025-08-19\n"
            "---\nExplicit body.\n"
        )
        explicit_path.write_text(explicit_raw, encoding="utf-8")

        vault = load_vault(vdir)
        assert vault.notes["con_legacy"].created_explicit is False
        assert vault.notes["con_explicit"].created_explicit is True

        # Editing + saving/pinning legacy note via render_note_markdown never injects created:
        leg_note = vault.notes["con_legacy"]
        leg_note.pinned = True
        rendered_leg = render_note_markdown(leg_note, base_text=legacy_raw)
        assert "created:" not in rendered_leg and "created_at:" not in rendered_leg

        # Preserving explicit created: across edits
        exp_note = vault.notes["con_explicit"]
        exp_note.pinned = True
        rendered_exp = render_note_markdown(exp_note, base_text=explicit_raw)
        assert "created: 2025-08-19" in rendered_exp

        # TUI action_toggle_pinned & action_save_note follow the same rule
        app = VaultApp(vault)
        async with app.run_test(size=(128, 38)) as pilot:
            await pilot.pause(0.1)
            app.open_note("con_legacy")
            await pilot.pause(0.1)
            app.action_toggle_pinned()
            await pilot.pause(0.05)
            assert "created:" not in legacy_path.read_text(encoding="utf-8")

            app.action_edit()
            await pilot.pause(0.05)
            ed = app.query_one("#note-editor")
            ed.text = legacy_raw + "\nEdited line.\n"
            app.action_save_note()
            await pilot.pause(0.1)
            saved_disk = legacy_path.read_text(encoding="utf-8")
            assert "Edited line." in saved_disk
            assert "created:" not in saved_disk

            # action_new_note writes created: YYYY-MM-DD for newly created disk notes
            app.action_new_note()
            await pilot.pause(0.1)
            title_inp = app.screen.query_one("#modal-title")
            title_inp.value = "Fresh Timestamp Note"
            app.screen.query_one("#btn-create").press()
            await pilot.pause(0.2)
            created_note = app.vault.notes[app.current]
            assert created_note.created_explicit is True
            disk_new = (vdir / created_note.file).read_text(encoding="utf-8")
            today_iso = datetime.now().strftime("%Y-%m-%d")
            assert f"created: {today_iso}" in disk_new

    def test_mcp_stage_note_writes_created_and_read_note_reports_timestamps(self, tmp_path: Path):
        vdir = tmp_path / "vault_mcp"
        (vdir / "concept").mkdir(parents=True)
        (vdir / "concept" / "con_base.md").write_text(
            "---\nid: con_base\ntitle: Base Note\ntype: concept\ncreated: 2026-04-01\n---\nBody\n",
            encoding="utf-8",
        )
        server = SchemarinMCPServer(vault_path=vdir)
        _rpc(server, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})

        r_read = _rpc(
            server,
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "read_note", "arguments": {"note_id": "con_base"}}},
        )["result"]
        payload = json.loads(r_read["content"][0]["text"])
        assert payload["created"] == "2026-04-01"
        assert payload["updated"] and len(payload["updated"]) == 19

        r_stage = _rpc(
            server,
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "stage_note",
                    "arguments": {"title": "Staged Created Check", "note_type": "concept", "body": "New body"},
                },
            },
        )["result"]
        staged_info = json.loads(r_stage["content"][0]["text"])
        staged_disk = (vdir / staged_info["path"]).read_text(encoding="utf-8")
        assert f"created: {datetime.now().strftime('%Y-%m-%d')}" in staged_disk

        # Ensure roundtrip dump_note_markdown omits created when created_explicit=False
        plain_note = Note(id="con_plain", title="Plain", mtime=1_760_000_000.0, created=1_760_000_000.0, created_explicit=False)
        assert "created:" not in dump_note_markdown(plain_note)


class TestPhase30MetaInfoUI:
    def test_meta_age_buckets_and_narrow_fallback(self):
        app = VaultApp(demo_vault())
        now = 1_800_000_000.0
        assert app._format_meta_rel_age(now - 20, now_ts=now) == "now"
        assert app._format_meta_rel_age(now - 1800, now_ts=now) == "30m"
        assert app._format_meta_rel_age(now - 7200, now_ts=now) == "2h"
        assert app._format_meta_rel_age(now - 12 * 86400, now_ts=now) == "12d"
        assert app._format_meta_rel_age(now - 90 * 86400, now_ts=now) == "3mo"
        assert app._format_meta_rel_age(now - 400 * 86400, now_ts=now) == "1y"

        # Wide width shows YYYY-MM-DD (age); narrow width drops (age) cleanly without wrapping
        n_12d = Note(
            id="con_age",
            title="Age Check",
            type="concept",
            governance="confirmed",
            mtime=time.time() - 12 * 86400,
            created=time.time() - 90 * 86400,
            created_explicit=True,
        )
        wide_txt = _render_meta_text(app._meta_text(n_12d, width=140), width=40)
        assert "(12d)" in wide_txt
        upd_line = next(ln for ln in wide_txt.splitlines() if ln.strip().startswith("Updated"))
        assert "(12d)" in upd_line

        narrow_txt = _render_meta_text(app._meta_text(n_12d, width=80), width=40)
        narrow_upd = next(ln for ln in narrow_txt.splitlines() if ln.strip().startswith("Updated"))
        expected_ymd = datetime.fromtimestamp(n_12d.mtime).strftime("%Y-%m-%d")
        assert expected_ymd in narrow_upd and "(12d)" not in narrow_upd

    @pytest.mark.asyncio
    async def test_notes_info_order_single_line_dark_light_and_readonly_click(self, tmp_path: Path):
        vdir = tmp_path / "vault_ui"
        (vdir / "concept").mkdir(parents=True)
        note_path = vdir / "concept" / "con_dates.md"
        note_path.write_text(
            "---\n"
            "id: con_dates\n"
            'title: "Timestamps UI Check"\n'
            "type: concept\n"
            "confidence: 0.92\n"
            "valence: 0.25\n"
            "half_life: 180\n"
            "governance: confirmed\n"
            "created: 2026-10-15\n"
            "---\nBody copy.\n",
            encoding="utf-8",
        )
        vault = load_vault(vdir)
        app = VaultApp(vault)

        async with app.run_test(size=(128, 38)) as pilot:
            app.open_note("con_dates")
            await pilot.pause(0.15)
            meta_w = app.query_one("#note-meta", Static)
            lines = [meta_w.render_line(y).text for y in range(meta_w.region.height)]

            labels = [ln[:11].strip() for ln in lines if ln[:11].strip()]
            assert "Degree" in labels and "Created" in labels and "Updated" in labels and "Commit" in labels
            assert labels.index("Degree") < labels.index("Created") < labels.index("Updated") < labels.index("Commit")

            c_idx = next(i for i, ln in enumerate(lines) if ln.startswith("Created"))
            u_idx = next(i for i, ln in enumerate(lines) if ln.startswith("Updated"))
            assert "2026-10-15" in lines[c_idx]
            today_ymd = datetime.fromtimestamp(vault.notes["con_dates"].mtime).strftime("%Y-%m-%d")
            assert today_ymd in lines[u_idx]
            assert "(now)" in lines[u_idx] or "(0m)" in lines[u_idx] or "m)" in lines[u_idx]
            # Strictly 1 line per date field (next label immediately follows)
            assert u_idx == c_idx + 1

            # Clicking Updated row is read-only (does not push History modal or alter screen_stack)
            assert len(app.screen_stack) == 1
            await pilot.click("#note-meta", offset=(14, u_idx))
            await pilot.pause(0.05)
            assert len(app.screen_stack) == 1

            # Light theme preserves visibility & same lines
            app.action_toggle_theme()
            await pilot.pause(0.1)
            lines_light = [meta_w.render_line(y).text for y in range(meta_w.region.height)]
            assert any("2026-10-15" in ln for ln in lines_light)
            assert any(today_ymd in ln for ln in lines_light)
