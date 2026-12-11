from __future__ import annotations

from fastapi.testclient import TestClient

from proof_finder_mcp import store
from proof_finder_mcp.dashboard import create_app


def test_dashboard_endpoints() -> None:
    store.create_project(
        project_id="dash-demo",
        title="Dashboard Demo",
        description="",
        workspace_path="/tmp/dash-demo",
        runner_mode="local",
        wsl_distro="",
        challenge_sha256="sha",
        theorem_names=["dash_thm"],
        root_lemmas=[{"name": "dash_thm", "statement": "theorem dash_thm : True"}],
    )

    client = TestClient(create_app())

    r_html = client.get("/")
    assert r_html.status_code == 200
    assert "Proof Finder MCP" in r_html.text

    r_status = client.get("/api/status")
    assert r_status.status_code == 200
    assert r_status.json()["projects_count"] == 1

    r_projects = client.get("/api/projects")
    assert r_projects.status_code == 200
    assert r_projects.json()["projects"][0]["id"] == "dash-demo"

    r_detail = client.get("/api/projects/dash-demo")
    assert r_detail.status_code == 200
    assert r_detail.json()["lemmas"][0]["name"] == "dash_thm"

    r_404 = client.get("/api/projects/does-not-exist")
    assert r_404.status_code == 404
