"""Tests for Phase 22 Safe Built-In MCP Server (JSON-RPC 2.0 over stdio)."""
from __future__ import annotations

import io
import json
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from schemarin.cli import main as cli_main
from schemarin.mcp_server import SchemarinMCPServer, build_mcp_client_config
from schemarin.model import load_vault


def _create_mcp_vault(root: Path) -> Path:
    (root / "concept").mkdir(parents=True, exist_ok=True)
    (root / "entity").mkdir(parents=True, exist_ok=True)
    (root / "_staging").mkdir(parents=True, exist_ok=True)

    (root / "entity" / "ent_alpha.md").write_text(
        "---\n"
        "id: ent_alpha\n"
        'title: "Alpha System"\n'
        "type: entity\n"
        "confidence: 0.92\n"
        "governance: confirmed\n"
        "tags: [core, systems]\n"
        "---\n\n"
        "Alpha interacts with [[con_epistemic]] (uses, 0.85) and [[con_missing]] (cites, 0.40).\n\n"
        "- [c1] Alpha maintains monotonic invariants (active, conf: 0.92, src: ep_01)\n",
        encoding="utf-8",
    )
    (root / "concept" / "con_epistemic.md").write_text(
        "---\n"
        "id: con_epistemic\n"
        'title: "Epistemic Grounding"\n'
        "type: concept\n"
        "confidence: 0.88\n"
        "governance: confirmed\n"
        "tags: [epistemic]\n"
        "---\n\n"
        "Claims require provenance and explicit confidence.\n",
        encoding="utf-8",
    )
    (root / "_staging" / "clm_draft_one.md").write_text(
        "---\n"
        "id: clm_draft_one\n"
        'title: "Draft Claim One"\n'
        "type: claim\n"
        "confidence: 0.55\n"
        "governance: staging\n"
        "tags: [inbox]\n"
        "---\n\n"
        "Draft hypothesis pointing to [[ent_alpha]] (tests, 0.70).\n"
        "- [c1] Needs human verification (pending, conf: 0.55, src: ep_02)\n",
        encoding="utf-8",
    )
    return root


def _rpc(server: SchemarinMCPServer, req: dict) -> dict | None:
    return server.handle_message(req)


class TestMCPProtocolAndReadTools:
    def test_stdio_stream_framing_notifications_and_errors(self, tmp_path: Path):
        vdir = _create_mcp_vault(tmp_path / "vault")
        server = SchemarinMCPServer(vault_path=vdir)

        requests = [
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}}),
            # Notification MUST NOT produce any response line
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "ping"}),
            "{malformed json",
            json.dumps({"jsonrpc": "2.0", "id": 3, "method": "unknown/method"}),
        ]
        in_buf = io.StringIO("\n".join(requests) + "\n")
        out_buf = io.StringIO()
        rc = server.serve(in_stream=in_buf, out_stream=out_buf)
        assert rc == 0

        lines = [json.loads(line) for line in out_buf.getvalue().splitlines() if line.strip()]
        # Expect 4 responses (notification skipped cleanly)
        assert [r["id"] for r in lines] == [1, 2, None, 3]
        assert lines[0]["result"]["protocolVersion"] == "2025-03-26"
        assert lines[0]["result"]["serverInfo"]["name"] == "schemarin-mcp"
        assert lines[1]["result"] == {}
        assert lines[2]["error"]["code"] == -32700
        assert lines[3]["error"]["code"] == -32601

    def test_all_read_tools_and_resources(self, tmp_path: Path):
        vdir = _create_mcp_vault(tmp_path / "vault")
        server = SchemarinMCPServer(vault_path=vdir)

        tlist = _rpc(server, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]
        names = {t["name"] for t in tlist}
        assert {
            "search_vault",
            "read_note",
            "list_notes",
            "get_neighborhood",
            "vault_health",
            "list_staging",
            "stage_note",
            "preview_refactor",
        } <= names

        # 1. search_vault (mode=auto falls back cleanly to lexical FTS5 with 0 HTTP)
        res = _rpc(
            server,
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "search_vault", "arguments": {"query": "monotonic invariants"}},
            },
        )["result"]
        assert res["isError"] is False
        sdata = json.loads(res["content"][0]["text"])
        assert sdata["mode"] == "lexical"
        assert any(r["id"] == "ent_alpha" for r in sdata["results"])

        # Explicit mode=semantic fails loud when unconfigured
        bad_sem = _rpc(
            server,
            {
                "jsonrpc": "2.0",
                "id": 20,
                "method": "tools/call",
                "params": {"name": "search_vault", "arguments": {"query": "alpha", "mode": "semantic"}},
            },
        )["result"]
        assert bad_sem["isError"] is True

        # 2. read_note
        r_note = _rpc(
            server,
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "read_note", "arguments": {"note_id": "ent_alpha"}},
            },
        )["result"]
        ndata = json.loads(r_note["content"][0]["text"])
        assert ndata["id"] == "ent_alpha"
        assert "con_missing" in ndata["broken_links"]
        assert ndata["claims"][0]["status"] == "active"

        # 3. list_notes
        l_res = _rpc(
            server,
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "list_notes", "arguments": {"tag": "epistemic"}},
            },
        )["result"]
        ldata = json.loads(l_res["content"][0]["text"])
        assert [n["id"] for n in ldata["notes"]] == ["con_epistemic"]

        # 4. get_neighborhood
        g_res = _rpc(
            server,
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "get_neighborhood", "arguments": {"note_id": "ent_alpha", "depth": 1}},
            },
        )["result"]
        gdata = json.loads(g_res["content"][0]["text"])
        assert {n["id"] for n in gdata["nodes"]} >= {"ent_alpha", "con_epistemic"}
        assert "graph LR" in gdata["mermaid"]

        # 5. vault_health & 6. list_staging
        hdata = json.loads(
            _rpc(
                server,
                {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "vault_health", "arguments": {}}},
            )["result"]["content"][0]["text"]
        )
        assert hdata["notes_count"] == 3
        assert any(b["target"] == "con_missing" for b in hdata["broken_links"])

        st_data = json.loads(
            _rpc(
                server,
                {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "list_staging", "arguments": {}}},
            )["result"]["content"][0]["text"]
        )
        assert st_data["count"] == 1 and st_data["staging"][0]["id"] == "clm_draft_one"

        # 7. preview_refactor is purely read-only
        ref_data = json.loads(
            _rpc(
                server,
                {
                    "jsonrpc": "2.0",
                    "id": 8,
                    "method": "tools/call",
                    "params": {
                        "name": "preview_refactor",
                        "arguments": {"action": "rename_id", "old_id": "con_epistemic", "new_id": "con_grounded"},
                    },
                },
            )["result"]["content"][0]["text"]
        )
        assert ref_data["affected_files"] == 2
        assert (vdir / "concept" / "con_epistemic.md").exists()  # Untouched on disk

        # 8. Resources list & read
        rlist = _rpc(server, {"jsonrpc": "2.0", "id": 9, "method": "resources/list"})["result"]["resources"]
        assert any(r["uri"] == "schemarin://vault/summary" for r in rlist)
        rread = _rpc(
            server,
            {"jsonrpc": "2.0", "id": 10, "method": "resources/read", "params": {"uri": "schemarin://note/ent_alpha"}},
        )["result"]
        assert "Alpha maintains monotonic invariants" in rread["contents"][0]["text"]


