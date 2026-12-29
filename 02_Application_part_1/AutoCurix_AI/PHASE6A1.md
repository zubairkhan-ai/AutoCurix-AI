# Phase 6A.1 | Multi-domain recovery

PhoenixAI now uses a single plan and a single call budget for a sequence of
local operations across four domains. The planner proposes, the user reviews,
the coordinator supervises each call and the verifier checks actual results.
Recovery memory is optional and only provides advice within a reviewed scope.

## Business preview correction for an installed 6A.1 release

Keep the business fix ZIP zipped. From the project folder, with your
existing Python environment active, run the following PowerShell commands.

```powershell
python "$HOME\Downloads\PhoenixAI_6A1_BusinessFix.zip"
$env:PHOENIX_MODEL = "qwen2.5:3b"
$env:PHOENIX_LIVE_TEST = "1"
python -m pytest "checks/domains_live.py::test_live_domain[business]" -q --tb=short
python checks/verify_domains.py --live
```

The installer checks each affected file, preserves a backup beside your
project and stops on conflicting edits. A second installation is a no-op.
The matching Full ZIP already contains this correction.

A single explicitly named read with every argument provided as a labelled
identifier uses one Qwen intent check. The catalog must supply one matching
read contract. Both the command parser and the existing argument validator
must agree on the values. A rejection, malformed reply or inaccessible
Ollama service blocks this path. A confirmed action still needs full
planning, validation and separate execution approval. The ticket policy is
read at execution time and can still require a reviewed correction.
Free-form requests, multi-step orders and writes retain the original pipeline.

## Original 6A.1 update from 5C or 6A

Save the Changes ZIP to Downloads and keep it zipped. Activate the same
Python environment you used with PhoenixAI. Run these in PowerShell.

```powershell
Set-Location "$HOME\Downloads\PhoenixAI_comp\PhoenixAI"
python "$HOME\Downloads\PhoenixAI_Phase6A1_Changes.zip"
python PhoenixAI_Domains_Demo.py
```

The updater adds missing modules, examples, tests and documentation.
It includes the earlier 6A patch. The only previous files replaced are
README.md and SHA256SUMS.txt when they match a known release. The updater
backs them up beside the project, checks for conflicts before writing,
and restores applied changes on a handled write error. Local workspace,
virtual environment and reports stay in place. If a conflict is reported,
keep your version and compare with a separate extraction of the Full ZIP.
The Full ZIP contains a standalone source tree with the original dependency
files and requires the existing Python dependencies. No new packages are needed.

## What the demo proves

The example uses real local files, three actual operations, an intentionally
unknown category and preselected test approvals. It creates and removes its
own temporary workspace. The Python file is parsed without importing it.
The search returns the exact line supporting the category. A failed routing
decision requests a reviewed correction. The demo chooses the replacement
from the fixture. The coordinator verifies the first two file hashes again
and only dispatches the corrected routing read. A fresh coordinator sees
the verified prior correction and asks the operator to review the category.
Changing a cited source invalidates reuse. No ticket is transmitted.

To keep evidence, choose a new JSON filename. The output includes local
inputs and quotes. Keep it private.

```powershell
python PhoenixAI_Domains_Demo.py --report "domains_$([guid]::NewGuid().ToString('N')).json"
```

## Capabilities and limits

| Domain | Tool | Verified outcome |
| --- | --- | --- |
| Data Science | All 20 existing contracts | Existing checks, permissions and write approval |
| Software Engineering | check_python_syntax, inspect_module | Syntax check or ordered top-level class, function and async function names with line numbers |
| Research Assistant | search_document | Local literal, case-insensitive substring search with matching-line count, first 10 verbatim citations and source hash |
| Business Automation | route_ticket | Queue and response hours selected from the local policy. The result always has dispatched=false |

The new tools read UTF-8 files in a trusted workspace. Use plain filenames
of up to 120 ASCII letters, digits, dots, underscores and hyphens beginning
with a letter or digit. Subdirectories, dot pairs, device names, symbolic
links and hard-linked input files are rejected. Do not use a workspace where
another person can maliciously replace files or directories during a run.

* Put Python modules up to 128,000 bytes in `sources`. The outline supports
  up to 256 top-level definitions with names up to 128 characters. A malformed
  module requires source review. PhoenixAI does not rewrite it.
