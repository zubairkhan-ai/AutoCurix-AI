# Phase 7A | Agent Failure Knowledge Graph

PhoenixAI can now show an operator how a similar failure ended in another workflow. It can also show when there was no reliable diagnosis or when a proposed solution was declined. The graph is optional. Existing commands continue to use their existing paths. Phase 7A uses Python's SQLite support and requires no model change or new packages.

## Install over 6I r2

Run the ZIP from the project folder in the active Python environment. Keep the ZIP in Downloads.

~~~powershell
Set-Location "$HOME\Downloads\PhoenixAI_comp\PhoenixAI"
python "$HOME\Downloads\PhoenixAI_Phase7A.zip"
~~~

The installer compares the files it would change, backs up replaced files in a sibling folder and checks the installed bytes. A local conflict stops installation. Do not overwrite local edits to resolve a conflict. The ZIP also contains a complete PhoenixAI directory for a separate clean copy. It excludes personal workspaces, virtual environments and prior reports.

## See the graph without touching your history

~~~powershell
$stamp = Get-Date -Format yyyyMMdd_HHmmss_fff
python PhoenixAI_7A_Demo.py --report "phase7a_$stamp.json" --html "phase7a_$stamp.html"
Start-Process ".\phase7a_$stamp.html"
~~~

Open **Evidence and related incidents** in the Business Automation card. The matching Data Science case had a similar mismatch between a requested key and observed keys. Its column correction cannot change a ticket category. Each tool uses its own verified strategy. Compare this with **Prior solution declined**. A past solution was available and the operator declined. Only the initial failed call ran.

The demo uses real local tools and isolated fixture inputs, decisions and history. Only the busy reads are simulated. It closes and reopens the database across runs. It records 13 incidents in 10 workflows. Eight incidents end with verified recoveries. The other five include refusal, ambiguity, insufficient evidence and the separate tool and supervisor events for one exhausted retry budget. These counts describe controlled examples and are unsuitable as an estimate of production success rates.

| Domain | Observed failure | What must be checked |
|---|---|---|
| Data Science | Target label mismatch | The reviewed column exists and training passes its holdout check |
| Software Engineering | Open delimiter | Static syntax proof for an inline edit, manual review for a module |
| Research Assistant | Missing literal search phrase | Local citations after the exact phrase change |
| Business Automation | Category label mismatch | Match the reviewed policy key locally without sending a ticket |

The combined example starts with a successful module inspection, then encounters three failures. The graph retains the original task IDs as the planner renumbers the remaining steps. It records which capabilities were skipped at each failure. Seven calls complete the four tasks with three separately reviewed revisions. If a later task stops the workflow, an earlier attempted correction remains unverified.

## Check your installation

~~~powershell
python checks/verify_phase7a.py
python checks/verify_phase7a.py --live
~~~

The first command covers the regression suite offline. The second enables the existing local Ollama integration with qwen2.5:3b and runs all previous gates, followed by five new graph cases. Keep Ollama running. The new checks use a live model to select and extract the four individual tasks. The combined check assembles the validated choices in a specified order. All execution and correction approvals in the test are local fixtures. A failing group stops the runner. For only the new live cases use the following commands.

~~~powershell
$env:PHOENIX_MODEL = "qwen2.5:3b"
$env:PHOENIX_LIVE_TEST = "1"
python -m pytest checks/failure_graph_live.py -q --tb=short
~~~

## Record a real reviewed workflow

The demo is temporary. The graph stays empty until an opted-in workflow has a recordable incident. For a local read-only experiment, first open a separate PowerShell terminal with the project environment active. The following commands use a fresh workspace and the project's sample data. Closing that terminal restores the previous environment. Preview requires local Ollama.

~~~powershell
Set-Location "$HOME\Downloads\PhoenixAI_comp\PhoenixAI"
$env:PHOENIX_MODEL = "qwen2.5:3b"
$stamp = Get-Date -Format yyyyMMdd_HHmmss_fff
$env:PHOENIX_WORKSPACE = Join-Path $PWD "practice_$stamp"
New-Item -ItemType Directory -Path "$env:PHOENIX_WORKSPACE\datasets" | Out-Null
Copy-Item .\examples\customers.csv "$env:PHOENIX_WORKSPACE\datasets\customers.csv"
$objective = "Train a classifier on customers.csv with target Purchased"
$planFile = "practice_plan_$stamp.json"
python -m phoenix.domains "$objective" --save-plan "$planFile"
~~~

Read the preview. For the controlled mismatch the target must be capitalized as Purchased, while the real CSV heading is lowercase. If the preview differs, stop here. Only after reviewing a valid read plan, paste the displayed plan_sha256 when prompted below.

