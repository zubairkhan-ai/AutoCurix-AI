# Phase 8A | Causal evidence for supervised recovery

PhoenixAI can now check whether a single reviewed change removed a specific failure condition. For example, a reviewer changes the spelling of a target column. PhoenixAI checks the old and new labels against the same dataset header, then links that comparison to the actual verified training step. This establishes which label passed the column check. It says nothing about the intended target, the quality of the model or the success of future runs.

The feature is opt-in. Existing commands and saved graphs keep their original behavior. The new observer uses the current contracts, reviewer, budget, verifier and local graph. It cannot grant permission, extend a budget, train a second model, select a strategy or change a prior record. There are no new dependencies.

## Install from a verified 7C project

Use the existing virtual environment and save the ZIP in Downloads. Run the ZIP directly from the project root.

~~~powershell
Set-Location "$HOME\Downloads\PhoenixAI_comp\PhoenixAI"
python "$HOME\Downloads\PhoenixAI_Phase8A.zip"
~~~

A clean 7C installation gets nine new files and updated copies of README.md and SHA256SUMS.txt. The installer checks prerequisite files and detects conflicts before updating. It backs up replaced files in a sibling directory and verifies the result. Keep local edits if a conflict is reported. The ZIP also contains the complete PhoenixAI source folder for a separate clean installation and a verification folder with sample reports. Neither your workspace nor your virtual environment needs to be copied.

## Try the isolated experiment

~~~powershell
$stamp = Get-Date -Format yyyyMMdd_HHmmss_fff
python PhoenixAI_8A_Demo.py --report "phase8a_$stamp.json" --html "phase8a_$stamp.html"
Start-Process ".\phase8a_$stamp.html"
~~~

The demo runs local tools on temporary fixtures. The approvals are scripted and the busy reads are simulated. The graph is temporary. No ticket is sent. The JSON and HTML share one analysis. Choose fresh output names outside the configured workspace.

Open **Four-domain sequence** and expand **Evidence and dependencies** for the search failure. A successful software inspection precedes the failed search. The ticket step is directly blocked. Classifier training is blocked through the ticket step. The three corrections require three separate approvals. The workflow uses seven tool calls. Compare this with **Incomplete workflow**, where the first correction passes its own step but a later failure prevents final verification.

| Domain | Checked condition | Evidence boundary |
|---|---|---|
| Data Science | Exact target label exists in the header | Same dataset bytes for classification, regression, preprocessing or AutoML |
| Software Engineering | Inline source parses successfully | Same Python parser, no code execution. A broken source file stays under manual review |
| Research Assistant | A case-insensitive literal occurs on a line | Same document bytes and locally checked search result |
| Business Automation | The policy contains the exact category key | Same policy bytes and checked local route with dispatch disabled |

## Interpret the verdict

| JSON verdict | Meaning |
|---|---|
| local_effect | The original field failed and the reviewed replacement passed the named check under the same conditions. The audited workflow verified |
| association_only | A verified outcome was observed, but extra attempts, elapsed time or redacted history prevent isolation of the change |
| withheld | The available evidence does not support attribution. The reason identifies the stop or missing check |

The 13 demo checks evaluate 12 workflows and a historical lookup. The 17 incident assessments include 7 local effects, 2 associations and 8 withheld findings. The counts include a replay and a supervisor stop. They describe the controlled examples only.

### How the comparison works

1. Capture the Phase 7C assessment before the reviewer decides. Prior successes remain advisory and cannot approve a proposal.
2. Match the original step to the failed run, approved revision, remaining plan and successful proof. Follow the original step IDs even if the remaining plan is renumbered. Show direct and indirect dependencies only for steps actually skipped.
3. Require the final audit, matching capability and contract, confirmed diagnosis, registered strategy and exact one-field change. Check the approved revision digest and verify both attempts. An extra retry prevents an isolated attribution.
4. After verification, read the protected evidence through the existing bounded adapter or use the same static parser. Recheck content identity and compare both values against that one context. A changed resource or failed check withholds attribution. This can add local read time without dispatching any extra tools.
5. Return a separate report with execution_authorized set to false. If observation fails, inspect the original workflow verdict. An observer or report failure must never trigger an automatic rerun.

## Inspect existing history

