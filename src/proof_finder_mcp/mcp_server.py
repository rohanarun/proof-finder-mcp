"""Model Context Protocol (MCP) server exposing all Proof Finder Lean 4 tools.

Works with any MCP-compatible agent: Antigravity, Claude Code, Codex, Cursor,
OpenCode, etc. Exposes all 15 core tools from ``pf_tools.TOOL_SPECS`` plus
``proof_list_projects`` and ``proof_environment``, along with MCP resources
and the ``proof-worker`` prompt.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from pathlib import Path
from typing import Any, Callable

import mcp.types as types
from mcp.server import Server
from mcp.server.stdio import stdio_server

from . import __version__, pf_tools, store
from .runner import LeanRunner, load_runner_config

logger = logging.getLogger(__name__)


def _handle_list_projects(args: dict[str, Any], **kwargs: Any) -> str:
    projects = store.list_projects()
    return json.dumps({"projects": projects, "count": len(projects)}, ensure_ascii=False)


def _handle_environment(args: dict[str, Any], **kwargs: Any) -> str:
    runner = LeanRunner(load_runner_config())
    if args.get("start_setup"):
        seed_from = str(args.get("seed_from") or "").strip() or None
        toolchain = str(args.get("lean_toolchain") or "").strip() or runner.config.lean_toolchain
        res = runner.start_base_setup(seed_from=seed_from, lean_toolchain=toolchain)
        return json.dumps(res, ensure_ascii=False)
    env = runner.probe_environment()
    return json.dumps(env, ensure_ascii=False)


EXTRA_TOOL_SPECS: list[tuple[str, dict[str, Any], Callable[..., str]]] = [
    (
        "proof_list_projects",
        {
            "name": "proof_list_projects",
            "description": "List all Lean 4 proof-finder projects with lemma counts and latest comparator verification status.",
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
        _handle_list_projects,
    ),
    (
        "proof_environment",
        {
            "name": "proof_environment",
            "description": (
                "Inspect the local/WSL Lean 4 environment (lean, lake, elan, Mathlib template, rg, bwrap, python math packages). "
                "Pass start_setup=true to bootstrap the reusable Mathlib base workspace in the background."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "start_setup": {
                        "type": "boolean",
                        "description": "When true, start bootstrapping the Mathlib base workspace.",
                    },
                    "seed_from": {
                        "type": "string",
                        "description": "Optional path to an existing Lean/Mathlib project to seed from.",
                    },
                    "lean_toolchain": {
                        "type": "string",
                        "description": "Optional Lean 4 toolchain tag (e.g. leanprover/lean4:v4.35.0).",
                    },
                },
            },
        },
        _handle_environment,
    ),
]


def get_all_tool_specs() -> list[tuple[str, dict[str, Any], Callable[..., str]]]:
    return [*pf_tools.TOOL_SPECS, *EXTRA_TOOL_SPECS]


def _load_skill_markdown() -> str:
    """Load the bundled proof-worker SKILL.md."""
    candidates = [
        Path(__file__).resolve().parent / "skills" / "proof-worker" / "SKILL.md",
        Path(__file__).resolve().parents[2] / "skills" / "proof-worker" / "SKILL.md",
    ]
    for p in candidates:
        if p.is_file():
            return p.read_text(encoding="utf-8")
    return "Proof Worker skill file not found."


def _sanitize_blind_result(tool_name: str, result_str: str) -> str:
    """In blind mode, strip project.description so external hints cannot leak to workers."""
    if tool_name not in {"proof_status", "proof_list_projects"}:
        return result_str
    try:
        data = json.loads(result_str)
    except Exception:
        return result_str
    if isinstance(data, dict):
        if "description" in data:
            data["description"] = ""
        if isinstance(data.get("project"), dict) and "description" in data["project"]:
            data["project"]["description"] = ""
        if isinstance(data.get("projects"), list):
            for p in data["projects"]:
                if isinstance(p, dict) and "description" in p:
                    p["description"] = ""
        return json.dumps(data, ensure_ascii=False)
    return result_str


def create_server(*, blind: bool = False) -> Server:
    """Create and configure the MCP Server instance (compatible with mcp>=2.0)."""
    all_specs = get_all_tool_specs()
    handlers: dict[str, Callable[..., str]] = {name: handler for name, _, handler in all_specs}
    mcp_tools = [
        types.Tool(
            name=name,
            description=str(schema.get("description") or ""),
            inputSchema=schema.get("parameters") or {"type": "object", "properties": {}},
        )
        for name, schema, _ in all_specs
    ]

    async def on_list_tools(_ctx: Any, _params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=mcp_tools)

    async def on_call_tool(_ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        name = params.name
        handler = handlers.get(name)
        if handler is None:
            payload = json.dumps({"error": f"Unknown tool: {name}"}, ensure_ascii=False)
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=payload)],
                isError=True,
            )

        args = dict(params.arguments or {})
        try:
            raw = await asyncio.to_thread(handler, args)
        except Exception as exc:
            logger.exception("Tool %s raised an unexpected error", name)
            raw = json.dumps({"error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False)

        if blind or os.environ.get("PROOF_FINDER_BLIND", "").strip() in {"1", "true", "yes"}:
            raw = _sanitize_blind_result(name, raw)

        return types.CallToolResult(content=[types.TextContent(type="text", text=raw)])

    async def on_list_resources(_ctx: Any, _params: Any) -> types.ListResourcesResult:
        return types.ListResourcesResult(
            resources=[
                types.Resource(
                    uri="proof-finder://projects",
                    name="Proof Finder Projects",
                    description="Live JSON summary of all proof-finder projects, lemma counts, and verification status.",
                    mimeType="application/json",
                ),
                types.Resource(
                    uri="proof-finder://skill/proof-worker",
                    name="Proof Worker Skill",
                    description="Recommended Lean 4 proving workflow and ground rules for autonomous proof workers.",
                    mimeType="text/markdown",
                ),
            ]
        )

    async def on_read_resource(_ctx: Any, params: types.ReadResourceRequestParams) -> types.ReadResourceResult:
        uri_str = str(params.uri)
        if uri_str == "proof-finder://projects":
            projects = await asyncio.to_thread(store.list_projects)
            raw = json.dumps({"projects": projects}, ensure_ascii=False, indent=2)
            if blind or os.environ.get("PROOF_FINDER_BLIND", "").strip() in {"1", "true", "yes"}:
                raw = _sanitize_blind_result("proof_list_projects", raw)
            return types.ReadResourceResult(
                contents=[types.TextResourceContents(uri=uri_str, mimeType="application/json", text=raw)]
            )
        if uri_str == "proof-finder://skill/proof-worker":
            return types.ReadResourceResult(
                contents=[
                    types.TextResourceContents(
                        uri=uri_str,
                        mimeType="text/markdown",
                        text=_load_skill_markdown(),
                    )
                ]
            )
        raise ValueError(f"Unknown resource URI: {uri_str}")

    async def on_list_prompts(_ctx: Any, _params: Any) -> types.ListPromptsResult:
        return types.ListPromptsResult(
            prompts=[
                types.Prompt(
                    name="proof-worker",
                    description="Load the Lean 4 Proof Worker ground rules and multi-phase discovery workflow.",
                    arguments=[
                        types.PromptArgument(
                            name="project_id",
                            description="Optional proof project slug to include in the prompt.",
                            required=False,
                        )
                    ],
                )
            ]
        )

    async def on_get_prompt(_ctx: Any, params: types.GetPromptRequestParams) -> types.GetPromptResult:
        if params.name != "proof-worker":
            raise ValueError(f"Unknown prompt: {params.name}")
        skill_text = _load_skill_markdown()
        project_id = str((params.arguments or {}).get("project_id") or "").strip()
        if project_id:
            skill_text += f'\n\nActive project_id: `{project_id}`. Start by calling `proof_status(project_id="{project_id}")`.'
        return types.GetPromptResult(
            description="Lean 4 Proof Worker workflow instructions",
            messages=[
                types.PromptMessage(
                    role="user",
                    content=types.TextContent(type="text", text=skill_text),
                )
            ],
        )

    return Server(
        "proof-finder-mcp",
        version=__version__,
        on_list_tools=on_list_tools,
        on_call_tool=on_call_tool,
        on_list_resources=on_list_resources,
        on_read_resource=on_read_resource,
        on_list_prompts=on_list_prompts,
        on_get_prompt=on_get_prompt,
    )


async def run_stdio(*, blind: bool = False) -> None:
    """Run the MCP server over stdio."""
    server = create_server(blind=blind)
    init_options = server.create_initialization_options()
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, init_options)


def serve_stdio(*, blind: bool = False) -> None:
    """Synchronous entry point for running the stdio MCP server."""
    asyncio.run(run_stdio(blind=blind))


def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    blind = os.environ.get("PROOF_FINDER_BLIND", "").strip() in {"1", "true", "yes"}
    serve_stdio(blind=blind)


if __name__ == "__main__":
    main()
