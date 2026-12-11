"""Unified CLI for proof-finder-mcp.

Commands:
  proof-finder serve                 Run the MCP server (stdio)
  proof-finder install               Install MCP config + proof-worker skill for Antigravity, Claude Code, or Codex
  proof-finder env [--setup]         Check Lean 4 / Mathlib / Python environment (or start Mathlib bootstrap)
  proof-finder projects              List all proof projects
  proof-finder status <slug>         Show detailed status for a project
  proof-finder campaign start <slug> Run an autonomous multi-round campaign with claude/codex/antigravity/custom
  proof-finder dashboard             Start the standalone FastAPI web dashboard
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any, Optional

from . import __version__, store
from .mcp_server import _load_skill_markdown, serve_stdio
from .orchestrator import CampaignConfig, run_campaign
from .runner import LeanRunner, load_runner_config


def _mcp_server_command() -> tuple[str, list[str]]:
    """Return the best command + args to launch proof-finder-mcp from an MCP client."""
    sibling = Path(sys.executable).resolve().parent / "proof-finder-mcp"
    if sibling.is_file():
        return str(sibling), []
    exe = shutil.which("proof-finder-mcp")
    if exe:
        return exe, []
    return sys.executable, ["-m", "proof_finder_mcp.mcp_server"]


def _install_skill(dest_dir: Path, *, dry_run: bool = False) -> Path:
    target = dest_dir / "proof-worker" / "SKILL.md"
    if not dry_run:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(_load_skill_markdown(), encoding="utf-8")
    return target


def _upsert_json_mcp_config(config_path: Path, server_entry: dict[str, Any], *, dry_run: bool = False) -> Path:
    data: dict[str, Any] = {}
    if config_path.is_file():
        try:
            loaded = json.loads(config_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except Exception:
            pass
    servers = data.setdefault("mcpServers", {})
    if not isinstance(servers, dict):
        servers = {}
        data["mcpServers"] = servers
    servers["proof-finder"] = server_entry
    if not dry_run:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return config_path


def _upsert_codex_toml(config_path: Path, cmd: str, args: list[str], *, dry_run: bool = False) -> Path:
    section_header = "[mcp_servers.proof-finder]"
    args_toml = ", ".join(json.dumps(a) for a in args)
    block = f"\n{section_header}\ncommand = {json.dumps(cmd)}\nargs = [{args_toml}]\n"
    existing = config_path.read_text(encoding="utf-8") if config_path.is_file() else ""
    if section_header in existing:
        return config_path
    if not dry_run:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(existing.rstrip() + "\n" + block, encoding="utf-8")
    return config_path


def install_for_target(target: str, *, dry_run: bool = False, home: Optional[Path] = None) -> list[str]:
    """Install MCP server registration and proof-worker SKILL.md for a target agent."""
    base_home = home or Path.home()
    cmd, args = _mcp_server_command()
    entry = {"command": cmd, "args": args}
    actions: list[str] = []

    targets = ["antigravity", "claude", "codex"] if target == "all" else [target]
    for t in targets:
        if t == "antigravity":
            mcp_path = _upsert_json_mcp_config(
                base_home / ".gemini" / "antigravity" / "mcp_config.json",
                entry,
                dry_run=dry_run,
            )
            skill_path = _install_skill(base_home / ".gemini" / "antigravity" / "skills", dry_run=dry_run)
            actions.append(f"[antigravity] MCP config -> {mcp_path}")
            actions.append(f"[antigravity] Skill      -> {skill_path}")
        elif t == "claude":
            mcp_path = _upsert_json_mcp_config(
                base_home / ".claude.json",
                entry,
                dry_run=dry_run,
            )
            skill_path = _install_skill(base_home / ".claude" / "skills", dry_run=dry_run)
            actions.append(f"[claude]      MCP config -> {mcp_path}")
            actions.append(f"[claude]      Skill      -> {skill_path}")
        elif t == "codex":
            mcp_path = _upsert_codex_toml(
                base_home / ".codex" / "config.toml",
                cmd,
                args,
                dry_run=dry_run,
            )
            skill_path = _install_skill(base_home / ".codex" / "skills", dry_run=dry_run)
            actions.append(f"[codex]       MCP config -> {mcp_path}")
            actions.append(f"[codex]       Skill      -> {skill_path}")
        else:
            raise ValueError(f"Unknown install target: {t}")
    return actions


def _cmd_projects() -> int:
    projects = store.list_projects()
    if not projects:
        print("No proof projects yet. Create one via the MCP tool `proof_create_project`.")
        return 0
    for p in projects:
        c = p["lemma_counts"]
        v = p.get("latest_verification")
        v_str = v["status"] if v else "unverified"
        print(f"- {p['id']}: {p['title']} [{p['status']}] {c['closed']}/{c['total']} lemmas · comparator={v_str}")
    return 0


def _cmd_status(project_id: str) -> int:
    try:
        detail = store.get_project_detail(project_id, attempts_limit=10)
    except KeyError:
        print(f"No proof project named '{project_id}'.", file=sys.stderr)
        return 1
    c = detail["lemma_counts"]
    v = detail.get("latest_verification")
    v_line = f"{v['status']} ({v['mode']}, kernels={', '.join(v['kernels']) or 'none'})" if v else "not run"
    print(f"{detail['title']} ({detail['id']}) — {detail['status']}")
    print(f"Lemmas: {c['closed']}/{c['total']} closed ({c['open']} open, {c['working']} working, {c['disproved']} disproved)")
    print(f"Comparator: {v_line}")
    for lemma in detail["lemmas"][:20]:
        ax = ", ".join(lemma["axioms"]) if lemma["axioms"] else "-"
        print(f"  - [{lemma['status']}] {lemma['name']} (attempts={lemma['attempts_count']}, axioms={ax})")
    return 0


def _cmd_env(setup: bool, seed_from: str, toolchain: str) -> int:
    runner = LeanRunner(load_runner_config())
    if setup:
        res = runner.start_base_setup(
            seed_from=seed_from or None,
            lean_toolchain=toolchain or runner.config.lean_toolchain,
        )
        print(json.dumps(res, indent=2))
        return 0
    print(json.dumps(runner.probe_environment(), indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="proof-finder",
        description="Universal Lean 4 theorem proving MCP server & multi-agent orchestrator.",
    )
    parser.add_argument("--version", action="version", version=f"proof-finder-mcp {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_serve = sub.add_parser("serve", help="Run the MCP server over stdio.")
    p_serve.add_argument("--blind", action="store_true", help="Strip project descriptions for blind evaluation workers.")

    p_install = sub.add_parser("install", help="Install MCP config and proof-worker skill for an agent.")
    p_install.add_argument(
        "--target",
        choices=["antigravity", "claude", "codex", "all"],
        default="all",
        help="Target agent(s) to configure (default: all).",
    )
    p_install.add_argument("--dry-run", action="store_true", help="Show what would be written without modifying files.")

    p_env = sub.add_parser("env", help="Probe Lean 4 / Mathlib environment or bootstrap Mathlib base.")
    p_env.add_argument("--setup", action="store_true", help="Start bootstrapping the reusable Mathlib base workspace.")
    p_env.add_argument("--seed-from", default="", help="Optional existing Lean/Mathlib project path to seed from.")
    p_env.add_argument("--toolchain", default="", help="Lean toolchain version override.")

    sub.add_parser("projects", help="List all proof-finder projects.")

    p_status = sub.add_parser("status", help="Show lemma DAG and verification status for a project.")
    p_status.add_argument("project_id", help="Project slug.")

    p_dash = sub.add_parser("dashboard", help="Run the standalone FastAPI web dashboard.")
    p_dash.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1).")
    p_dash.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765).")

    p_camp = sub.add_parser("campaign", help="Run an autonomous multi-round proof campaign.")
    camp_sub = p_camp.add_subparsers(dest="campaign_cmd", required=True)
    p_cstart = camp_sub.add_parser("start", help="Start a multi-round proof campaign.")
    p_cstart.add_argument("project_id", help="Project slug.")
    p_cstart.add_argument("--agent", choices=["claude", "codex", "antigravity", "custom"], default="claude")
    p_cstart.add_argument("--model", default="", help="Primary worker model override.")
    p_cstart.add_argument("--binary", default="", help="Override path to agent CLI binary.")
    p_cstart.add_argument("--custom-command", default="", help="Command template for --agent custom.")
    p_cstart.add_argument("--referee-agent", default="", help="Optional cross-model referee agent (claude/codex/antigravity/custom).")
    p_cstart.add_argument("--referee-model", default="", help="Optional cross-model referee model.")
    p_cstart.add_argument("--phase", choices=["direct", "research"], default="direct")
    p_cstart.add_argument("--max-rounds", type=int, default=10)
    p_cstart.add_argument("--plateau-rounds", type=int, default=3)
    p_cstart.add_argument("--timeout", type=int, default=1800, help="Per-round timeout in seconds.")
    p_cstart.add_argument("--hint", action="append", default=[], help="Optional hint (repeatable).")

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "serve":
        serve_stdio(blind=bool(args.blind))
        return 0

    if args.command == "install":
        actions = install_for_target(args.target, dry_run=bool(args.dry_run))
        prefix = "[dry-run] " if args.dry_run else ""
        for line in actions:
            print(f"{prefix}{line}")
        return 0

    if args.command == "env":
        return _cmd_env(setup=bool(args.setup), seed_from=args.seed_from, toolchain=args.toolchain)

    if args.command == "projects":
        return _cmd_projects()

    if args.command == "status":
        return _cmd_status(args.project_id)

    if args.command == "dashboard":
        from .dashboard import serve_dashboard

        serve_dashboard(host=args.host, port=args.port)
        return 0

    if args.command == "campaign" and args.campaign_cmd == "start":
        cfg = CampaignConfig(
            project_id=args.project_id,
            agent=args.agent,
            model=args.model,
            binary=args.binary,
            custom_command=args.custom_command,
            referee_agent=args.referee_agent,
            referee_model=args.referee_model,
            phase=args.phase,
            max_rounds=args.max_rounds,
            plateau_rounds=args.plateau_rounds,
            round_timeout_seconds=args.timeout,
            hints=list(args.hint or []),
        )
        result = run_campaign(cfg)
        print(json.dumps(result, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
