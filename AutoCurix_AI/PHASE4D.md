# PhoenixAI Phase 4D — Controlled execution

## Restore

All Phase 4D files are included. See README.md for fresh setup instructions.
If your current project already passed the tests, keep this ZIP for recovery.

## Verify in Windows PowerShell

Use the project directory with the existing virtual environment active.
The 50 new automated tests use local handlers or isolated test doubles.
The four additional live checks use Ollama, disposable workspaces and
the sample data in examples/customers.csv.

```powershell
$env:PHOENIX_MODEL = "qwen2.5:3b"
$env:PHOENIX_LIVE_TEST = "1"
python -m pytest -q -rs
python -m pytest checks/dependency_live.py checks/validation_live.py checks/execution_live.py -q --tb=short
python -m phoenix.understanding_gate --repeat 3 --output "phase4d_$(Get-Date -Format yyyyMMdd_HHmmss).json"
```

For the previous 559-test installation, expect 609 pytest passes with
Ollama, 12 separate live checks and 36 understanding checks. To run the new
offline tests alone, use `python -m pytest tests/test_execution.py -q`.

## Review and run a read-only request

The default mode previews a plan. The optional save flag writes only the
raw plan to a new JSON file. It never replaces an existing file.

```powershell
$request = "List available dataset files."
$file = "review_$(Get-Date -Format yyyyMMdd_HHmmss).json"
python -m phoenix.execution_demo $request --save-plan $file
```

Check the request, ordered steps, arguments, permissions and reviews. For this
example expect just list_datasets with empty arguments. If the preview looks
correct, copy plan_sha256 from the displayed report. Keep the same PowerShell
session and workspace. Stop if the preview is blocked or unexpected.

```powershell
$digest = Read-Host "Paste the digest from the reviewed preview"
python -m phoenix.execution_demo $request --plan-file $file --expected-sha256 $digest --execute
```

The second command reads the saved plan, checks the separate original request
and digest, then validates against the current registry. It makes no model
calls. Omit --execute to inspect a saved raw plan offline. A full validation
report is not a raw plan. Never approve a digest supplied by an untrusted
plan creator without inspecting the corresponding preview.

## Multi-step workflow with a write

Use a disposable workspace or test data. This example needs orders.csv in
the configured datasets directory, a usable purchased label and a free
cleaned_orders.csv destination. The automated live checks create their own
sample files so this manual example is optional.

```powershell
$request = "Clean dataset orders.csv and save as cleaned_orders.csv and train a classifier on cleaned_orders.csv with target purchased."
$file = "review_$(Get-Date -Format yyyyMMdd_HHmmss).json"
python -m phoenix.execution_demo $request --save-plan $file
```

Confirm task_1:clean_dataset writes the requested output and the classifier
depends on that step and reads the same output. Only after that review,
approve that specific write and confirm the dependency order.

```powershell
$digest = Read-Host "Paste the digest from the reviewed preview"
python -m phoenix.execution_demo $request --plan-file $file --expected-sha256 $digest --execute --approve-step "task_1:clean_dataset" --review-dependencies
```

## Behavior and limits

- Every execution requires a separate approval decision bound to the exact
  plan. Repeat --approve-step once per non-read step. A tool name, duplicate
  step ID or extra permission is rejected. Multi-step plans require a
  dependency acknowledgement. Unresolved order, possible omitted actions,
  constraint reviews and unknown review types block execution. Rephrase
  ambiguous sequencing explicitly, for example with “and then”.
- A successful preview grants no authority. Exit code 0 indicates a successful
  preview or run. A blocked request returns 1. A failed run returns 2.
- The engine stops on the first failure. It preserves earlier outcomes and
  marks remaining steps skipped. Inspect the failed step's outcome for its
  failure code, evidence and recovery candidates. There is no automatic retry,
  rollback, replanning or resumption. Check for partial writes before rerunning.
- Authorized runs initialize the local workspace and keep a per-run JSONL
  journal under logs. It records approval scope, digest, step events and
  failure codes. Arguments, model responses, input data and result payloads
  stay out of the journal. A missing final event means the outcome may be
  uncertain. Check the actual outputs before deciding whether to retry.
- Use a trusted local workspace and registry. The digest identifies plan
  content. It does not authenticate the caller, pin file contents, prevent
  manual replay or guard against concurrent filesystem changes. Treat saved
  plans and returned results as potentially sensitive. This is an in-process
  executor without process isolation or forced timeouts.
- Existing Phase 4C commands remain preview-only. For Python integration,
  use build_executor(config) from phoenix.execution_demo or construct
  ExecutionEngine with a trusted PlanValidator and log_dir. Pass the raw
  plan, separate objective and a trusted ExecutionApproval to execute().
  Never derive approval flags from model output.

## Rollback

Restore the Phase 4C.4 checkpoint into a separate empty directory to compare
versions. Keep local outputs and logs in their existing workspace.
