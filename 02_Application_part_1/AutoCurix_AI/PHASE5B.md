# Phase 5B | Controlled recovery

Phase 5B keeps the existing coordinator and executor. Recovery applies to
an explicitly approved read step during one execution of one reviewed plan.
The default is still zero retries. No additional packages, services, model
downloads or data migrations are required.

## Install and verify in Windows PowerShell

For a Phase 5A.2 checkout, keep a backup of local edits and merge the contents
of the changes archive's inner PhoenixAI directory into the project root.
That root already contains phoenix, tests and checks. Alternatively, extract
the full archive into a new folder. Use just one archive. Neither contains
personal data, a workspace or a virtual environment.

With the existing environment active, choose the offline suite or the combined
verification command. The combined run includes the regression suite.

```powershell
python checks/verify_phase5b.py
```

```powershell
python checks/verify_phase5b.py --live
```

Live mode uses the local Ollama server and qwen2.5:3b. It runs the suite with
the live smoke test enabled, the existing 16 live checks, 4 new recovery checks
and the 36 understanding checks. It stops on a failed stage. The final report
uses a new phase5b_gate timestamped filename. The Phase 5A command remains
available with its previous set of live scenarios.

The 4 new checks use fresh Qwen previews. Test code simulates a busy file at
the filesystem read boundary in a temporary directory. It exercises a one-off
failure followed by a verified cross-domain handoff, persistent failure, a
missing input and a completed CSV write followed by a transient training
failure. The missing input is a genuinely absent file. A simulated busy
condition does not certify behavior with every Windows file-locking program.

## Run the recovery demonstration without Ollama

```powershell
python -m pytest tests/test_controlled_recovery.py -v -k "busy_input or modified_verified_input or missing_target or persistent_failure"
```

The first example writes a cleaned CSV once. A controlled failure interrupts
the classifier's first read. After a short wait PhoenixAI checks the plan and
the cleaned CSV again, retries training and verifies the result. The expected
record has three calls, one retry and two verified steps. If the file changed
during the wait, the retry is withheld. If the requested target is missing,
the existing output is preserved and the route requests a correction.

## Use a reviewed plan

This example lists the datasets in your current workspace. It needs Qwen to
prepare the preview. The execution command reads the saved plan offline.

```powershell
$env:PHOENIX_MODEL = "qwen2.5:3b"
$request = "List available dataset files."
$file = "listing_$([guid]::NewGuid().ToString('N')).json"
python -m phoenix.coordination_demo $request --save-plan $file
```

Check the preview, step ID, sole read operation and plan_sha256. If you approve
that exact preview, supply its digest separately. The two calls below are the
maximum dispatch budget for one listing plus one possible retry.

```powershell
$digest = Read-Host "Enter the reviewed plan_sha256"
python -m phoenix.coordination_demo $request --plan-file $file --expected-sha256 $digest --execute --retry-step "task_1:list_datasets" --max-retries 1 --max-calls 2
```

On a normal run expect recovery.status to be not_needed. Each --retry-step
names one exact step. A policy cannot authorize writes, execution of code or
network actions. The existing dependency review and write approvals are still
required where applicable. The CLI rejects a retry request outside execution.

## Python integration

The caller supplies the reviewed digest and retry policy together. The plan
and the model have no authority to create that decision.

```python
from phoenix.controlled_recovery import RecoveryPolicy
from phoenix.coordination_demo import build_coordinator
from phoenix.execution import ExecutionApproval

approval = ExecutionApproval(
    reviewed_digest,
    recovery=RecoveryPolicy(("task_1:list_datasets",), max_retries=1),
)
result = build_coordinator(config).execute(plan, objective=request, approval=approval)
```

## Decision rules

| Evidence or condition | Behavior |
| --- | --- |
| No retry scope | Run with the existing single-attempt policy. |
| Invalid step, changed plan, incomplete approval, missing verifier or unsupported retry scope | Stop before dispatch. |
| Coherent TEMPORARY_EXECUTION envelope on a repeatable, approved read | Check the remaining budget, wait, revalidate and dispatch the same arguments. |
| Missing dataset or target, invalid syntax or existing output | Keep failure evidence and route to the appropriate user decision. |
| Changed verified parent, rejected output, lost journal or failed revalidation | Stop. Later steps stay skipped. Inspect evidence before continuing. |
| Repeated transient failure | Stop at the first limit and request a budget review. |
| Verified success after a retry | Continue from that step and release only verified dependencies. |

The adapter recognizes operating-system busy conditions, read timeouts and
Windows sharing or lock violations (32 and 33) on reviewed local read tools.
It also handles the existing structured temporary failure signal. Generic
permission errors, missing inputs, unknown errors and suggestions in free
text never trigger automatic retries. Attempts never substitute a model,
target, filename, source or algorithm.

All selected steps share one extra-call budget, default 1 and maximum 3.
The waits are 0.2, 0.4 and 0.8 seconds. The total dispatch budget reserves a
call for each remaining step. The elapsed-time budget includes waits and
verification. As in 5A, an in-process tool cannot be interrupted mid-call.

## Evidence and limits

Read status, verified and route first. With an admitted policy, recovery.status
is not_needed, recovered or escalated. A later failure can escalate the run
even if recovered_steps contains an earlier verified step. The final outcome
stays in each step. Prior failed attempts are in prior_failures. The budget
records actual retries and total calls. The local JSONL log records retry
intent and static codes. Intent alone does not prove a dispatch completed.
The returned detailed JSON can contain sensitive data.

A trusted adapter must explicitly enroll each repeatable read by domain,
capability and contract version. The shared controller uses these keys and
the verifier. See the research example in tests/test_controlled_recovery.py.
The legacy standalone helper in phoenix/recovery.py remains separate.

This is same-run recovery. It does not implement rollback, cross-run resume,
automatic plan rewriting or persistent learning. Use a trusted workspace
without concurrent writers. Previously verified parent files are checked
again, but external input files are not pinned by the plan digest. If an
input is incorrect, inspect the retained output and review a corrected plan
for the remaining work before executing again.
