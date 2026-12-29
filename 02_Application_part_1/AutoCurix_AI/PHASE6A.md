# Phase 6A | Reviewed repair and artifact reuse

A supervised run may complete a write before a later read fails. Replaying
the whole plan could collide with the saved output. This release keeps the
verified artifact, asks for one corrected input and prepares the remaining
read operations for separate approval. All previously released Python
modules, tests and verification commands are unchanged.

## Upgrade from 5C

Save the Changes ZIP in Downloads. Open PowerShell in the existing PhoenixAI
project root containing phoenix, tests and checks. Activate the existing
environment. The ZIP runs directly with Python.

```powershell
python "$HOME\Downloads\PhoenixAI_Phase6A_Changes.zip"
```

The updater checks its payload and refuses conflicting edits. It backs up
the two replaced files, README.md and SHA256SUMS.txt, beside the project.
It adds the new modules, demo, checks, tests and this document. It leaves
the existing workspace, reports and virtual environment in place. If the
ZIP was extracted separately, run its apply_phase6a.py by absolute path
from the same project root. Use the Full archive only for a fresh copy.

## Try the recovery

```powershell
python PhoenixAI_6A_Demo.py
python PhoenixAI_6A_Demo.py --interactive
python PhoenixAI_6A_Demo.py --report phase6a_evidence.json
```

The demo uses a temporary workspace. It loads the bundled two-step plan and
a real CSV with a different target column. The initial cleaning succeeds
and the classifier reports TARGET_NOT_FOUND. In interactive mode enter
`purchased` as the intended target for this fixture. Review the printed
change, reused artifact and remaining read. To approve, paste only the
64-character value of `repair_sha256`. Press Enter to cancel.

The default automated demo supplies the fixture decision. It expects one
successful correction and four stops. The original and revised executions
share three total calls in the success case. The journal should show exactly
one cleaning, one failed training and one verified training. The other cases
cover missing approval, an unavailable column, changed output and insufficient
remaining calls. The JSON report option requires a new filename.

## Run with an actual reviewed plan

Use a trusted local workspace. Prepare a fresh saved plan as described in
PHASE5B.md. Review the complete objective, action list, arguments, dependency
order, destinations and digest before executing. For the following example
the input must exist and the output must be a new file. Use your own actual
request, approved step ID and reviewed plan digest.

```powershell
$env:PHOENIX_MODEL = "qwen2.5:3b"
$request = "Clean dataset orders.csv and save as ready.csv and train a classifier on ready.csv with target paid."
$file = "plan_$([guid]::NewGuid().ToString('N')).json"
python -m phoenix.coordination_demo $request --save-plan $file
$digest = Read-Host "Enter the reviewed plan_sha256"
python -m phoenix.repair_demo $request --execute --plan-file $file --expected-sha256 $digest --approve-step "task_1:clean_dataset" --review-dependencies --memory --max-calls 3 --max-seconds 300
```

The real command asks for a correction only when supported failure evidence
exists. It never selects a new label or executes Python source automatically.
The reviewed target may change the objective. Successful verification applies
to that revised objective. Keep the original failure in the record.
The terminal prints full local reports which may contain private values.

## Boundaries

- Use the repair command for the original execution. A session owns its
  checkpoint in memory. It cannot resume a past process, an arbitrary JSON
  file or the output of an earlier command. Closing the process ends the
  opportunity to resume. Existing files remain in place.
- A registered adapter maps a failure code and diagnosis to one string
  argument. Input choices, when supplied by the adapter, must match the
  reported evidence. Ambiguous source spans or unresolved constraints stop
  the process. Tasks must contain one operation each in execution order.
- Before reuse, independent verifiers reconstruct every completed artifact
  from the trusted workspace and compare its proof with the original result.
  Earlier operations without an artifact cannot be reused in this version.
  Leave source files and outputs untouched during review. Checks at step
  boundaries cannot prevent every concurrent filesystem race.
- The original and revised workflow go through the existing policy validator.
  The remaining actions must all be registered repeatable reads. They receive
  local task IDs in a new validated plan. The result includes the matching
  original step IDs. Parent artifact digests are checked before and after each
  continuation call. No write approval or retry policy carries over.
- The review digest covers the original run, revision, reused evidence and
  remaining reads. A digest identifies the approved content. It is not
  authentication. Use a trusted caller and workspace. Each session accepts
  one continuation. Calls and elapsed time, including human review, count
  against the original limits. Time checks are made at operation boundaries.
- Opt-in Phase 5C memory links a verified correction to its earlier failure
  only when the complete ordered workflow matches except for the corrected
  field. The SQLite history is independent of the short-lived session.
- Additional domains can supply their own registered capability, failure
  diagnosis, outcome check, repeatable-read registration and CorrectionRule.
  The tests include a research adapter and a cross-domain continuation.

## Verification

```powershell
python checks/verify_phase6a.py
python checks/verify_phase6a.py --live
```

Offline mode runs all regression tests. Live mode runs the full 5C path
(including Qwen smoke test, 16 plan/execution, four recovery, two memory and
36 understanding checks) before two new live repair cases. The inherited
understanding report retains the phase5c_gate_ prefix. The additional cases
use real Qwen planning with isolated inputs. The sample correction is supplied
by the test. One case changes the artifact on purpose. If any stage fails,
inspect the first failure before proceeding.
