# Phase 7B | Reasoning over recovery evidence

PhoenixAI can explain why an earlier recovery is relevant to a new failure, which outcomes disagree and which steps the failure blocked. The analysis runs locally on the Phase 7A graph. It is advisory. Approval, retry limits, verification, planning, routing, the model and the database format stay with the existing system.

## Install on the verified Phase 7A project

With the virtual environment active, put the ZIP in Downloads and run it from the existing project root.

~~~powershell
Set-Location "$HOME\Downloads\PhoenixAI_comp\PhoenixAI"
python "$HOME\Downloads\PhoenixAI_Phase7B.zip"
~~~

The installer checks the target versions and makes a sibling backup of files it replaces. It adds nine files, updates the README and checksums, and adds one optional switch to the previous graph CLI. If installation stops because local files differ, preserve your edits. The archive also includes a complete source tree for use in a separate directory. Your virtual environment, personal logs, plans and SQLite history are excluded.

## Run the isolated experiment

~~~powershell
$stamp = Get-Date -Format yyyyMMdd_HHmmss_fff
python PhoenixAI_7B_Demo.py --report "phase7b_$stamp.json" --html "phase7b_$stamp.html"
Start-Process ".\phase7b_$stamp.html"
~~~

The demo creates an isolated workspace and uses the existing supervised tools. It performs 32 workflows and checks 11 scenarios against 36 recorded incidents. Approvals are controlled fixtures, the busy reads are simulated and no ticket is sent. The local training, syntax analysis, document search, routing decisions, approval gates and verifiers run in the project. The experiment leaves the active graph unchanged. No Ollama connection is needed.

### What to look for in the HTML

| Section | What to check |
|---|---|
| Data Science | The selected column correction has four earlier verified training outcomes. Declining the next revision still stops after the initial call. |
| Software Engineering | A static syntax correction and its syntax tree proof belong to the same incident. |
| Research Assistant | The search strategy has its own literal citation checks. |
| Cross-domain evidence only | A category mismatch and a target mismatch have a shared mechanism. The earlier Data Science examples contribute zero Business Automation attempts. |
| Business Automation | Four independently approved local routing runs support review of the proposed category change. |
| First run replayed | The comparison has zero earlier workflows even after more runs have been added. |
| Four-domain sequence | Open the evidence paths to see the two capabilities blocked when the search failed. The original step identities survive replanning. |
| Incomplete verification | Five resolved successes and a separate incomplete revision. Support is withheld pending better evidence. |
| Missing evidence and tied options | Neither an unknown cause nor an unresolved choice gains a recommendation from a similar past case. |
| Conflicting retry results | Five successes and one older failure. The exhausted budget is linked to the same step. The observed fraction is 5/6 and support is withheld. |

Open an evidence example to inspect its incident ID, direction of traversal, outcome and proof. A left arrow follows an existing relation backwards. An outbound edge from a cause reaches the measured mechanism. An inbound edge at a shared mechanism can lead to another domain's cause. Each step identifies the incident that owns that edge in JSON. Chronological adjacency alone never establishes a cause.

## Read an existing graph without running tools

~~~powershell
python -m phoenix.failure_graph summary
python -m phoenix.failure_graph recent --limit 10
python -m phoenix.graph_reasoning latest
python -m phoenix.graph_reasoning latest --domain business_automation
python -m phoenix.graph_reasoning latest --code TEMPORARY_EXECUTION
~~~

If you see no_matching_incident, there is no matching completed observation in the current workspace. The isolated demos do not populate this database. Run the following commands only when recent shows an incident ID.

~~~powershell
$incident = Read-Host "Incident id from recent"
$stamp = Get-Date -Format yyyyMMdd_HHmmss_fff
python -m phoenix.graph_reasoning explain "$incident" --output "review_$stamp.json" --html "review_$stamp.html"
Start-Process ".\review_$stamp.html"
~~~

Use fresh files outside PHOENIX_WORKSPACE. A stored incident is compared only with workflows committed before it that are still retained. The current incident and its sibling steps do not vote. A retrospective report always has a null advisory_strategy. It cannot reopen an approval.

## Show historical support during a real decision

