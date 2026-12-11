"""Agent-agnostic multi-round proof campaign orchestrator.

Replaces Hermes's Kanban dispatcher with pluggable CLI worker backends so any
MCP-capable coding agent (Antigravity, Claude Code, Codex, or a custom command)
can run autonomous multi-round Phase A (research + cross-model referee) and
Phase B (Lean 4 formalization) discovery campaigns.
"""

from __future__ import annotations

import logging
import os
import shlex
import shutil
import subprocess
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from . import store
from .events import emit_event

logger = logging.getLogger(__name__)


@dataclass
class WorkerResult:
    agent: str
    model: str
    exit_code: int
    stdout: str = ""
    stderr: str = ""
    worker_id: str = ""


@dataclass
class AgentBackend:
    """Builds a CLI invocation for a target coding agent."""

    name: str
    binary: str = ""
    custom_command: str = ""

    def resolve_binary(self) -> str:
        if self.binary:
            return self.binary
        defaults = {
            "claude": "claude",
            "codex": "codex",
            "antigravity": "agy",
        }
        return defaults.get(self.name, self.name)

    def build_command(
        self,
        prompt: str,
        *,
        prompt_file: Path,
        workdir: Path,
        model: str = "",
        blind: bool = False,
    ) -> list[str]:
        if self.name == "custom":
            if not self.custom_command.strip():
                raise ValueError("custom backend requires custom_command template")
            rendered = self.custom_command.format(
                prompt=prompt,
                prompt_file=str(prompt_file),
                workdir=str(workdir),
                model=model,
                blind="1" if blind else "0",
            )
            return shlex.split(rendered)

        exe = self.resolve_binary()
        if self.name == "claude":
            cmd = [exe, "-p", prompt, "--output-format", "text"]
            if model:
                cmd.extend(["--model", model])
            if blind:
                # Restrict strictly to proof-finder MCP tools (no web/browser/bash).
                cmd.extend(["--allowedTools", "mcp__proof-finder__*"])
            return cmd

        if self.name == "codex":
            cmd = [exe, "exec", prompt, "--cd", str(workdir)]
            if model:
                cmd.extend(["--model", model])
            if blind:
                cmd.extend(["--sandbox", "read-only"])
            return cmd

        if self.name == "antigravity":
            cmd = [exe, "chat", "--prompt", prompt]
            if model:
                cmd.extend(["--model", model])
            return cmd

        raise ValueError(f"Unsupported agent backend '{self.name}'. Use claude, codex, antigravity, or custom.")

    def run(
        self,
        prompt: str,
        *,
        workdir: Path,
        model: str = "",
        blind: bool = False,
        timeout_seconds: int = 1800,
        worker_id: str = "",
        extra_env: Optional[dict[str, str]] = None,
    ) -> WorkerResult:
        wid = worker_id or f"pf_{uuid.uuid4().hex[:10]}"
        workdir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", suffix=".md", prefix="pf_prompt_", delete=False, encoding="utf-8") as tf:
            tf.write(prompt)
            prompt_file = Path(tf.name)

        env = os.environ.copy()
        env["PROOF_FINDER_WORKER_ID"] = wid
        if blind:
            env["PROOF_FINDER_BLIND"] = "1"
        if extra_env:
            env.update(extra_env)

        try:
            cmd = self.build_command(
                prompt,
                prompt_file=prompt_file,
                workdir=workdir,
                model=model,
                blind=blind,
            )
            if self.name != "custom" and not shutil.which(cmd[0]):
                return WorkerResult(
                    agent=self.name,
                    model=model,
                    exit_code=127,
                    stderr=f"Agent binary '{cmd[0]}' not found on PATH.",
                    worker_id=wid,
                )
            proc = subprocess.run(
                cmd,
                cwd=str(workdir),
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
            )
            return WorkerResult(
                agent=self.name,
                model=model,
                exit_code=proc.returncode,
                stdout=proc.stdout or "",
                stderr=proc.stderr or "",
                worker_id=wid,
            )
        except subprocess.TimeoutExpired as exc:
            return WorkerResult(
                agent=self.name,
                model=model,
                exit_code=124,
                stdout=(exc.stdout or "") if isinstance(exc.stdout, str) else "",
                stderr=f"Worker timed out after {timeout_seconds}s",
                worker_id=wid,
            )
        finally:
            try:
                prompt_file.unlink(missing_ok=True)
            except Exception:
                pass


