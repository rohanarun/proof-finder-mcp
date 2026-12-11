from __future__ import annotations

import json
from pathlib import Path

from proof_finder_mcp import cli, store


def test_install_for_all_agents(tmp_path: Path) -> None:
    actions = cli.install_for_target("all", home=tmp_path)
    assert len(actions) == 6

    # Antigravity
    agy_cfg = json.loads((tmp_path / ".gemini" / "antigravity" / "mcp_config.json").read_text(encoding="utf-8"))
    assert "proof-finder" in agy_cfg["mcpServers"]
    assert (tmp_path / ".gemini" / "antigravity" / "skills" / "proof-worker" / "SKILL.md").is_file()

    # Claude Code
    claude_cfg = json.loads((tmp_path / ".claude.json").read_text(encoding="utf-8"))
    assert "proof-finder" in claude_cfg["mcpServers"]
    assert (tmp_path / ".claude" / "skills" / "proof-worker" / "SKILL.md").is_file()

    # Codex
    codex_toml = (tmp_path / ".codex" / "config.toml").read_text(encoding="utf-8")
    assert "[mcp_servers.proof-finder]" in codex_toml
    assert (tmp_path / ".codex" / "skills" / "proof-worker" / "SKILL.md").is_file()


def test_cli_projects_and_status(capsys) -> None:
    assert cli.main(["projects"]) == 0
    assert "No proof projects yet" in capsys.readouterr().out

    store.create_project(
        project_id="cli-demo",
        title="CLI Demo",
        description="",
        workspace_path="/tmp/cli-demo",
        runner_mode="local",
        wsl_distro="",
        challenge_sha256="sha",
        theorem_names=["cli_thm"],
        root_lemmas=[{"name": "cli_thm", "statement": "theorem cli_thm : True"}],
    )
    assert cli.main(["status", "cli-demo"]) == 0
    out = capsys.readouterr().out
    assert "CLI Demo (cli-demo)" in out
    assert "cli_thm" in out