~~~powershell
python -m phoenix.causal_evidence latest
python -m phoenix.causal_evidence latest --domain business_automation --code UNKNOWN_TICKET_CATEGORY
~~~

For a known incident from your active graph, use its full incident ID.

~~~powershell
$incident = Read-Host "Incident ID"
python -m phoenix.causal_evidence explain "$incident"
~~~

Both commands validate the retained graph before reading. A verified historical record can only establish an association. Redacted history lacks the private input pair needed for a fresh comparison. These commands never rerun a task or load reports into the graph. An empty workspace or an unknown incident returns no_matching_incident. Running the isolated demo leaves your active history unchanged.

## Apply the analysis to a real reviewed plan

Open a separate terminal with the project environment active. The following optional example uses a fresh practice workspace with a sample dataset. The preview requires local Ollama.

~~~powershell
Set-Location "$HOME\Downloads\PhoenixAI_comp\PhoenixAI"
$env:PHOENIX_MODEL = "qwen2.5:3b"
$stamp = Get-Date -Format yyyyMMdd_HHmmss_fff
$env:PHOENIX_WORKSPACE = Join-Path $PWD "practice8a_$stamp"
New-Item -ItemType Directory -Path "$env:PHOENIX_WORKSPACE\datasets" | Out-Null
Copy-Item .\examples\customers.csv "$env:PHOENIX_WORKSPACE\datasets\customers.csv"
$objective = "Train a classifier on customers.csv with target Purchased"
$planFile = "practice_plan_$stamp.json"
python -m phoenix.domains "$objective" --save-plan "$planFile"
~~~

Check the preview. For this experiment it should request exactly one read step, train_classifier on customers.csv with capitalized Purchased. Stop if the plan differs. After reviewing the plan, supply its plan_sha256 to authorize the initial call.

~~~powershell
$digest = Read-Host "Reviewed plan_sha256"
python -m phoenix.causal_evidence run "$objective" --plan-file "$planFile" --expected-sha256 "$digest" --execute --report "case_$stamp.json" --html "case_$stamp.html"
~~~

Review the proposed change from Purchased to purchased and the remaining plan. Enter its separate review_sha256 only if you approve. Press Enter to decline. Reopen the same incident using the history commands above in this terminal. Close the terminal to discard its environment settings. The practice directory and saved reports remain on disk.

The terminal and saved plan can include private values. The exported analysis omits raw argument values, code, file contents and approval tokens. It still includes tool labels, counts, incident IDs and evidence references. Treat the reports as operational records.

The supervised runner retains the existing 12-call, 300-second and one-revision defaults. Use --max-replans from 0 through 3. A reviewed multi-step plan may require --review-dependencies. Explicit retry permission takes --retry-step with the exact read step ID and optionally --max-retries from 1 through 3. The memory advisor remains optional through --memory. A run exits with 0 for verified execution and available reporting, 1 for a blocked preview, 2 for an unverified result or invalid arguments, and 3 for a report failure or unavailable analysis after verification. Check execution status before considering any repeat.

## Integrate and verify

Use a fresh CausalFlow per workflow and the same supervised start, resume and decline calls as ConsolidatedFlow. Read the separate causal_evidence field when present. A blocked request may have no run and no analysis.

~~~python
from phoenix.causal_evidence import CausalFlow, CausalHistory

flow = CausalFlow(config, max_replans=1)
result = flow.start(plan, objective=objective, approval=approval)
report = result.get("causal_evidence")
# Keep the flow instance for a separate human decision.
# On approval use flow.resume(reviewed_sha256=reviewed_digest).
# On refusal use flow.decline().
history = CausalHistory(config).latest(domain="research_assistant")
~~~

The versioned probe registry in phoenix/causal_checks.py limits analysis to supported contracts. New adapters need a deterministic check, bounded evidence, a matching strategy, a verifier and both success and refusal tests. Graph labels cannot register new checks.

~~~powershell
python -m pytest tests/test_causal_evidence.py -q --tb=short
python checks/verify_phase8a.py
~~~

For complete verification, keep Ollama running with qwen2.5:3b installed. The live command runs the regression suite, previous live checks and understanding gate, then six new cases. Four use live plan extraction, one combines validated tasks and one checks policy drift. Approvals in these checks use fixtures. The runner stops on a failing group.

~~~powershell
python checks/verify_phase8a.py --live
~~~