def compute_frontier_signature(project: dict[str, Any], *, phase: str = "direct") -> str:
    """Compact signature of open/proved lemmas (and manuscripts in research phase) for stall detection."""
    lemmas = project.get("lemmas") or []
    parts = [f"{l['name']}:{l['status']}" for l in sorted(lemmas, key=lambda x: x["name"])]
    if phase == "research":
        manuscripts = project.get("manuscripts") or []
        m_parts = [f"m{m['id']}:{m['status']}:v{m.get('version', 1)}" for m in manuscripts]
        return "|".join(parts + m_parts)
    return "|".join(parts)


def select_round_role(project: dict[str, Any], campaign: dict[str, Any], round_num: int) -> str:
    """Choose the role for this round based on campaign phase and manuscript state."""
    phase = str(campaign.get("phase") or "direct")
    if phase != "research":
        return "formalize"
    manuscripts = project.get("manuscripts") or []
    has_drafting = any(m.get("status") == "drafting" for m in manuscripts)
    has_referee = bool(campaign.get("referee_model") or campaign.get("referee_provider"))
    if has_drafting and has_referee and round_num % 2 == 0:
        return "referee"
    return "research"


def build_round_prompt(
    project: dict[str, Any],
    campaign: dict[str, Any],
    round_num: int,
    *,
    role: str = "formalize",
) -> str:
    """Build a self-contained, agent-agnostic prompt for a campaign round."""
    pid = project["id"]
    title = project.get("title") or pid
    blind = bool(project.get("blind"))
    c = project.get("lemma_counts") or {}
    open_lemmas = [l for l in (project.get("lemmas") or []) if l.get("status") not in {"proved", "disproved"}]
    hints = campaign.get("hints") or []

    lines = [
        f"# Proof Finder Campaign Round {round_num} [{role.upper()}]",
        f"- **Project:** `{pid}` ({title})",
        f"- **Phase:** `{campaign.get('phase', 'direct')}`",
        f"- **Progress:** {c.get('closed', 0)}/{c.get('total', 0)} lemmas closed "
        f"({c.get('open', 0)} open, {c.get('working', 0)} working, {c.get('disproved', 0)} disproved)",
        "",
        "## Ground Rules",
        "- Use ONLY the `proof-finder` MCP tools (`proof_status`, `lean_search`, `lean_check`, `lean_goal`, "
        "`math_python`, `proof_decompose`, `proof_submit_lemma`, `proof_submit_disproof`, `proof_record_attempt`, "
        "`proof_write_manuscript`, `proof_review_manuscript`, `proof_compile_blueprint`, `proof_verify`).",
        "- Never edit `Challenge.lean`, `comparator.json`, `lakefile.toml`, or `lake-manifest.json`.",
        "- Record failed or stalled approaches with `proof_record_attempt` so later rounds do not repeat dead ends.",
    ]

    if blind:
        lines.append(
            "- **BLIND MODE ACTIVE:** Do not search the web, consult external literature, or access the network. "
            "Solve strictly from mathematical reasoning, Mathlib (`lean_search`), and `math_python`."
        )
    elif project.get("description"):
        lines.extend(["", "## Problem Context", str(project["description"]).strip()])

    if hints:
        lines.extend(["", "## User / Campaign Hints"])
        for h in hints:
            lines.append(f"- {h}")

    if role == "research":
        lines.extend(
            [
                "",
                "## Objective (Phase A: Research & Manuscript Discovery)",
                f"1. Call `proof_status(project_id=\"{pid}\")` to read the frozen `Challenge.lean` and all prior attempts/manuscripts.",
                "2. Use `math_python` to test conjectures, check small cases, and search for counterexamples.",
                "3. Run targeted `lean_search` queries so your proof outline aligns with existing Mathlib lemmas.",
                "4. Write or revise a complete, gap-free proof manuscript via `proof_write_manuscript` with explicit "
                "quantitative bounds, `critical_bridge`, and a Lean blueprint outline (or submit a formal disproof via "
                "`proof_submit_disproof` if the conjecture is false).",
            ]
        )
    elif role == "referee":
        lines.extend(
            [
                "",
                "## Objective (Phase A: Adversarial Referee)",
                f"1. Call `proof_status(project_id=\"{pid}\")` and inspect all `drafting` manuscripts.",
                "2. Attack every lemma, bound, edge case, and `critical_bridge` using `math_python` counterexample searches.",
                "3. Call `proof_review_manuscript` with verdict `approved` (only if gap-free), `needs_revision`, or `refuted`, "
                "including a concrete step-by-step audit report.",
            ]
        )
    else:
        lines.extend(
            [
                "",
                "## Objective (Phase B: Lean 4 Formalization & Verification)",
                f"1. Call `proof_status(project_id=\"{pid}\")` to inspect the current lemma DAG and prior attempt lessons.",
                "2. If an approved manuscript exists and no blueprint modules are compiled yet, call `proof_compile_blueprint`.",
                "3. Target the highest-leverage open leaves using `lean_search`, `lean_check`, and `lean_goal`.",
                "4. Promote zero-sorry proofs with `proof_submit_lemma` (standard axioms only).",
                "5. Once the root theorem in `src/Main.lean` is promoted, call `proof_verify(project_id=..., mode=\"plain\")`.",
            ]
        )
        if open_lemmas:
            lines.extend(["", "### Open Lemmas"])
            for l in open_lemmas[:15]:
                lines.append(f"- `{l['name']}` ({l['status']}, attempts={l.get('attempts_count', 0)})")

    lines.extend(
        [
            "",
            "End your response with a concise summary: what closed, what obstructions remain, and the top 2 next angles.",
        ]
    )
    return "\n".join(lines)


