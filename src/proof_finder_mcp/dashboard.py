"""Standalone FastAPI web dashboard for proof-finder-mcp.

Run via:
    proof-finder dashboard --host 127.0.0.1 --port 8765
"""

from __future__ import annotations

from typing import Any, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse

from . import __version__, lean_lsp, store
from .runner import LeanRunner, load_runner_config

_INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Proof Finder MCP — Dashboard</title>
  <style>
    :root { --bg: #0f1117; --card: #171a23; --border: #272c3a; --text: #e5e7eb; --muted: #9ca3af; --accent: #60a5fa; --ok: #34d399; --warn: #fbbf24; --bad: #f87171; }
    * { box-sizing: border-box; }
    body { margin: 0; font-family: ui-sans-serif, system-ui, -apple-system, sans-serif; background: var(--bg); color: var(--text); }
    header { display: flex; justify-content: space-between; align-items: center; padding: 16px 24px; border-bottom: 1px solid var(--border); background: var(--card); }
    header h1 { margin: 0; font-size: 18px; letter-spacing: 0.01em; }
    .badge { font-size: 12px; padding: 3px 8px; border-radius: 999px; border: 1px solid var(--border); color: var(--muted); }
    main { max-width: 1100px; margin: 24px auto; padding: 0 20px; display: grid; gap: 16px; }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 12px; }
    .card { background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 16px; }
    .metric { font-size: 28px; font-weight: 700; margin-top: 6px; }
    .muted { color: var(--muted); font-size: 13px; }
    table { width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 14px; }
    th, td { text-align: left; padding: 10px 8px; border-bottom: 1px solid var(--border); }
    th { color: var(--muted); font-weight: 600; font-size: 12px; text-transform: uppercase; }
    .pill { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; }
    .pill.ok { background: rgba(52,211,153,.15); color: var(--ok); }
    .pill.warn { background: rgba(251,191,36,.15); color: var(--warn); }
    .pill.bad { background: rgba(248,113,113,.15); color: var(--bad); }
    pre { background: #0b0d12; border: 1px solid var(--border); border-radius: 8px; padding: 12px; overflow: auto; font-size: 12px; }
    button { background: var(--accent); color: #0b0d12; border: none; border-radius: 6px; padding: 6px 12px; font-weight: 600; cursor: pointer; }
  </style>
</head>
<body>
  <header>
    <h1>Proof Finder MCP</h1>
    <div><span class="badge" id="env-badge">Loading...</span> <button onclick="refresh()">Refresh</button></div>
  </header>
  <main>
    <div class="grid" id="metrics"></div>
    <div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;">
        <strong>Proof Projects</strong>
        <span class="muted">Click a project to inspect its lemma DAG</span>
      </div>
      <table>
        <thead><tr><th>Project</th><th>Status</th><th>Lemmas</th><th>Comparator</th></tr></thead>
        <tbody id="projects-body"><tr><td colspan="4" class="muted">Loading...</td></tr></tbody>
      </table>
    </div>
    <div class="card" id="detail-card" style="display:none;">
      <strong id="detail-title"></strong>
      <div class="muted" id="detail-sub" style="margin:6px 0 12px;"></div>
      <table>
        <thead><tr><th>Lemma</th><th>Status</th><th>Attempts</th><th>Axioms</th></tr></thead>
        <tbody id="lemmas-body"></tbody>
      </table>
    </div>
  </main>
  <script>
    function pill(status) {
      const cls = ['proved','verified','accepted'].includes(status) ? 'ok' : (['disproved','rejected','failed'].includes(status) ? 'bad' : 'warn');
      return `<span class="pill ${cls}">${status || 'unverified'}</span>`;
    }
    async function refresh() {
      const [st, pr] = await Promise.all([
        fetch('/api/status').then(r => r.json()),
        fetch('/api/projects').then(r => r.json()),
      ]);
      const env = st.environment || {};
      document.getElementById('env-badge').textContent = env.lean_version ? `Lean ${env.lean_version}` : 'Lean not detected';
      document.getElementById('metrics').innerHTML = `
        <div class="card"><div class="muted">Projects</div><div class="metric">${st.projects_count}</div></div>
        <div class="card"><div class="muted">Closed Lemmas</div><div class="metric">${st.closed_lemmas} / ${st.total_lemmas}</div></div>
        <div class="card"><div class="muted">Active Warm LSPs</div><div class="metric">${(st.active_lsp_workspaces || []).length}</div></div>
        <div class="card"><div class="muted">Running Verifications</div><div class="metric">${st.running_verifications}</div></div>
      `;
      const tbody = document.getElementById('projects-body');
      if (!pr.projects.length) {
        tbody.innerHTML = '<tr><td colspan="4" class="muted">No projects yet. Create one via the MCP tool <code>proof_create_project</code>.</td></tr>';
        return;
      }
      tbody.innerHTML = pr.projects.map(p => {
        const c = p.lemma_counts || {};
        const v = p.latest_verification ? p.latest_verification.status : 'unverified';
        return `<tr style="cursor:pointer" onclick="loadProject('${p.id}')">
          <td><strong>${p.title}</strong><div class="muted">${p.id}</div></td>
          <td>${pill(p.status)}</td>
          <td>${c.closed || 0} / ${c.total || 0}</td>
          <td>${pill(v)}</td>
        </tr>`;
      }).join('');
    }
    async function loadProject(slug) {
      const d = await fetch('/api/projects/' + encodeURIComponent(slug)).then(r => r.json());
      document.getElementById('detail-card').style.display = 'block';
      document.getElementById('detail-title').textContent = `${d.title} (${d.id})`;
      document.getElementById('detail-sub').textContent = `Status: ${d.status} · Workspace: ${d.workspace_path || 'n/a'}`;
      document.getElementById('lemmas-body').innerHTML = (d.lemmas || []).map(l => `
        <tr>
          <td><code>${l.name}</code></td>
          <td>${pill(l.status)}</td>
          <td>${l.attempts_count || 0}</td>
          <td class="muted">${(l.axioms || []).join(', ') || '-'}</td>
        </tr>
      `).join('');
    }
    refresh();
  </script>
</body>
</html>
"""


def create_app() -> FastAPI:
    app = FastAPI(title="Proof Finder MCP Dashboard", version=__version__)

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return _INDEX_HTML

    @app.get("/api/status")
    def get_status() -> dict[str, Any]:
        runner = LeanRunner(load_runner_config())
        env = runner.probe_environment()
        projects = store.list_projects()
        running_verifications = [
            p["latest_verification"]
            for p in projects
            if p.get("latest_verification") and p["latest_verification"].get("status") == "running"
        ]
        total_lemmas = sum(p["lemma_counts"]["total"] for p in projects)
        closed_lemmas = sum(p["lemma_counts"]["closed"] for p in projects)
        return {
            "version": __version__,
            "environment": env,
            "projects_count": len(projects),
            "total_lemmas": total_lemmas,
            "closed_lemmas": closed_lemmas,
            "running_verifications": len(running_verifications),
            "active_lsp_workspaces": lean_lsp.get_lsp_pool().active_workspaces(),
        }

    @app.get("/api/projects")
    def list_projects() -> dict[str, Any]:
        return {"projects": store.list_projects()}

    @app.get("/api/projects/{project_id}")
    def get_project(project_id: str) -> dict[str, Any]:
        try:
            return store.get_project_detail(project_id, attempts_limit=25)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found") from exc

    @app.get("/api/drafts")
    def list_drafts(status: Optional[str] = None) -> dict[str, Any]:
        try:
            return {"drafts": store.list_challenge_drafts(status=status)}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    return app


def serve_dashboard(*, host: str = "127.0.0.1", port: int = 8765) -> None:
    import uvicorn

    uvicorn.run(create_app(), host=host, port=port)
