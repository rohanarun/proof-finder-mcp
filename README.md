# proof-finder-mcp

**Universal Lean 4 theorem proving, counterexample disproof, and multi-kernel verification over MCP** — adapted from Nous Research's [proof-finder](https://github.com/NousResearch/proof-finder) plugin so it works with **Antigravity**, **Claude Code**, **OpenAI Codex**, and any other MCP-compatible agent.

## What You Get

- **17 MCP Tools** (stdio server):
  - **Warm Lean 4 LSP**: `lean_check`, `lean_goal`, `lean_search` (sub-second elaboration with Mathlib loaded)
  - **Sandboxed Math Lab**: `math_python` (`sympy`, `numpy`, `mpmath`, `z3` in a read-only, networkless `bwrap` sandbox on Linux/WSL)
  - **Proof DAG Ledger**: `proof_propose_challenge`, `proof_create_project`, `proof_status`, `proof_list_projects`, `proof_decompose`, `proof_record_attempt`, `proof_submit_lemma`, `proof_submit_disproof`
  - **Two-Phase Discovery**: `proof_write_manuscript`, `proof_review_manuscript`, `proof_compile_blueprint`
  - **Multi-Kernel Verification**: `proof_verify` (frozen `Challenge.lean` SHA-256 check, `#print axioms` gate rejecting `sorryAx`/`Lean.ofReduceBool`, and detached `lake comparator` plain/paranoid runs)
  - **Environment**: `proof_environment`
- **Portable `proof-worker` Skill (`skills/proof-worker/SKILL.md`)** following the open Agent Skills format.
- **Multi-Agent Campaign Orchestrator (`proof-finder campaign start`)**: Run autonomous multi-round Phase A (research + cross-model referee) and Phase B (Lean formalization) loops using `claude`, `codex`, `antigravity`, or any custom CLI command.
- **Standalone Web Dashboard (`proof-finder dashboard`)**: Inspect projects, lemma DAGs, and comparator runs at `http://127.0.0.1:8765`.

---

## Quick Start

### 1. Install

```bash
# With uv (recommended)
uv tool install git+https://github.com/rohanarun/proof-finder-mcp.git

# Or from a local clone
git clone https://github.com/rohanarun/proof-finder-mcp.git
cd proof-finder-mcp
uv pip install -e ".[dashboard]"
```

### 2. One-Command Setup for Antigravity, Claude Code & Codex

```bash
# Install MCP config + proof-worker SKILL.md for all three agents
proof-finder install --target all

# Or target a single agent
proof-finder install --target antigravity
proof-finder install --target claude
proof-finder install --target codex
```

Preview without writing files using `--dry-run`.

### Manual Configuration

<details>
<summary><b>Antigravity</b> (<code>~/.gemini/antigravity/mcp_config.json</code>)</summary>

```json
{
  "mcpServers": {
    "proof-finder": {
      "command": "proof-finder-mcp",
      "args": []
    }
  }
}
```
Copy `skills/proof-worker/SKILL.md` to `~/.gemini/antigravity/skills/proof-worker/SKILL.md` (or `.agents/skills/proof-worker/SKILL.md` in your workspace).
</details>

<details>
<summary><b>Claude Code</b> (<code>~/.claude.json</code> or project <code>.mcp.json</code>)</summary>

```bash
claude mcp add proof-finder -- proof-finder-mcp
```
Or add `configs/claude-code.json` to `~/.claude.json`, and copy `skills/proof-worker/SKILL.md` to `~/.claude/skills/proof-worker/SKILL.md`.
</details>

<details>
<summary><b>Codex CLI</b> (<code>~/.codex/config.toml</code>)</summary>

```toml
[mcp_servers.proof-finder]
command = "proof-finder-mcp"
args = []
```
Copy `skills/proof-worker/SKILL.md` to `~/.codex/skills/proof-worker/SKILL.md`.
</details>

---

## System Prerequisites

To actually compile and verify Lean 4 proofs (beyond SQLite ledger & MCP testing):

- **Lean 4 & `elan`/`lake`** (`curl https://elan.lean-lang.org/elan-init.sh -sSf | sh`)
- **`ripgrep` (`rg`)** for `lean_search`
- **Python math packages** (`sympy`, `numpy`, `mpmath`, `z3-solver`) for `math_python`
- **Linux/WSL optional:** `bubblewrap` (`bwrap`) for networkless read-only `math_python` sandboxing

Check your setup and bootstrap the reusable Mathlib base workspace:

```bash
proof-finder env
proof-finder env --setup
```

---

## Autonomous Multi-Round Campaigns (Cross-Model Supported)

Run a multi-round proof campaign with **Claude Code** as primary prover and **Codex** as adversarial cross-model referee:

```bash
proof-finder campaign start my-theorem \
  --phase research \
  --agent claude \
  --referee-agent codex \
  --max-rounds 12 \
  --plateau-rounds 3
```

Or run with **Antigravity**:

```bash
proof-finder campaign start my-theorem --agent antigravity --max-rounds 10
```

Or plug in any custom CLI agent:

```bash
proof-finder campaign start my-theorem \
  --agent custom \
  --custom-command 'my-agent --prompt-file {prompt_file} --cwd {workdir}'
```

---

## Configuration

Settings are read from `~/.config/proof-finder/config.toml` and can be overridden with environment variables:

| Environment Variable | Default | Description |
| :--- | :--- | :--- |
| `PROOF_FINDER_DB_PATH` | `~/.local/share/proof-finder/data.db` | SQLite ledger path |
| `PROOF_FINDER_WORKSPACES_ROOT` | `~/proof-finder-workspaces` | Root directory for Lean workspaces |
| `PROOF_FINDER_MATHLIB_TEMPLATE` | *(auto-detected)* | Prebuilt Lean/Mathlib template workspace |
| `PROOF_FINDER_LEAN_TOOLCHAIN` | `leanprover/lean4:v4.35.0` | Lean 4 toolchain tag |
| `PROOF_FINDER_RUNNER_MODE` | `auto` | `auto`, `local`, or `wsl` |
| `PROOF_FINDER_BLIND` | `0` | Set to `1` to strip `project.description` for blind evaluation |

---

## Attribution & License

Adapted from [NousResearch/proof-finder](https://github.com/NousResearch/proof-finder) (MIT License, Copyright © 2026 Nous Research).
Released under the **MIT License** — see [LICENSE](LICENSE).