Follow the practice workspace and preview instructions in [Phase 7A](PHASE7A.md#record-a-real-reviewed-workflow). Only after inspecting the saved plan and obtaining its digest, add the optional switch to the existing command.

~~~powershell
$digest = Read-Host "Reviewed plan_sha256"
python -m phoenix.failure_graph run "$objective" --plan-file "$planFile" --expected-sha256 "$digest" --execute --reasoning
~~~

The new block appears at graph.reasoning when the existing engine offers a separate revision. Check the proposed edit, remaining calls, evidence and verification requirements. Each revision needs its own review_sha256. Press Enter to decline. The graph cannot change the proposal or grant permission. If support is withheld, the original manual decision is still available. Without --reasoning the CLI retains the Phase 7A behavior. The standard --memory switch is independent.

For Python integrations, use ReasoningFlow from phoenix.graph_reasoning in place of GraphRecoveryFlow for the supervised workflow. The existing start, resume, decline and evidence methods retain their signatures. Use GraphReasoner(config).explain(incident_id) or .latest(domain=..., code=...) for read-only analysis. The base class and its original methods remain available.

## How PhoenixAI evaluates the evidence

1. It reads one SQLite snapshot. Earlier retained workflows pass the Phase 7A integrity checks before scoring. The five matches displayed by the older graph search do not restrict the analysis. The live view sees workflows already committed when the pending review is evaluated.
2. Direct comparison requires the same domain, capability, version, contract fingerprint, origin, category, error code, diagnosis, cause, mechanism, I/O condition and strategy. Alternatives appear separately. A shared mechanism can explain a cross-domain analogy without transferring input values, a proof, or a score.
3. A matching strategy gets at most one vote per workflow. Repeated successful steps within the same workflow cannot inflate the count. If two attempts in the same workflow disagree, the group is marked as a conflict.
4. A verified attempt needs the recorded proof. A failed retry needs a corroborating budget-exhaustion event on that same step and segment. A failed revision needs the same error on the same step in the next segment. A different downstream failure leaves an earlier attempt inconclusive unless the whole workflow was verified.
5. Only verified and confirmed failed attempts enter the denominator. Declines, unattempted options, conflicts and inconclusive attempts remain visible. Diagnosis disagreements, mixed outcomes, unresolved attempts and unavailable evidence prevent the graph from endorsing the current strategy.

### Reading the score

The verified fraction is the observed proportion of resolved workflows that passed. To account for small samples the support score uses the lower Wilson endpoint with z = 1.96. It is a descriptive evidence score. Repeated workflows can be correlated and this score is not a calibrated prediction of future success.

| Verified / resolved | Observed fraction | Support score | Interpretation with otherwise consistent evidence |
|---|---:|---:|---|
| 0 / 0 | unavailable | unavailable | No resolved history |
| 1 / 1 | 100% | 0.207 | Too little history |
| 3 / 3 | 100% | 0.438 | Too little history |
| 4 / 4 | 100% | 0.510 | Eligible for advisory support |
| 5 / 6 | 83.3% | 0.436 | Conflicting results |

The starting policy requires four comparable resolved workflows, a minimum score of 0.50 and no conflicting or incomplete attempts. This is an engineering choice for a review aid. Each JSON report includes the thresholds and reason codes. The current tool must already have a grounded strategy. Historical evidence cannot supply a missing diagnosis or a missing action.

### Limits and privacy

The graph retains up to 1,024 completed workflows with incidents. Analysis is bounded at 8,192 earlier incidents and 128 comparison groups. Incomplete or damaged history yields unavailable during supervised review, with no automatic retry. A direct CLI query exits with an error on invalid history. The previous verifier and original execution result remain authoritative. Large analytics runs consume time inside the existing workflow deadline.

Reports omit the request, exact arguments, ticket contents, code, paths, user values and approval tokens. They include operational labels, contract digests, opaque incident identifiers and relative evidence references. Keep the local workspace trusted. The original terminal output and plan files can still contain private inputs. This version provides no automated execution, model retraining or cross-workspace data transfer.

## Verification

~~~powershell
python -m pytest tests/test_graph_reasoning.py -q --tb=short
python checks/verify_phase7b.py
python checks/verify_phase7b.py --live
~~~

The full live command runs the earlier checks first, then six new Qwen checks. Keep Ollama running with qwen2.5:3b installed. To run just the new live cases, use the following commands.

~~~powershell
$env:PHOENIX_MODEL = "qwen2.5:3b"
$env:PHOENIX_LIVE_TEST = "1"
python -m pytest checks/graph_reasoning_live.py -q --tb=short
~~~

The new live cases ask Qwen for actual task selections. Fixture approvals and local verification stay deterministic. The combined scenario joins separately interpreted tasks in a specified order. The verification directory inside the ZIP contains offline results and the controlled demo report.