~~~powershell
$digest = Read-Host "Reviewed plan_sha256"
python -m phoenix.failure_graph run "$objective" --plan-file "$planFile" --expected-sha256 "$digest" --execute
~~~

For a proposed correction, inspect the exact old and new values and the remaining plan. Paste the separate review_sha256 only if you approve that change. Blank input, a mismatched digest or end of input declines the proposed change. Repeating this reviewed run with the same workspace lets you see graph.matches before the next decision. Past matches never authorize execution. The local terminal can contain actual input values. Treat saved plans and terminal output as private.

For a plan made from explicit tasks, the existing preview command also accepts --tasks-file. A multi-step plan may require --review-dependencies. Use --approve-step only for an explicitly reviewed step that requires it. Retry approval uses --retry-step with an exact read step ID and --max-retries from 1 through 3. The existing limits of 12 calls, 300 seconds and one replan apply by default. Use --max-replans from 0 through 3 when appropriate. The separate Phase 5C advisor remains opt-in with --memory. CLI exit codes are 0 for a verified result, 1 for a blocked preview and 2 for an unverified result or usage error. Check graph.status separately.

## Read the persistent graph

~~~powershell
python -m phoenix.failure_graph schema
python -m phoenix.failure_graph summary
python -m phoenix.failure_graph recent --limit 10
python -m phoenix.failure_graph recent --domain data_science --code TARGET_NOT_FOUND
$incident = Read-Host "Incident id from recent"
python -m phoenix.failure_graph trace "$incident" --output "trace_$stamp.json"
python -m phoenix.failure_graph similar "$incident"
python -m phoenix.failure_graph similar "$incident" --cross-domain
~~~

Use a new output file outside the selected workspace. A single stored workflow has no prior or related workflows to display. The demo shows cross-domain matches immediately. The cross-domain filter restricts results to other domains. Default queries include both, favoring the same capability contract. Recent and similar limits range from 1 through 50.

## How it works

1. GraphRecoveryFlow delegates each supervised decision to RecoveryFlow. The existing executor owns validation, budgets, input identity, ranking, retry permission and verification. The graph never sends instructions to the model or executor.
2. The observer projects the supervised timeline and its in-session diagnosis. An incident can identify a domain, versioned capability, failure, classification, bounded facts, evidence locations, confirmed cause and observed mechanism. An unknown cause stays absent.
3. The graph distinguishes considered and attempted strategies. Verified revisions require a bound review, dispatch, correct verifier and a passed whole-workflow audit. Verified retries require a matching earlier transient failure followed by a verified retry. A pending review has no durable entry. Declines, safe stops and unverified attempts remain distinct.
4. A transaction stores the completed observation, shared concept nodes and directed edges in memory/failure_graph_v1.sqlite3 inside PHOENIX_WORKSPACE. The last 1,024 workflows with incidents are retained. Idempotent duplicate writes preserve the original. Pruning removes whole workflows and unused nodes. An unavailable graph never replays work or changes a tool verdict.
5. A trace checks the stored incident digests, ordered workflow, node labels and scoped edges. A followed_by edge records chronology only. A blocked_step edge records a skipped capability. The schema command lists the node types and relations.
6. Indexed retrieval excludes the same workflow, conflicting diagnoses, incompatible mechanisms and changed contracts for the same capability. Matching considers code, mechanism, cause and specific I/O condition. A broad category alone is insufficient. Ranking favors matching contracts, matching codes, the number of matching fields, verified results and then recency. Each result shows matched_on. The verifier belongs to its original incident. An analogy alone cannot establish the cause of another failure.

## Boundaries

The graph stores labels, counts, contract hashes, opaque workflow IDs and relative evidence references. It omits raw objectives, argument values, filenames, source, document text, ticket contents, approval digests and raw run IDs. Existing execution logs and saved plans have their own policies. A graph reference points into the original in-memory evidence snapshot. It does not reconstruct private inputs.

Keep the local workspace trusted. Checksums detect inconsistencies, and the database is neither signed nor encrypted. This version accepts no imported reports as proof. There is no automatic migration of previous logs, automatic strategy transfer, unattended approval, or model retraining. A closed process with an unanswered review leaves no graph entry. If graph.status is unavailable, check permissions, disk space, database integrity and other writers. Inspect the original execution result before considering any new run.

The wrapper reads private Phase 6I session data in one bridge. Future engine or evidence format changes need compatibility tests. The recorded verification summary is a historical observation. Any new execution still needs fresh evidence, review and verification.
