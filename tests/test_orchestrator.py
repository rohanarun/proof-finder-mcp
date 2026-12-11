from __future__ import annotations

from pathlib import Path

from proof_finder_mcp import store
from proof_finder_mcp.orchestrator import (
    AgentBackend,
    CampaignConfig,
    WorkerResult,
    build_round_prompt,
    compute_frontier_signature,
    run_campaign,
    select_round_role,
)


def test_backend_command_builders(tmp_path: Path) -> None:
    pf = tmp_path / "prompt.md"
    pf.write_text("hello", encoding="utf-8")

    claude_cmd = AgentBackend("claude").build_command("solve", prompt_file=pf, workdir=tmp_path, model="sonnet", blind=True)
    assert claude_cmd[0] == "claude"
    assert "--model" in claude_cmd and "sonnet" in claude_cmd
    assert "--allowedTools" in claude_cmd and "mcp__proof-finder__*" in claude_cmd

    codex_cmd = AgentBackend("codex").build_command("solve", prompt_file=pf, workdir=tmp_path, model="o3", blind=True)
    assert codex_cmd[:2] == ["codex", "exec"]
    assert "--sandbox" in codex_cmd and "read-only" in codex_cmd

    agy_cmd = AgentBackend("antigravity").build_command("solve", prompt_file=pf, workdir=tmp_path, model="gemini")
    assert agy_cmd[:2] == ["agy", "chat"]

    custom_cmd = AgentBackend("custom", custom_command="my-cli --file {prompt_file} --blind {blind}").build_command(
        "solve", prompt_file=pf, workdir=tmp_path, blind=True
    )
    assert custom_cmd == ["my-cli", "--file", str(pf), "--blind", "1"]


def test_blind_prompt_hides_description() -> None:
    project = {
        "id": "demo",
        "title": "Demo",
        "description": "SECRET SOLUTION",
        "blind": True,
        "lemma_counts": {"closed": 0, "total": 1, "open": 1, "working": 0, "disproved": 0},
        "lemmas": [{"name": "demo_thm", "status": "open", "attempts_count": 0}],
    }
    prompt = build_round_prompt(project, {"phase": "direct", "hints": []}, 1, role="formalize")
    assert "SECRET SOLUTION" not in prompt
    assert "BLIND MODE ACTIVE" in prompt


def test_campaign_plateau_and_role_selection() -> None:
    store.create_project(
        project_id="camp-test",
        title="Campaign Test",
        description="",
        workspace_path="/tmp/camp-test",
        runner_mode="local",
        wsl_distro="",
        challenge_sha256="sha",
        theorem_names=["t"],
        root_lemmas=[{"name": "t", "statement": "theorem t : True"}],
    )

    calls: list[tuple[str, str]] = []

    class FakeBackend(AgentBackend):
        def run(self, prompt: str, **kwargs) -> WorkerResult:
            calls.append((self.name, kwargs.get("worker_id", "")))
            return WorkerResult(agent=self.name, model="fake", exit_code=0, stdout="attempted round")

    cfg = CampaignConfig(
        project_id="camp-test",
        agent="claude",
        max_rounds=5,
        plateau_rounds=2,
    )
    result = run_campaign(cfg, primary_backend=FakeBackend("claude"))
    assert result["status"] == "paused"
    assert result["last_error"] == "frontier_plateau_2_rounds"
    assert len(calls) == 2

    proj = store.get_project_detail("camp-test")
    assert compute_frontier_signature(proj) == "t:open"
    assert select_round_role(proj, {"phase": "research", "referee_model": "o3"}, 1) == "research"