* Put plain text or Markdown up to 1,000,000 bytes in `documents`. Search
  phrases are printable, up to 160 characters. A cited line longer than
  1,000 characters stops the check. No match asks for query review. A cited
  passage establishes its presence in that document, without verifying the
  truth of the passage or searching online.
* Put a trusted category map up to 32,000 bytes in `business/routing.json`.
  See `examples/routing.json`. Each of 1 to 100 entries contains exactly
  a queue and integer response_hours from 1 to 720. Category codes start
  with a lowercase letter, then lowercase letters, digits, underscores or
  hyphens, up to 40 characters. Queue and ticket identifiers start with an
  ASCII letter or digit and allow letters, digits, hyphens and underscores,
  up to 64 characters. Unknown categories require a reviewed selection.
  Missing or malformed policy requires local review. The routing decision
  is read-only. No external service is updated.

## Review a real workflow interactively without Ollama

Use a fresh isolated workspace in this PowerShell terminal. The example
loads three tasks with the deliberate category typo `retuns`. Each task
contains its exact source span, a registered capability and literal string
arguments. The CLI checks those spans against your independent objective.
The preview calls no tools. Review the steps and proposed order before
entering the printed plan_sha256.

```powershell
$priorWorkspace = $env:PHOENIX_WORKSPACE
$env:PHOENIX_WORKSPACE = Join-Path $env:TEMP ("PhoenixAI-" + [guid]::NewGuid().ToString("N"))
foreach ($folder in "sources","documents","business") {
    New-Item -ItemType Directory -Path (Join-Path $env:PHOENIX_WORKSPACE $folder) | Out-Null
}
Copy-Item .\examples\intake.py "$env:PHOENIX_WORKSPACE\sources\"
Copy-Item .\examples\handbook.md "$env:PHOENIX_WORKSPACE\documents\"
Copy-Item .\examples\routing.json "$env:PHOENIX_WORKSPACE\business\"
$request = "Inspect module intake.py and then search document handbook.md for returns and then route ticket CX-208 with category retuns"
$file = Join-Path $env:PHOENIX_WORKSPACE "preview.json"
python -m phoenix.domains $request --tasks-file examples/domain_tasks.json --save-plan $file
$digest = Read-Host "Enter the reviewed plan_sha256"
python -m phoenix.domains $request --execute --plan-file $file --expected-sha256 $digest --review-dependencies --repair --memory
```

After reviewing the diagnosis, enter `returns` for this fixture. Check the
revised plan and the remaining read. Paste its new repair_sha256 to approve
or press Enter to stop. Run the last command again with the same original
plan to see advice from memory. The earlier replacement is never inserted
automatically. Restore your prior environment after the example.

```powershell
$env:PHOENIX_WORKSPACE = $priorWorkspace
```

## Preview using Qwen

The new catalog is opt-in to preserve existing prompts and command behavior.
General free-text previews use the staged interpreter and dependency engine.
Inspect the actual arguments before approval. A saved plan can be reviewed
and executed offline. No auto-fallback converts a failed model preview
into an approved plan.

```powershell
$env:PHOENIX_MODEL = "qwen2.5:3b"
python -m phoenix.domains "Inspect module intake.py"
python -m phoenix.domains "Search document handbook.md for returns"
python -m phoenix.domains "Route ticket CX-208 with category returns"
```

Commands accept --save-plan for a new JSON preview, --plan-file with the
original request for a saved plan, and --execute with --expected-sha256
for reviewed dispatch. Each write still needs --approve-step with its exact
step ID. The dependency review and constraints from earlier phases remain
active. Ordering connects tasks. A quote never becomes an instruction or
a silently selected argument for a later task.

Use --retry-step STEP_ID with --max-retries 1, 2 or 3 to allow bounded retries
of eligible temporary reads. The default is zero without an explicit grant.
Use --memory to enable Phase 5C timing and field advice in this workspace.
Memory never grants permissions. Use --repair to review one supported
correction in the same session. The original and correction share the
--max-calls and --max-seconds budgets. Repair requires a unique literal,
verified reusable file evidence for earlier steps, a read-only eligible
remainder, and a new approval. See PHASE6A.md for the detailed limits.

## Verification

```powershell
python checks/verify_domains.py
python checks/verify_domains.py --live
```

The first command runs the offline regression suite. The second requires
Ollama serving qwen2.5:3b on 127.0.0.1 port 11434. It runs the previous
verification chain and six new live cases. The runner stops at the first
failing group. A skipped integration test or successful offline demo
does not establish live model behavior.