@dataclass
class CampaignConfig:
    project_id: str
    agent: str = "claude"
    model: str = ""
    binary: str = ""
    custom_command: str = ""
    referee_agent: str = ""
    referee_model: str = ""
    referee_binary: str = ""
    phase: str = "direct"  # "direct" or "research"
    max_rounds: int = 10
    plateau_rounds: int = 3
    round_timeout_seconds: int = 1800
    falsification_track: bool = True
    hints: list[str] = field(default_factory=list)


def run_campaign(
    cfg: CampaignConfig,
    *,
    db_path: Optional[Path] = None,
    primary_backend: Optional[AgentBackend] = None,
    referee_backend: Optional[AgentBackend] = None,
) -> dict[str, Any]:
    """Run a multi-round autonomous proof campaign using any supported agent CLI."""
    project = store.get_project_detail(cfg.project_id, db_path=db_path)
    primary = primary_backend or AgentBackend(
        name=cfg.agent,
        binary=cfg.binary,
        custom_command=cfg.custom_command,
    )
    referee = referee_backend or (
        AgentBackend(
            name=cfg.referee_agent or cfg.agent,
            binary=cfg.referee_binary or cfg.binary,
            custom_command=cfg.custom_command,
        )
        if (cfg.referee_agent or cfg.referee_model)
        else primary
    )

    initial_hint = cfg.hints[0] if cfg.hints else ""
    campaign = store.create_campaign(
        project_id=cfg.project_id,
        max_rounds=cfg.max_rounds,
        board=f"cli:{cfg.agent}",
        assignee=cfg.model or cfg.agent,
        model_override=cfg.model,
        initial_hint=initial_hint,
        plateau_rounds=cfg.plateau_rounds,
        phase=cfg.phase,
        referee_model=cfg.referee_model,
        referee_provider=cfg.referee_agent,
        falsification_track=cfg.falsification_track,
        db_path=db_path,
    )
    campaign_id = campaign["id"]
    for extra_hint in cfg.hints[1:]:
        store.update_campaign(campaign_id, add_hint=extra_hint, db_path=db_path)
    emit_event("campaign_started", {"project_id": cfg.project_id, "campaign_id": campaign_id, "agent": cfg.agent})

    workdir = Path(project.get("workspace_path") or Path.cwd())
    if not workdir.is_dir():
        workdir = Path.cwd()

    stall_streak = 0
    last_exit_reason = "max_rounds_reached"

    for round_num in range(1, cfg.max_rounds + 1):
        project = store.get_project_detail(cfg.project_id, db_path=db_path)
        campaign = store.get_campaign(campaign_id, db_path=db_path) or {}
        if campaign.get("status") in {"paused", "stopped", "completed"}:
            last_exit_reason = f"campaign_{campaign['status']}"
            break

        # Stop if already verified or disproved
        v = project.get("latest_verification")
        if project.get("status") == "disproved":
            store.update_campaign(campaign_id, status="completed", last_error="disproved", finished=True, db_path=db_path)
            last_exit_reason = "disproved"
            break
        if v and v.get("status") == "accepted":
            store.update_campaign(campaign_id, status="completed", last_error="verified", finished=True, db_path=db_path)
            last_exit_reason = "verified"
            break

        role = select_round_role(project, campaign, round_num)
        backend = referee if role == "referee" else primary
        model = cfg.referee_model if role == "referee" else cfg.model
        closed_before = int((project.get("lemma_counts") or {}).get("closed") or 0)
        frontier_before = compute_frontier_signature(project, phase=str(campaign.get("phase") or "direct"))
        prompt = build_round_prompt(project, campaign, round_num, role=role)

        wid = f"{campaign_id}_r{round_num}"
        round_rec = store.record_campaign_round(
            campaign_id=campaign_id,
            project_id=cfg.project_id,
            round_num=round_num,
            kanban_task_id=wid,
            lemmas_closed_before=closed_before,
            frontier_before=frontier_before,
            status="running",
            db_path=db_path,
        )
        store.update_campaign(campaign_id, current_round=round_num, db_path=db_path)
        emit_event(
            "campaign_round_started",
            {"project_id": cfg.project_id, "campaign_id": campaign_id, "round_num": round_num, "role": role},
        )

        result = backend.run(
            prompt,
            workdir=workdir,
            model=model,
            blind=bool(project.get("blind")),
            timeout_seconds=cfg.round_timeout_seconds,
            worker_id=wid,
        )

        project_after = store.get_project_detail(cfg.project_id, db_path=db_path)
        closed_after = int((project_after.get("lemma_counts") or {}).get("closed") or 0)
        frontier_after = compute_frontier_signature(project_after, phase=str(campaign.get("phase") or "direct"))
        round_status = "completed" if result.exit_code == 0 else "failed"
        summary = (result.stdout or result.stderr or "").strip()[-1500:]
        store.update_campaign_round(
            round_rec["id"],
            status=round_status,
            summary=summary,
            lemmas_closed_after=closed_after,
            frontier_after=frontier_after,
            finished=True,
            db_path=db_path,
        )
        emit_event(
            "campaign_round_finished",
            {
                "project_id": cfg.project_id,
                "campaign_id": campaign_id,
                "round_num": round_num,
                "status": round_status,
                "exit_code": result.exit_code,
            },
        )

        if result.exit_code != 0:
            last_exit_reason = f"worker_failed_exit_{result.exit_code}"
            store.update_campaign(campaign_id, status="paused", last_error=last_exit_reason, db_path=db_path)
            break

        # Advance Phase A -> Phase B automatically if a manuscript was approved
        if campaign.get("phase") == "research":
            manuscripts = project_after.get("manuscripts") or []
            if any(m.get("status") == "approved" for m in manuscripts):
                store.update_campaign(campaign_id, phase="direct", db_path=db_path)
                stall_streak = 0
                continue

        if frontier_after == frontier_before:
            stall_streak += 1
        else:
            stall_streak = 0

        if cfg.plateau_rounds > 0 and stall_streak >= cfg.plateau_rounds:
            last_exit_reason = f"frontier_plateau_{stall_streak}_rounds"
            store.update_campaign(campaign_id, status="paused", last_error=last_exit_reason, db_path=db_path)
            break
    else:
        store.update_campaign(campaign_id, status="completed", last_error=last_exit_reason, finished=True, db_path=db_path)

    return store.get_campaign(campaign_id, db_path=db_path) or {}
