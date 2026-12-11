from __future__ import annotations

import asyncio
import json

import mcp.types as types

from proof_finder_mcp import mcp_server, store


def _make_project(project_id: str, description: str = "") -> None:
    store.create_project(
        project_id=project_id,
        title="Secret Hint Demo",
        description=description,
        workspace_path=f"/tmp/{project_id}",
        runner_mode="local",
        wsl_distro="",
        challenge_sha256="abc123",
        theorem_names=["demo"],
        root_lemmas=[{"name": "demo", "statement": "theorem demo : True"}],
    )


def test_list_tools_exposes_all_17_tools() -> None:
    server = mcp_server.create_server()
    handler = server._request_handlers["tools/list"].handler
    result = asyncio.run(handler(None, None))
    names = [t.name for t in result.tools]
    assert len(names) == 17
    for expected in (
        "proof_propose_challenge",
        "proof_create_project",
        "proof_status",
        "proof_list_projects",
        "proof_environment",
        "lean_check",
        "lean_goal",
        "lean_search",
        "math_python",
        "proof_decompose",
        "proof_submit_lemma",
        "proof_submit_disproof",
        "proof_verify",
        "proof_write_manuscript",
        "proof_review_manuscript",
        "proof_compile_blueprint",
        "proof_record_attempt",
    ):
        assert expected in names


def test_call_tool_list_projects_and_blind_sanitization() -> None:
    _make_project("secret-hint-demo", description="TOP SECRET HINT: use trivial")

    # Non-blind server returns description
    srv_normal = mcp_server.create_server(blind=False)
    call_handler = srv_normal._request_handlers["tools/call"].handler
    res = asyncio.run(
        call_handler(
            None,
            types.CallToolRequestParams(name="proof_list_projects", arguments={}),
        )
    )
    payload = json.loads(res.content[0].text)
    assert payload["count"] == 1
    assert payload["projects"][0]["description"] == "TOP SECRET HINT: use trivial"

    # Blind server strips description
    srv_blind = mcp_server.create_server(blind=True)
    blind_handler = srv_blind._request_handlers["tools/call"].handler
    res_blind = asyncio.run(
        blind_handler(
            None,
            types.CallToolRequestParams(name="proof_list_projects", arguments={}),
        )
    )
    payload_blind = json.loads(res_blind.content[0].text)
    assert payload_blind["projects"][0]["description"] == ""


def test_resources_and_prompt() -> None:
    server = mcp_server.create_server()
    list_res = server._request_handlers["resources/list"].handler
    resources = asyncio.run(list_res(None, None)).resources
    uris = {str(r.uri) for r in resources}
    assert "proof-finder://projects" in uris
    assert "proof-finder://skill/proof-worker" in uris

    read_res = server._request_handlers["resources/read"].handler
    skill_read = asyncio.run(
        read_res(None, types.ReadResourceRequestParams(uri="proof-finder://skill/proof-worker"))
    )
    assert "Lean 4 Proof Worker" in skill_read.contents[0].text

    get_prompt = server._request_handlers["prompts/get"].handler
    prompt_res = asyncio.run(
        get_prompt(
            None,
            types.GetPromptRequestParams(name="proof-worker", arguments={"project_id": "demo"}),
        )
    )
    assert "Lean 4 Proof Worker" in prompt_res.messages[0].content.text
    assert 'proof_status(project_id="demo")' in prompt_res.messages[0].content.text


def test_no_bwrap_fallback_verifier_script_and_kernel_parsing() -> None:
    from proof_finder_mcp.lean_project import _build_no_bwrap_verify_lean, _parse_accepted_kernels

    script = _build_no_bwrap_verify_lean(["Erdos635Bench.erdos635_t1"])
    assert "`Erdos635Bench.erdos635_t1" in script
    assert "cInfo.type != mInfo.type" in script
    assert "Lean default kernel accepts" in script
    assert "Your solution is okay!" in script

    kernels = _parse_accepted_kernels(
        "Lean default kernel accepts (no-bwrap fallback: type equality + standard axioms verified)\nYour solution is okay!\n"
    )
    assert kernels == ["lean-default"]
