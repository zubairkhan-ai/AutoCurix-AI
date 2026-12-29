# PhoenixAI Phase 5A | Coordinated execution and independent verification

This is the first increment of Phase 5. The planning role uses the existing
Qwen2.5 3B pipeline. Execution, outcome checks and diagnosis are distinct
in-process components with deterministic rules. They share one run record.
They have no separate model weights or training jobs.

## Install and verify

Use the complete archive in a fresh folder to preserve the Phase 4D checkout.
The project root contains README.md, phoenix, tests and checks. Use the activated
Python 3.12 environment from Phase 4D or follow the fresh setup in README.md.
Local workspaces, private data, virtual environments and models are excluded.
Use the changes archive only on the matching Phase 4D checkpoint. It contains
the same changes as the full release. Back up local edits first.

From the project root, choose offline verification or the combined live run.

```powershell
python checks/verify_phase5a.py
```

```powershell
python checks/verify_phase5a.py --live
```

The runner sets PHOENIX_MODEL to qwen2.5:3b and sets PHOENIX_LIVE_TEST in the
child process. Live mode needs Ollama running at 127.0.0.1 port 11434 with
the model installed. It runs the regression suite, 16 explicit live checks
and 12 interpretation scenarios repeated three times. It stops on an error
and writes a timestamped gate report when the gate runs. Isolated test
workspaces use sample data. No mode downloads models or changes the shell.

## Demonstrate a successful run and a failed run offline

This example uses a new temporary directory and the bundled test plan. The
first run writes a deduplicated CSV and trains a classifier. The second has a
different input schema and must ask for a corrected target. The third shows a
verified handoff to the Python syntax tool. Run the following from the project
root. Pytest creates isolated directories and uses test-specific approvals.

```powershell
python -m pytest -v tests/test_coordination.py -k "real_artifact_dependency or missing_target_preserves or real_cross_domain"
```

For a manual example, use the commands below in a new PowerShell session
with the Python environment active. They create a disposable workspace,
copy sample data into it and display a saved plan without running tools.

```powershell
$env:PHOENIX_WORKSPACE = Join-Path $env:TEMP ("phoenix_demo_" + [guid]::NewGuid().ToString("N"))
$folder = Join-Path $env:PHOENIX_WORKSPACE "datasets"
New-Item -ItemType Directory -Path $folder -Force | Out-Null
Copy-Item examples/customers.csv (Join-Path $folder "invoices.csv")
$request = "Clean dataset invoices.csv and save as tidy.csv and train a classifier on tidy.csv with target paid."
$file = "examples/validation_preview.json"
python -m phoenix.coordination_demo $request --plan-file $file
```

Inspect both steps, their order, the input and output names, and the write
permission. If you agree, enter the reviewed plan_sha256 when prompted.
Only this command can dispatch the approved write in the example.

```powershell
$digest = Read-Host "Paste the reviewed plan_sha256"
python -m phoenix.coordination_demo $request --plan-file $file --expected-sha256 $digest --execute --review-dependencies --approve-step "task_1:clean_dataset"
```

The sample intentionally lacks the requested column paid. Cleaning passes
and the new tidy.csv remains. Training reports TARGET_NOT_FOUND. The route
is request_target_correction and the exit code is 2. The coordinator never
substitutes purchased or retries. Repeating in that directory will hit
OUTPUT_EXISTS. Close the example session to restore the normal workspace.

## Use Qwen for a new preview

```powershell
$env:PHOENIX_MODEL = "qwen2.5:3b"
$request = "List available dataset files."
$file = "preview_$(Get-Date -Format yyyyMMdd_HHmmss).json"
python -m phoenix.coordination_demo $request --save-plan $file
```

Check that the preview contains just the requested read operation. Supply the
digest of the preview you reviewed independently of the saved plan.

```powershell
$digest = Read-Host "Paste the reviewed plan_sha256"
python -m phoenix.coordination_demo $request --plan-file $file --expected-sha256 $digest --execute --max-calls 1 --max-seconds 30
```

