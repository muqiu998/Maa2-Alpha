# Using Maa-Agent

Read README.md first. Use the local virtual environment and CLI JSON interface.
No model provider credentials are required by this project.

Use `doctor` for configuration, maa-cli, resource, ADB, and device checks. Each
check reports `passed`, `failed`, or `skipped`. Failed checks include repair hints.
Exit code 0 means the performed checks passed, and 1 indicates a failure.
`doctor --observe` also captures the game and runs OCR when the environment
checks pass. It saves observation evidence locally and performs read operations.

1. Observe the game and establish the current account before planning a battle.
2. Before choosing a team, follow docs/onboarding.md to create a complete roster.
   Never assume an absent record means an operator is unowned. Unknown skills,
   masteries and modules stay unknown. Do not reuse a roster after switching accounts.
3. Resolve the game's display stage code to its internal ID using installed MAA
   stage resources. PRTS levelKeyword expects that ID: invalid filters may return
   all stages. Validate every candidate's stage_name. Download full actions from
   get/<id>; query results alone are not executable battle scripts.
4. Read author notes, difficulty, skill/module requirements and team ownership.
   A shared subclass alone does not justify a substitution: compare range, block,
   cost, skill timing and tactical role. Do not silently lower explicit requirements.
5. Observe and verify the intended stage before submitting a local Copilot JSON.
   Record source, modifications and run_id. Warn about squad slot 4 when relevant.
6. Poll the same run; do not duplicate a queued/running job. executor=completed is
   not game_result=full_clear. Use screenshot evidence and actual settlement stars.
7. If still in battle, observe before deciding whether to resume. Cancellation
   is not retreat. A resume requires stopped parent execution and an active battle.
   To abandon a run, use `exit-battle --run-id RUN_ID --expected-stage CODE`.
   Require `exit_verified:true` and `stage.stage_verified:true` before restarting.
   See docs/battle-exit.md for optional arguments, evidence, and limitations.
8. On unknown results, retain evidence and investigate; do not loop blind clicks
   or repeatedly spend sanity. Do not spend premium currency or use unrelated tasks.
9. When a user asks to abandon and retry on a leak, use a real guarded run instead
   of promising to watch screenshots yourself. Declare the mode actually selected
   on the verified stage-ready screen with `--mode normal`, `--mode raid`, or
   `--mode hard`; omission means `normal`. The worker checks the stage title and
   declared mode before starting anything; a normal-mode screen on a raid-capable
   stage displays "突袭模式", not "开始突袭". For normal mode:
   `.venv\Scripts\python.exe -m maa_agent run-copilot FILE --expected-stage CODE --mode normal --current-formation --abort-on-leak --max-attempts 3`.
   For raid, pass `--mode raid` (up to `--max-attempts 3`). After a leak the
   worker cancels the executor, calls the verified exit flow, reopens the stage,
   selects the observed "突袭模式" control when needed, and requires a fresh
   screenshot showing the same stage with "开始突袭" before retrying the same
   Copilot. For hard/adverse mode pass `--mode hard --max-attempts 1`: the guard
   may abort on a leak, but hard mode is not machine-verified here and automatic
   retry is deliberately refused. After a hard-mode leak, stop and report so the
   user can verify the environment and select hard mode again manually.
   Poll the same run and review `context.mode`, `mode_check`, `mode_verified`,
   `attempts`, `guard` and `next`; stop and report when `next` is
   `exit_not_verified`, `retry_navigation_failed` or `leak_retry_exhausted`.
   Also report any `guard_warning` / `guard_degraded_attempts`: repeated HUD
   capture errors or never establishing a baseline mean leak protection may
   have been blind. A game result of `full_clear` can still be true, but
   `next=review_result_with_guard_warning` requires explaining that caveat;
   do not claim the guard was healthy. Never switch modes by blind clicks or replace this with repeated manual
   observations. Prefer this recorded `run-copilot` path for battles that should
   appear in progress tools; do not bypass it with an unrecorded direct
   `maa.exe copilot` invocation when the user expects progress to update.

Default evidence is .runtime/ in this checkout; MAA_AGENT_RUNTIME_DIR overrides it.
Keep generated rosters, screenshots, logs and local configuration out of commits.

`poll` includes a `handoff` summary with task context, parent run ID, executor and
game outcome, evidence paths, and the last saved observation's phase and time.
Check whether that observation is from before or after execution. Use
`poll RUN_ID --observe` to obtain the current game state before choosing recovery
actions. Older runs can recover context from request.json, with warnings if that
file cannot be read. Observations are saved during preflight and settlement waits.

## Plan once, let MAA execute, verify milestones

For routine farming, base management, recruitment, rewards and operator training,
use MAA's task automation as the primary executor. Do not turn a supported MAA
workflow into repeated screenshot/OCR/click cycles.

1. Before execution, establish the current state and write a concrete plan:
   requested outcomes, material deficits, task dependencies, resource limits,
   completion conditions and verification points. Proceed within the user's
   authorization; planning does not require a new approval round.
2. Check the installed frontend's task schema and the Core/resource capabilities
   before queuing work. Core support does not imply maa-cli support. Parse or
   dry-run task configurations where available. If a frontend rejects a task,
   investigate that boundary and use a verified official interface supported by
   the installed Core; do not assume upgrading the stable CLI will fix it.
3. Queue compatible tasks together. Use native continuous auto-deploy (`series`)
   and a bounded run count for farming, accounting for remaining material needs
   and sanity. Recalculate after a batch when drops are random. For training,
   collect missing chip packs before manufacturing dual chips, then promote,
   level and train skills. Distinguish farming, chip conversion and dual-chip
   manufacturing; do not convert materials without checking actual stock.
4. Observe before starting, at dependency boundaries that require a decision,
   on actionable errors, and at final completion. Prefer native callbacks and
   logs while a task runs; poll the same job at an interval suited to its duration.
   Avoid redundant full-screen OCR and manual inputs during healthy automation.
   Manual interaction is a fallback for unsupported steps or specific failures.
5. Translate resource preferences into actual parameters. For expiring-first
   sanity medicine, check the installed Core's expiration-selection semantics;
   a medicine count alone does not guarantee that preference. Keep stone usage
   at zero unless explicitly authorized. Inspect consumption callbacks and
   report any deviation promptly; never claim a preference was honored without
   evidence.
6. When the user takes over or reports a step completed, stop issuing game input,
   stop the automation controlling that step, and observe once after handover.
   Discard stale coordinates, inventory assumptions and queued duplicate work.
   Resume only the remaining authorized steps from the newly observed state.
7. On failure, retain evidence and choose a focused recovery path. Do not repeat
   the same failing approach or expand into unrelated source/install research.
   Explain a blocker promptly and switch to a supported path when available.
8. Verify the requested final values explicitly (for example, elite 2, level 60,
   skill rank 7). Update only verified roster fields and preserve unknowns. Report
   completed work, remaining work and actual resource use separately from
   executor status. Keep account-specific evidence under ignored local paths.

Session lesson (2026-11-03): a training task was rejected by maa-cli even though
the installed MaaCore accepted it through the official Python API. Single-run
farming and excessive manual OCR/navigation then added avoidable latency. Future
runs must validate the execution interface first, batch native tasks, and reserve
Agent interaction for planning, exceptions and milestone verification.

Screen-coordinate Copilot actions: see [docs/copilot-actions.md](docs/copilot-actions.md).
Inspect the normalized game image, camera state and author requirements before
using Click/Swipe scripts; in-bounds coordinates alone do not establish a valid target.
