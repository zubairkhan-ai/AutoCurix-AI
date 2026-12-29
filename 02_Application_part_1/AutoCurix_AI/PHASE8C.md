# PhoenixAI 8C | Controlled autonomy for local recovery

PhoenixAI can now apply one specific correction after a failed local read if you reviewed that exact change in advance and the live evidence still supports it. The default remains supervised review. A model response, a prior success and a saved report cannot grant permission.

## Install and verify

Use the existing Phase 8B project and virtual environment. Save the ZIP in Downloads and leave it zipped. The installer adds nine files and updates README.md and SHA256SUMS.txt. It checks prerequisites, refuses conflicting edits, backs up replaced files in a sibling directory and rolls back applied files on a caught installation error. It leaves the workspace, history, models and earlier Python files in place. No new dependency or schema migration is needed.

~~~powershell
Set-Location "$HOME\Downloads\PhoenixAI_comp\PhoenixAI"
python "$HOME\Downloads\PhoenixAI_Phase8C.zip"
$stamp = Get-Date -Format yyyyMMdd_HHmmss_fff
python PhoenixAI_8C_Demo.py --report "phase8c_$stamp.json" --html "phase8c_$stamp.html"
Start-Process ".\phase8c_$stamp.html"
~~~

The demo uses actual local tools, fixture approvals and a temporary graph. It deliberately fails one corrected call. It leaves no training history in your active workspace. The two files requested above stay on disk. Choose new filenames for each run.

| What to compare | Expected result |
|---|---|
| First review in each domain | A fixture preapproval exists. With no comparable history, the original read fails, the operator declines and no correction runs. |
| Approved case in each domain | Four earlier supervised successes cover two contexts, including three matching runs. One failed call and one corrected call yield a verified local effect. |
| History without approval | Even a recommendation from 8B waits for the operator. |
| Replay and changed policy | Both requests stop before a tool call. Adding a newline to the policy changes its protected bytes. |
| Two equally ranked phrases | No preapproval is available. The existing ranking process stops. |
| Four-domain sequence | Module inspection, document search, local routing and classification use three manual decisions, seven calls and three reused proofs. |
| Failed correction and next attempt | The injected error ends the workflow. On recurrence, negative evidence prevents automatic correction. |

The demo checks 15 displayed cases and records 29 workflows, including 16 earlier supervised successes. Two rejected starts make zero calls. A manual review in the report can end in a verified workflow or a decline. Check both the permission decision and the final outcome.

~~~powershell
python -m pytest tests/test_controlled_autonomy.py -q --tb=short
python checks/verify_phase8c.py
~~~

For the full live run, keep local Ollama running with the existing Qwen model. The command below runs the earlier checks first. It stops on a failing stage. The combined run includes the regression suite, 91 additional live tests and the 36-case understanding gate. The seven new live cases cover Qwen plans for all four domains, a combined workflow, changed policy and competing phrases. Live software planning uses a broken module that must stay untouched. The offline positive test exercises the separate inline syntax capability.

~~~powershell
$env:PHOENIX_MODEL = "qwen2.5:3b"
$env:PHOENIX_LIVE_TEST = "1"
python checks/verify_phase8c.py --live
~~~

## What can run automatically

| Domain | Enrolled v1 read | Conditional argument change | Required final proof |
|---|---|---|---|
| Data Science | train_classifier | Case-only correction of one CSV target header | classification_holdout |
| Software Engineering | check_python_syntax | Append up to eight missing closing delimiters to bounded inline text. Parse only. | syntax_tree |
| Research Assistant | search_document | Use a single observed phrase differing in spaces or case, with the same words | local_line_citations |
| Business Automation | route_ticket | Change one hyphen or underscore to match one local policy key. No ticket dispatch. | ticket_policy_match |

Automation requires printable ASCII arguments for the edited field. A reviewed local correction can still change meaning. Inspect the target, expression, wording or queue before granting it. File edits, module repairs, write approvals, other capabilities, compound plans, retries, optional retry memory and alternative contract hashes remain outside the automatic policy. Ordinary supervised workflows remain available through 8B.

