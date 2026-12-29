# Phase 5C | Learning from recovery outcomes

PhoenixAI can retain local experience across independent executions. It can
change the first wait of an already approved read retry or suggest which
input field to review after a diagnosed failure. The model remains
`qwen2.5:3b`. This phase uses SQLite in Python's standard library. It requires
no model training, additional service or dataset migration.

## Install on an existing Phase 5B project

Extract the **Changes** archive outside your working project. Leave the
installer next to its included PhoenixAI directory. From the existing project
directory containing phoenix, tests and checks, run the following in your
activated PowerShell environment. Adjust the archive directory if necessary.

```powershell
python "$HOME\Downloads\PhoenixAI_Phase5C_Changes\apply_phase5c.py"
python PhoenixAI_5C_Demo.py
python checks/verify_phase5c.py --live
```

The updater compares files with the packaged Phase 5B release and refuses
conflicting edits. It saves previous versions beside the project before
installing changes. Close other processes editing the source first. If you
prefer a separate clean checkout, extract the **Full** archive and use that
PhoenixAI folder. Keep your existing working copy and workspace.

## Demonstrate the difference

```powershell
python PhoenixAI_5C_Demo.py --report phase5c_evidence.json
```

Choose an unused filename. The demonstration creates an isolated temporary
workspace, builds a fresh coordinator per run, trains a real classifier and
uses the independent outcome verifier. A simulated busy read lasts 350 ms on
a virtual clock. These waits measure policy choices, not wall-clock speed.

| Scenario | Expected result |
| --- | --- |
| Memory off | The 200 ms retry is too early. Another 400 ms wait gives a verified result. |
| Three learning runs | The store records three distinct verified recoveries on the second retry. |
| Same fault with history | One 400 ms wait suffices. The maximum retry count stays at two. |
| Persistent fault with one retry | The run stops at its approved limit. The failed recovery counts against the preference. |
| No retry approved | The run stops after the initial failure even with prior successes. |
| Missing target, reviewed correction, recurrence | The corrected run passes and is linked. The next failure suggests reviewing the target without changing it. |

The example cleans up its temporary history on exit. Operational memory is
separate. A restart test launches another Python process to check persistence.

## Use memory on an actual workflow

Use a trusted local workspace and the same workspace for related runs.
The default is the project's workspace directory. If using PHOENIX_WORKSPACE,
keep its value consistent. The application never imports historical JSON
journals or demo reports as verified training examples.

1. Generate a preview. For this example place your own customers.csv in the
   workspace datasets directory and check the requested target first.

```powershell
$env:PHOENIX_MODEL = "qwen2.5:3b"
$request = "Train a classification model on customers.csv with target purchased."
$file = "preview_$([guid]::NewGuid().ToString('N')).json"
python -m phoenix.coordination_demo $request --save-plan $file
```

2. Inspect the objective, arguments, permissions, reviews and digest. For a
   single verified read preview with the displayed ID below, approve it only
   if the plan and retry scope are intended.

```powershell
$digest = Read-Host "Enter the reviewed plan_sha256"
python -m phoenix.coordination_demo $request --execute --plan-file $file --expected-sha256 $digest --memory --retry-step "task_1:train_classifier" --max-retries 2
```

3. To record a correction, retain the failed run_id. Create a fresh preview
   with the corrected request and new filename, then review its new digest.
   Use those new values for the following command. No retry grant is needed.

```powershell
$failed = Read-Host "Enter the failed run_id"
python -m phoenix.coordination_demo $request --execute --plan-file $file --expected-sha256 $digest --memory --resolves $failed
```

For an application use `build_coordinator(config, use_memory=True)` and pass
`resolves=failed_run_id` to `execute` only for a reviewed correction. A link
is optional. It never supplies an approval. Leave out the memory option to
use the existing Phase 5B behavior. Memory cannot initiate a retry or change
the call count limit, arguments, dependencies, permissions or verifier.

## Evidence and decision rules

- A timing match includes domain, capability, contract version, contract
  hash, failure code and recognized I/O condition. The first approved retry
  of the run supplies one comparable observation. A successful observation
  requires the entire run and its journal to finish with successful verification.
  Exhausted retries of the same fault are retained as negative evidence.
  Mixed faults, interrupted waits, failed verification and journal failures
  do not establish a successful outcome.
- Use at most four recent matching runs. At least three must have succeeded
  on the second retry of the default schedule or the first retry with the
  longer wait, including at least one default second-retry success. Then the
  first wait can increase from 200 to 400 ms if the elapsed-time budget
  permits. Later waits retain the Phase 5B schedule. The possible extra wait
  is 200 ms. Repeated failures weaken the preference. Once the default
  evidence ages out, the original schedule is measured again. This heuristic
  can increase latency on a faster resource. It offers no speed guarantee.
- Input failures require a recognized diagnosis and a registered field on a
  read operation. Only an explicitly linked, independently verified run
  without retries can count as a correction. All ordered step records,
  contracts, dependencies and other arguments must match the failed run.
  Only the diagnosed field may change. A record can be resolved once.
  A later similar failure reports the number of confirmed corrections among
  the last 32 matching failures and suggests a field for review if available.
  The prior value is never replayed. An association does not prove causality.
- For a new adapter register a trusted read, verifier and diagnosis rule as
  usual. Pass a mapping from (domain, failure code, diagnosis action) to an
  argument name in RecoveryMemory's repair_fields. The shared learning code
  contains no benchmark prompts or domain-specific argument names.
- Inspect `memory.status`, `memory.timing`, `memory.input` and
  `memory.resolution` where present. A normal first-attempt success has
  status `no_observation`. A locked, damaged or incompatible store yields
  `unavailable` on attempted access. The coordinator keeps the original
  execution outcome and does not re-dispatch a completed tool.

## Storage and verification

The workspace file `memory/recovery_v1.sqlite3` retains at most 4,096
observations. It stores opaque operation signatures, run identifiers, outcome
labels and, for pending corrections, the static field and run-salted digest
tokens for comparison. These tokens are cleared upon resolution. The database
does not store raw requests, source code, filenames, target values, datasets,
model responses or exception messages. Digests are not encryption. Protect the
workspace and treat returned execution reports as sensitive. The memory store
is intended for one trusted local user. To start fresh use a new workspace,
or archive the database and its SQLite sidecars while all clients are closed.

```powershell
python checks/verify_phase5c.py
python checks/verify_phase5c.py --live
```

The first command runs offline regressions. The second includes the live
Ollama smoke test, the existing 16 planning and execution checks, four
controlled recovery checks, two memory checks and the understanding gate
with three repetitions. The memory checks use live Qwen previews. The busy
file and wait times in the timing test are controlled. A failing stage stops
the runner. The older 5A and 5B commands retain their own live check groups.
