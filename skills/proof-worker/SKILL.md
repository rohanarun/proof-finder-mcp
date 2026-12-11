---
name: proof-worker
description: Use when proving or disproving Lean 4 theorems with proof-finder MCP tools (warm LSP checking, Mathlib search, sandboxed math_python, proof DAG decomposition, and multi-kernel lake comparator verification).
---

# Lean 4 Proof Worker

Use this workflow when driving or participating in a Lean 4 theorem-proving or counterexample-disproof project managed by `proof-finder-mcp`.

## Ground Rules

- **Use ONLY `proof-finder` MCP tools (`lean_search`, `lean_check`, `lean_goal`, `math_python`, `proof_*`) for all Lean 4, Mathlib, and numerical/symbolic experimentation.** Do NOT shell out to `lean`, `lake`, `wsl`, `bwrap`, `rg`, or `python -c` in a terminal, and do NOT write temporary `.lean` probe files on disk.
- Use `math_python(code=...)` for fast sandboxed numerical conjectures, counterexample searches, symbolic algebra, linear algebra, or SMT checks (`sympy`, `numpy`, `mpmath`, `z3` when installed, else Python stdlib; read-only networkless `bwrap` sandbox on Linux/WSL).
- Never edit `Challenge.lean`, `comparator.json`, `lakefile.toml`, or `lake-manifest.json`.
- A proof is **not** accepted just because `lean_check` shows zero errors: `sorry_count` must be `0`, `proof_submit_lemma` must pass `lake build` and `#print axioms` with standard axioms only (`propext`, `Quot.sound`, `Classical.choice`), and the root theorem is **verified** only when `proof_verify` (`lake comparator`) returns `status: "accepted"` and `exit_code: 0`.
- **Never refuse to attack an open conjecture.** Do NOT log a leaf as `stalled` without executing concrete Lean proof attempts and divergent strategies, and do NOT isolate the hard core into a single untouched residual leaf and quit.
- **No finite-range peeling on infinite domains.** Never split an infinite universal target (`∀ x ≥ B, P x`) into a finite checkable range (`B ≤ x < B'`) plus a slightly shifted residual (`∀ x ≥ B', P x`), or write single-instance case-split lookup tables, unless a proved general theorem has already bounded the entire problem to a concrete finite threshold `M₀`. Attach reusable helper lemmas flat under the active target instead of chaining deep `residual_1 → residual_2 → residual_3` wrapper spines.
- Always record failed or stalled strategies via `proof_record_attempt` so later rounds/workers do not repeat dead ends.

## Phase 0: Drafting a Challenge Statement with the User

When a user starts from plain English instead of an existing `Challenge.lean`, refine the formal statement collaboratively **before** locking it with `proof_create_project`:

1. **Clarify the math in plain language.** Pin down ambient types (`ℕ` vs `ℤ` vs `ℝ`, `Finset` vs `Set`, `EuclideanSpace`), quantifiers, non-degeneracy / edge cases (`0 < n`, nonempty sets, distinctness), and whether the user wants a proof or a counterexample search.
2. **Ground definitions and test-compile in scratch mode.** Both `lean_search(query=...)` and `lean_check(code=...)` work **without a `project_id`** against the warm Mathlib base LSP. Use them to look up exact Mathlib names/imports and to type-check your proposed `Challenge.lean` (including `#check`, `#print axioms`, and `example` witnesses).
3. **Audit for vacuity and unintended strength.** Inside `lean_check(code=...)`, add concrete `example` checks showing the hypotheses are satisfiable, a non-example fails them, and essential side conditions (like `0 < n`) are needed (watch out for `ℕ` truncated subtraction, `Fin 0`, division by zero returning `0`).
4. **Propose and confirm before locking.** Call `proof_propose_challenge(...)` to store a draft and present the exact Lean statement, plain-English translation, and vacuity checks to the user. Once the user confirms, call `proof_create_project(...)` to lock `Challenge.lean` by SHA-256 and start proving.

## Worker Loop (Single Lemma)