class TestMCPGovernanceAndSecurity:
    def test_stage_note_quarantine_and_security_boundaries(self, tmp_path: Path):
        vdir = _create_mcp_vault(tmp_path / "vault")
        server = SchemarinMCPServer(vault_path=vdir)

        # 1. Rejects path traversal attempts
        for bad_id in ("../escape", "sub/nested", "back\\slash", "bad space"):
            err_res = _rpc(
                server,
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {
                        "name": "stage_note",
                        "arguments": {"title": "Evil", "body": "Nope", "note_id": bad_id},
                    },
                },
            )["result"]
            assert err_res["isError"] is True

        # 2. Rejects overwriting confirmed notes outside _staging/
        prot_res = _rpc(
            server,
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "stage_note",
                    "arguments": {
                        "title": "Hijack Alpha",
                        "body": "Overwrite attempt",
                        "note_id": "ent_alpha",
                        "overwrite_staging": True,
                    },
                },
            },
        )["result"]
        assert prot_res["isError"] is True
        assert "Refusing to modify active/confirmed note" in prot_res["content"][0]["text"]

        # 3. Valid stage_note creates _staging/<id>.md with forced governance: staging & pending claims
        ok_res = _rpc(
            server,
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "stage_note",
                    "arguments": {
                        "title": "Agent Insight",
                        "note_type": "concept",
                        "body": "Synthesized link between subsystems.",
                        "tags": ["ai-draft", "#synthesis"],
                        "links": [{"target": "ent_alpha", "relation": "extends", "weight": 0.85}],
                        "claims": [{"text": "Draft observation from agent", "confidence": 0.72, "source": "mcp_session"}],
                    },
                },
            },
        )["result"]
        assert ok_res["isError"] is False
        staged_payload = json.loads(ok_res["content"][0]["text"])
        nid = staged_payload["note_id"]
        assert nid == "con_agent_insight"
        dest = vdir / "_staging" / f"{nid}.md"
        assert dest.exists()

        reloaded = load_vault(vdir)
        staged_note = reloaded.notes[nid]
        assert staged_note.group == "_staging"
        assert staged_note.governance == "staging"
        assert staged_note.claims[0].status == "pending"

        # 4. Existing _staging file blocked unless overwrite_staging=True
        dup_res = _rpc(
            server,
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "stage_note",
                    "arguments": {"title": "Agent Insight", "note_type": "concept", "body": "v2"},
                },
            },
        )["result"]
        assert dup_res["isError"] is True

        ov_res = _rpc(
            server,
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {
                    "name": "stage_note",
                    "arguments": {
                        "title": "Agent Insight",
                        "note_type": "concept",
                        "body": "v2 updated",
                        "overwrite_staging": True,
                    },
                },
            },
        )["result"]
        assert ov_res["isError"] is False
        assert "v2 updated" in dest.read_text(encoding="utf-8")

    def test_read_only_mode_and_cli_print_config(self, tmp_path: Path, capsys):
        vdir = _create_mcp_vault(tmp_path / "vault")
        ro_server = SchemarinMCPServer(vault_path=vdir, read_only=True)

        ro_tools = {
            t["name"]
            for t in _rpc(ro_server, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]
        }
        assert "stage_note" not in ro_tools

        denied = _rpc(
            ro_server,
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "stage_note", "arguments": {"title": "New", "body": "Blocked"}},
            },
        )["result"]
        assert denied["isError"] is True
        assert "--read-only" in denied["content"][0]["text"]

        rc = cli_main(["mcp", "--vault", str(vdir), "--read-only", "--print-config"])
        assert rc == 0
        cfg = json.loads(capsys.readouterr().out)
        srv = cfg["mcpServers"]["schemarin"]
        assert "--read-only" in srv["args"]
        assert str(vdir.resolve()) in srv["args"]
        assert cfg == build_mcp_client_config(vault_path=vdir, read_only=True)