A saved plan never goes back through the model. Validation checks the original
objective, current registry, plan digest, permissions and dependency graph.
All non-read steps need individual approval. No approval can override an
unresolved review. A preview grants no authority. Exit codes are 0 for a
successful command, 1 for a blocked request and 2 for a failed run or CLI usage error.

## Execution contract

1. The existing planner proposes a typed graph. Preview and execution remain
   separate. The caller supplies the original objective and the trusted
   ExecutionApproval. Model output cannot approve anything.
2. Phase 4D revalidates and checks approval. Before initializing a workspace,
   the coordinator checks every verifier and the plan's total call budget.
3. The executor alone invokes the registry. Each successful handler sends
   a detached result to the verifier. A step enters the completed dependency
   set only after the check passes. A failed check preserves the original
   outcome and skips subsequent calls. The coordinator checks a parent's
   recorded artifact digest again before dispatching its dependent step.
4. A failure routes to diagnosis. Structured evidence can support a target
   correction, input request, syntax correction, conflict review or budget
   review. A transient failure can suggest a retry review. Unknown or
   contradictory evidence routes to inspection. No path retries, replaces
   an output, revises a target or grants new authority.

The shared record includes run ID, objective and reviewed digest after
admission, approval scope, budget, step attempts, dependency IDs, tool
outcomes, independent verdicts, JSON pointer evidence references and the
final route. A handler can return ok even when verification fails. Inspect
the overall status, verified flag and step verification together. Blocked
requests can end before a run ID or an approved plan exists.

The JSONL journal under logs stores step events and static codes. Raw inputs
and outcomes remain outside that journal. Treat the returned JSON and saved
plans as sensitive. A write may have succeeded even if verification or
journaling fails. Inspect the evidence before taking any further action.

## Verification coverage

| Scope | Evidence checked |
| --- | --- |
| Discovery, inspection and analysis | Compare listings to the workspace and dataset summaries to source rows, columns and missing values. |
| Cleaning | Compare the output name, audit, expected CSV bytes and size. Advanced cleaning reuses the pure transformation to check serialization. Dry runs return no output. |
| Training and search | Check held-out row counts, requested seed and algorithm where applicable. Recompute classifier accuracy and macro F1 from the confusion matrix. Check regression error consistency and search metrics. |
| Clustering and forecasting | Check cluster counts, forecast length, time order and error reconstructed from holdout predictions. |
| Charts, reports and stored models | Check paths, byte counts, digests and format-specific evidence. Check saved model identity and prediction shape. Explicit reports of failed evidence remain permissible. |
| Software engineering | Reparse Python source and compare AST size. User code is never executed by the syntax check. |

These checks cover consistency and selected postconditions. They do not prove
scientific accuracy, source-data authenticity or success on unseen workloads.
Classification metrics are checked against returned evidence without retraining.
A previously approved plan does not pin the input files. Use a trusted local
workspace without concurrent writers. Data access, retained results and
additional checks can require extra memory and disk reads.

## Extension and limits

Use build_coordinator(config) in phoenix.coordination_demo or construct
Coordinator with an ExecutionEngine, VerifierAgent and DiagnosisAgent. A
trusted adapter supplies a check keyed by domain, capability and version.
It returns Verified or raises Rejected with a static code. Include an
Artifact for a file that needs to be checked before dependent calls.
Add a diagnosis rule for structured failure evidence. See the research
adapter in tests/test_coordination.py. No benchmark prompts are used by
the coordinator. Existing contracts and the legacy execution mode are unchanged.

The default budget is 12 top-level registry calls and 300 seconds per execution.
Allowed values are 0 to 48 calls and 0 to 86400 seconds. Zero prevents dispatch.
Planning time and operations internal to a tool are outside the call count.
Time is checked at step boundaries. In-process handlers cannot be interrupted
mid-call, so elapsed time can exceed the limit. There is no process isolation,
persistent recovery memory, rollback or automatic resumption in Phase 5A.
The previous read-only helper remains separate. Future repair attempts need
explicit policy, validation and verified evidence of reusable work.