1. **Read state first.** Call `proof_status(project_id=...)`. Read the target lemma's statement, existing code, and every prior attempt's `strategy` and `lesson`. To inspect one lemma's full source or any module file (`Challenge.lean`, `src/Main.lean`, `src/Lemmas/Foo.lean`), call `proof_status(project_id=..., lemma='<name>')` or `proof_status(project_id=..., file='src/Lemmas/Foo.lean')`.
2. **Find Mathlib lemmas before guessing names.** Call `lean_search(project_id=..., query=...)` to get exact declaration signatures and targeted `import Mathlib....` lines. Targeted imports elaborate much faster than `import Mathlib`.
3. **Iterate in the warm LSP.**
   - Call `lean_check(project_id=..., rel_path=..., code=...)` to elaborate your draft in ~0.2–2s with Mathlib already loaded.
   - Call `lean_goal(project_id=..., rel_path=..., line=..., col=..., include_hover=true)` at any `sorry` or failing tactic line to inspect the exact tactic state.
4. **Record dead ends.** If a strategy fails or stalls after several edits, call `proof_record_attempt` with `outcome="failed"` or `"stalled"`, a short `strategy`, and the exact mathematical or Lean obstruction in `lesson`.
5. **Decompose cleanly (atomic stubs).** When splitting a parent lemma into 2–6 helper lemmas under `src/Lemmas/<Name>.lean`, call `proof_decompose(project_id=..., parent_lemma=..., sublemmas=[...], parent_code=...)`. The tool creates and `lake build`s stub files for new leaves and resets the workspace LSP so `parent_code` importing `Lemmas.<Name>` compiles in one call.
   - If a proposed helper lemma turns out to be false, prove its negation (or record a concrete counterexample) and log `outcome="disproved"` via `proof_record_attempt`.
   - If the **root** challenge theorem is false, submit a formal contradiction bridge via `proof_submit_disproof`.
6. **Promote clean lemmas.** Once `lean_check` returns `ok: true` (`error_count == 0` and `sorry_count == 0`), call `proof_submit_lemma(project_id=..., lemma=..., code=...)`. Do not claim a lemma is proved unless `accepted: true` is returned.
7. **Gate the root theorem.** When the root theorem in `src/Main.lean` is promoted, call `proof_verify(project_id=..., mode="plain", wait_seconds=35)` (and poll with `verification_id` until finished). Run `mode="paranoid"` when you want all bundled checkers (`lean4lean`, `con-leche`, `con-ron`, paranoid kernel).

## Two-Phase Discovery (Phase A Research ⇄ Phase B Bulk Lean)

- **Phase A (Research & Adversarial Referee):** Discover a complete, gap-free mathematical proof manuscript via `proof_write_manuscript` (explicit definitions, quantitative constants, `critical_bridge`, and a Mathlib-grounded Lean blueprint outline). Run 1–2 quick `lean_search` probes early so the proof architecture aligns with what Mathlib actually provides. Use `outcome='strategy_refuted'` (never `'disproved'` on a root challenge theorem) when recording a killed approach in `proof_record_attempt`. As an Adversarial Referee, attack every bridge claim and constant using `math_python` counterexamples before recording a `proof_review_manuscript` verdict (`approved`, `needs_revision`, or `refuted`).
- **Phase B (Bulk Blueprint Formalization):** Once a manuscript is approved, compile the entire multi-layer Lean module skeleton in one step via `proof_compile_blueprint`, then dispatch parallel subagents (when supported by your host agent) across independent leaves simultaneously (`proof_submit_lemma` serializes `lake build` safely via a cross-process workspace lock).

## Multi-Agent / Parallel Subagent Strategy

- Treat each round or subagent task as one focused sprint reading the shared SQLite ledger (`proof_status`).
- When a stubborn leaf resists direct proof, spawn 2–4 parallel subagents pursuing **genuinely distinct mathematical strategies** (e.g., algebraic/number-theoretic, analytic/spectral, combinatorial/extremal, or counterexample search via `math_python`), passing a unique `worker_id` to `lean_check` / `lean_goal` so scratch files never collide.
- Keep workers isolated mid-run: share progress through proved lemmas in `src/Lemmas/` and recorded lessons in `proof_status`.