1. **Review the original plan.** The existing validator checks the exact objective, digest, read permissions, dependencies, contracts, argument grounding and source paths. A separate explicit request to preview a grant permits bounded local inspection of those approved inputs. This can include reading a CSV, parsing inline text, checking a document or reading the local routing rules. No tool executes during that preview.
2. **Inspect the conditional edit.** The trusted local generator must produce exactly one allowed option. The same local predicate must fail before the edit and pass afterward. The offer displays the revised plan and the literal change. It binds the plan digests, contract, required proof, resource bytes, history snapshot, window, limits and fresh session nonce. Approve the displayed grant digest only if you intend this exact change. Blank input at this prompt cancels the entire launch.
3. **Observe the real failure.** The initial execution uses the original approval. A changed resource, stale offer or replaced graph can veto dispatch. An actual matching tool failure must pass the 6-series diagnosis and ranking checks. No failure is manufactured in production.
4. **Decide using the current evidence.** The 8B recommendation must be reproducible against the private 6G review. The exact 7C domain, capability, contract, cause, mechanism and strategy need four or more verified resolved workflows, two verified evidence contexts, at least one matching context and a support score of at least 0.50. Retained failures, conflicts and incomplete outcomes veto automation. Related domains cannot lend each other permission. An evidence context represents recorded facts and blocked tools. It cannot prove user intent or independence of observations.
5. **Consume the approval once.** Automatic admission requires the actual continuation to match the offered change and plan byte for byte under canonical serialization. The original dispatcher still checks every approval, contract, time limit, input pin and remaining step. Additional vetoes check the history and input again at the supervisor boundary. One initial read and at most one revised read can run. No additional retry is granted.
6. **Verify or escalate.** A verified automatic correction requires the original final audit, the expected step proof, an 8A local effect and a recorded graph outcome. If supporting evidence is unavailable after a successful execution, the report preserves the original workflow verdict and marks the automation escalated. Inspect prior actions before starting a fresh run. PhoenixAI never loops on an uncertain result.

## Try an approved plan outside the demo

Use a separate PowerShell terminal with the virtual environment active. This example creates a new practice workspace. The case difference in the fixture is intentional. Keep the original plan and approval details private.

~~~powershell
Set-Location "$HOME\Downloads\PhoenixAI_comp\PhoenixAI"
$stamp = Get-Date -Format yyyyMMdd_HHmmss_fff
$env:PHOENIX_MODEL = "qwen2.5:3b"
$env:PHOENIX_WORKSPACE = Join-Path $PWD "practice8c_$stamp"
New-Item -ItemType Directory -Path "$env:PHOENIX_WORKSPACE\datasets" | Out-Null
Copy-Item .\examples\customers.csv "$env:PHOENIX_WORKSPACE\datasets\customers.csv"
$goal = "Train a classifier on customers.csv with target Purchased"
$plan = "plan8c_$stamp.json"
python -m phoenix.domains "$goal" --save-plan "$plan"
~~~

Check the preview for one train_classifier read, the file customers.csv and the requested target Purchased. Inspect the local CSV header. If the preview matches your intent, use the displayed plan_sha256 to authorize the initial read.

~~~powershell
$digest = Read-Host "Reviewed plan_sha256"
python -m phoenix.controlled_autonomy "$goal" --execute --plan-file "$plan" --expected-sha256 "$digest" --preapprove --report "decision_$stamp.json" --html "decision_$stamp.html"
~~~

Check the displayed change from Purchased to purchased. If you approve this one conditional change, enter grant_sha256 at the first prompt. With a fresh history the expected result is a manual review. The second prompt asks for review_sha256 to approve that specific live continuation. Press Enter to decline. The isolated demo shows the transition to automation without modifying your active history. Repeating one identical example alone cannot create another context.

Omit --preapprove for ordinary review. An ineligible preview exits before execution. The CLI uses fresh outputs outside the workspace. The default preapproval lifetime is 120 seconds from preview creation, adjustable with --ttl-seconds from 1 to 300. It limits admission at the supervisor boundary. It cannot interrupt an already running read. The separate execution budget defaults to 300 seconds and 12 calls for supervised workflows. The automatic path always limits dispatch to two calls and one revision. A smaller user budget takes precedence. CLI status 0 indicates verification, 1 a blocked request, 2 an unverified or declined workflow or invalid arguments, and 3 an escalation or export failure.

## Integration and trust boundary

Use one phoenix.controlled_autonomy.AutonomyFlow per workflow. Supply a trusted ExecutionApproval for the original exact plan. Calling preview_grant returns a detached scope for operator inspection. Pass the operator's separate decision to start as grant_sha256. Never echo the proposed digest automatically in production. A missing grant uses supervised review. A mismatched grant fails closed. A second preview invalidates the previous offer. Calling revoke before start cancels the offer. The first start attempt consumes the session. Only a pending manual review can resume with its independent review_sha256. A declined or closed session cannot be resumed.

This is a trusted local application. The digest confirms an exact selection and does not authenticate a person. Protect the workspace, terminal and application process. The supervisor checks content at defined boundaries. It cannot provide atomic isolation from concurrent hostile filesystem writes. A changed graph, even in another domain, can invalidate an offer. Request a fresh review after inspecting the change. The graph keeps its existing outcome schema and does not store reusable grants.

The raw Python result, plans and private terminal prompts may contain sensitive information. For sharing, use the redacted autonomy section or the CLI exports. They omit plan and approval hashes, argument values, source text and paths. The included HTML works offline. The package also contains verification logs and sample reports under verification/.
