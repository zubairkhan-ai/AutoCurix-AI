# AutoCurix AI Studio 15

Run the Windows steps in the outer START_HERE.txt. Open verification/research15/REPORT.md for the study and verification/studio15 for the four-domain demo.

## What changed

The same reviewed planner serves Agent workspace and enhanced Workflows. It supports consecutive numbered listings, Markdown alignment rows in CSV inputs, two-input integer interaction terms with at least eight distinct consistent examples, compound spelling variations grounded on one original line, and strict JSON invoices uploaded as text. A new local evidence projection orders compatible candidates using audited sequence links and structural cosine similarity. It stores no executable actions. The planner exposes diagnostic findings on blocked proposals and explains the consequences of omitting individual repairs. Only audited outcomes inform later choices.

The interaction solver requires rank four and small integer coefficients for a*x*y + b*x + c*y + d. It checks all supplied examples with the arithmetic interpreter. The input is never run. Search preserves the exact citation and physical line. Invoice conversion requires exactly four unique canonical fields. Currency must agree and the arithmetic must balance. A draft stays unsent. For inputs above 64 KiB the extra omission analysis is withheld. Regular review and source pinning still apply.

The numbered listing format starts with L1 followed by a colon and a space, then L2 and so on. For data profiles use it with Markdown tables or a non-comma source. The input remains read-only. The planner stops at eight transformations and 24 method probes. Ambiguity and unknown formats can still require user review. A local omission result concerns one plan and its checks.

## Reproducible checks

Run from the application root with Python 3.12 and the dependencies installed.

```powershell
python -m pytest -q tests/test_studio15.py
python checks/verify_studio15.py --rounds 5
python checks/benchmark15.py .\study15
python checks/audit15.py .\study15
python checks/classifier15.py .\study15\classifier.json
python checks/verify_phase11.py
```

The local server, JavaScript frontend, SQLite history, custom coordinator and existing Ollama integration remain in place. New functionality is additive and does not require a storage migration or new paid services. The benchmark is offline. Live Qwen and model-based workflows have a separate opt-in check.

## Historical development notes

The following notes refer to previous versions and their own installers.

# AutoCurix AI Studio 14

See the package START_HERE.txt for installation and manual tests.

# Studio 14 engineering notes

## Recovery and evidence

Both standalone Agent jobs and enhanced workflows use the same proposal engine. The registry still accepts an additional domain adapter. Approval tokens refer to server-held proposals. Source bytes and the recovered representation are checked again before use. Earlier plans and the numeric recovery schema version 13 remain readable. New proposals carry the additive studio14 field. The full path is limited to eight distinct transformations and 24 method checks. Inner expression searches have separate limits.

| Area | Change | Verification boundary |
| --- | --- | --- |
| Shared recovery | Infer the matching name in a single export block and combine it with existing decoding, fencing and JSON steps | Mismatched or multiple boundaries require review |
| Data Science | Infer mixed punctuation separators from unquoted header spans | Preserve quoted cells, require consistent row widths and compare counts, missing values and numeric means |
| Software Engineering | Search smaller edits first, then infer integer coefficients for a * x + b * y + c from non-collinear examples | Recheck all examples, require six distinct input pairs, reject contradictory examples and never execute the source |
| Research | Match internal hyphens and soft hyphens in a term while preserving the exact citation | Keep physical line numbers and match within one passage |
| Business Automation | Infer column order in a single invoice row and normalize a consistent three-letter currency marker | Preserve currency in preview and draft, compare source fields and exact totals, flag duplicate IDs and keep delivery separate |

## Five local rankers

Encoding and separator remain compatible with 13.1 records. The Python, research and invoice families use normalized structural features in new traces. Older runs without those features contribute no invented training data. The ranking network uses one hidden layer with twelve tanh units. Its class-balanced training is deterministic. Each source digest contributes at most one example per family. Inconsistent labels for the same file are withheld. A class needs three distinct files and at least two classes must qualify. The split reserves at least one example per eligible class. Validation must reach 80 percent and beat the most frequent training class. A recommendation needs a score of at least 0.75.

Counts are bounded by recent SQLite history. Small samples can share the same feature layout even when the files differ. A score is a model output, not a guarantee. Reordering can leave the number of probes unchanged because validation and narrower corrections retain priority. Set AUTOCURIX_NEURAL to 0 before launching for the rules-only comparison. Remove that environment variable to restore ranking.

## Learning from rejected attempts

For each domain, family, exact feature vector and method, the engine counts distinct source digests. A failed final audit penalizes its terminal strategy. A rejected method probe on a successfully audited path is weaker evidence. A method is placed later if it has at least two rejected audits or four misses and the weighted negative count exceeds verified support. Encoding and basic CSV separators retain their previous default order on ordinary misses alone. A demotion can veto a neural preference. It cannot grant approval or turn a rejected draft into a verified one. Reused steps, stale files and incomplete reviews do not supply training examples. The earlier workflow-level failure guards also remain in place.

## Reading the verification scope

The API retains checked for a completed static check. Inspect verification14.scope, examples_passed, distinct_inputs and any conditional branch counts. The UI identifies syntax-only outcomes and reports how many true and false outcomes of supported if statements were covered. It cannot prove all program paths. The independent fixture generator holds extra numerical examples outside the solver and validates citations and invoice fields against seeded expectations. Use a new seed to vary the inputs.


## Previous release archive

The historical commands below apply only to their named versions. Use START_HERE.txt for Studio 14.

# AutoCurix AI Studio 13.1

AutoCurix AI Studio 13.1
Standalone review, additional repair methods and supervised local ranking

Upgrade an existing Studio 13 project
Stop Studio with Ctrl+C. Use your existing project root and activated Python 3.12 virtual environment. If you used a temporary lab window, open a new PowerShell window and check that the intended workspace is active. For a custom PHOENIX_WORKSPACE back up that folder instead of the default below.

Set-Location "$HOME\Downloads\PhoenixAI_comp\PhoenixAI"
.\.venv\Scripts\Activate.ps1
Copy-Item ".\workspace" "..\PhoenixAI_Workspace_Backup_$(Get-Date -Format 'yyyyMMdd_HHmmss')" -Recurse
python "$HOME\Downloads\AutoCurix_Studio_13_1.zip"
python -m pytest tests/test_studio131.py -q
python checks/demo_studio131.py
python checks/verify_studio131.py
python -m autocurix

Keep the downloaded ZIP intact. Run it once from the Studio 13 project. The installer checks expected file hashes, protects local edits, backs up replaced files beside the project, verifies changes and restores files on a write error. A repeat installation checks for the already-installed state. An earlier Studio 12 installation needs Studio 13 first. The package has no new dependency, database table or workspace replacement. Open the new local address and refresh with Ctrl+F5.

Fresh installation
Extract the ZIP to a separate folder. Open PowerShell inside AutoCurix_AI and run the following.

py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -r requirements-dev.txt
python checks/demo_studio131.py
python -m autocurix

Recheck the reported issue
1. In Agent workspace select the local prime13.csv file by typing Analyze prime13.csv. Import it first if absent. The included sample matches the Studio 13 manual kit. Do not re-import an existing filename.
2. Click Discover resources. Inspect Decode marked UTF-32 and Unwrap one fenced block. Expect two rows, two columns and zero missing cells. Check both approval boxes after review, then Run approved action.
3. Expand Source and checks under Agent history. Look for the recovery path, Recovery postconditions checked, a checked summary audit and the original fingerprint. Prior failed records stay unchanged.
4. Run the same task in Workflows using Local experience with both reviewed recovery and Combine verified local recovery skills enabled. Expect two checked stages. The Agent page records one job with its audit inside it. Workflow totals count actual workflows only.
5. Repeat with a different domain. Learning insights > My workspace > Recovery skills includes independently audited standalone successes and workflow observations. An agent job belonging to a workflow does not count twice. Earlier Studio 13 records remain readable.

Manual test material
Extract verification/studio131 or run this command before launching the app to write samples to a NEW directory.

python checks/demo_studio131.py --samples "$HOME\Downloads\Studio131Samples"

The Agent and Learn folders include GOALS.txt. Import the named data files, not GOALS.txt. No email delivery is needed.
- ledger131.csv contains a JSON content string with a triple separator, including quoted text. Expect 2 rows, 3 columns and a units mean of 64.5.
- check131.py has a wrong boundary and wrong arithmetic operator. Under Public search or Python test cases use [[9,4,0],[10,3,13],[11,5,16],[15,2,17],[0,1,0]]. Review x >= 10 and x + y. Static checks only. Source stays unchanged.
- notice131.md uses UTF-16 big endian and a ligature in the word Office. Search for office. The citation keeps the original line 2 spelling.
- order131.txt contains 2.001,90 plus 0,12. Expect 2002.02 and an unsent draft. A repeated invoice may show a duplicate warning. Conflicting amounts block the review.

Neural ranking walkthrough
Use a separate empty workspace for reproducibility. Open a new PowerShell window in the project and activate the virtual environment. Run these commands and open the address printed by this process.

$env:PHOENIX_WORKSPACE = Join-Path $env:TEMP ("Studio131_" + [guid]::NewGuid().ToString("N"))
python -m autocurix

In Agent workspace import and analyze layout0.csv through layout7.csv from Learn, one at a time. Finish the reviewed check on each. Look at Learning insights > My workspace > Local neural ranking. Expect 8 distinct encoding observations with 6 training and 2 validation examples in this clean demonstration. Close and reopen Studio using the same terminal and workspace. Import rank131.md, then run Research policy in rank131.md. Inspect the trace. A marked UTF-32 file can now be prioritized over the more frequent UTF-16 method. Check the resulting quote and audit. To go back to your normal workspace stop the lab server and close that PowerShell window.

Two small neural networks
The models learn local method preferences for marked encoding and CSV separator choices. They use a 12-unit tanh hidden layer, a softmax output and class-balanced gradient updates. This is supervised training on confirmed local results. No base language model weights change. No service or GPU is required. The rankers use numeric byte layout or delimiter consistency. They receive no filenames, raw passages, invoice values or code as training text. Studio still keeps normal history on disk.

Only checked candidates with a checked downstream audit count. New records carry the compact numeric training features. Older records can still support the previous history rules. Repeated source fingerprints are deduplicated within a family. The window covers the latest 128 workflow rows and up to 100 recent jobs. Small per-method groups need at least three distinct inputs each and two eligible labels. A deterministic held-back portion per class must reach at least 80 percent and beat the training majority class. Scores below 0.75 abstain at prediction time. These are deployment gates, not claims of calibrated probability or general accuracy. The dashboard shows collecting, active, withheld, disabled or unavailable. Training is lazy. When data change, the next relevant proposal or dashboard request fits a new model. The checked records persist in SQLite. The weights are cached in memory and rebuilt from these records after restart. A model can only reorder allowed candidates. Ambiguous alternatives, file checks and approval rules still apply. CSV alternatives are all checked to detect ambiguity even if the first choice was correct.

To temporarily disable neural training and ranking, set $env:AUTOCURIX_NEURAL = "0" before starting the server. To restore defaults, remove that variable and restart. The explicit comparison script tests both settings in isolated workspaces.

Boundaries
Eligible local CSV profiles, plain Python drafts, text or Markdown research and invoices use the reviewed path. Training, external fetches, HTML, PDF, unrelated email actions and generation retain their earlier paths. Input limit for recovery is 512,000 bytes within each file limit. Single-field JSON wrappers accept one string called text or content for profiles, Python and invoices. Document citations must stay tied to source lines. Repeated delimiters use one repeated symbol and consistent quoting. Decimal-comma conversion requires two decimal digits in all three fields and verified totals. Review grouping and language context.

Two-edit Python search needs at least four distinct manual examples and begins after a one-edit search fails. It checks up to four supported sites in a small plain function and up to 150 pairs. Loops and calls are outside this new search. More than one fitting draft requires clarification. Supply independent boundary cases. Existing limits of 5 outer steps and 16 method probes remain. Models do not create code, authorize actions, execute submitted Python, edit sources or send mail.

API notes
Standalone discover now includes preflight13 and review13 on eligible options. Show blocked13 as a clarification. When review13 is true require an explicit second confirmation, then send confirm_recovery=true with the token to execute. The server ignores client-supplied paths and rejects stale source bytes. Normal previously valid single-action requests keep their token workflow. Standalone results include audit13. Workflow recovery12.version remains 13 for existing clients and the Studio 13 manual comparator. Use fresh workspaces for the previous A/B experiment because verified standalone actions now influence recovery ranking.

Reproduce the evaluation
python checks/verify_studio131.py --seed 903824 --rounds 12
python checks/verify_studio13.py --seed 508923 --rounds 8
python -m pytest -q -rs
python checks/verify_phase11.py

The 12-round evaluation generates 48 synthetic inputs and exercises each through both public routes in isolated workspaces. It checks outputs against expected quantities, original citations, original bytes and additional Python inputs. Eight negative cases test refusal on both routes. The eight-target neural comparison uses identical input and history for two previews, then runs the reviewed candidate. It counts outer method probes with and without ranking. Priming, validation, inner arithmetic trials and timing are separate. Further testing on unrelated real failures remains necessary. Verification logs in the ZIP cover Linux offline checks. Windows, live Ollama and SMTP delivery were not tested.


## Previous Studio 13 reference

The earlier release notes below describe the Studio 13 baseline. Use the upgrade commands above.

# AutoCurix AI Studio 13

AutoCurix AI Studio 13
Reviewed recovery across four domains

1. Upgrade from Studio 12 in Windows PowerShell

Stop the server with Ctrl+C. Leave the ZIP in Downloads. Open PowerShell in your existing PhoenixAI project. If PHOENIX_WORKSPACE points elsewhere, back up that directory instead of the default workspace below.

.\.venv\Scripts\Activate.ps1
Copy-Item -Path ".\workspace" -Destination "..\PhoenixAI_Workspace_Backup_$(Get-Date -Format 'yyyyMMdd_HHmmss')" -Recurse
python "$HOME\Downloads\AutoCurix_Studio_13.zip"
python -m pytest tests/test_studio13.py -q
python checks/verify_studio13.py
python checks/demo_studio13.py
python -m autocurix

Use the printed address and refresh with Ctrl+F5. The installer checks files against the Studio 12 release, backs up replaced files beside the project, verifies writes and rolls back on a write error. It stops on a conflicting local edit. Keep the backup. Do not replace the workspace, database or virtual environment. No new dependency or database migration is required. To revert, restore the backed-up files with the server stopped and remove only the five added Studio 13 modules listed below if you have not edited them. Keep a separate copy of post-upgrade data.

2. Fresh installation

Extract the ZIP to a new directory. Open PowerShell inside AutoCurix_AI and use Python 3.12.

py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -r requirements-dev.txt
python checks/demo_studio13.py
python -m autocurix

3. Try the four-agent workflow

The automated demo uses an isolated temporary directory. To try the same files in the UI, extract verification/studio13 or generate the samples in a new directory before starting the server.

python checks/demo_studio13.py --samples "$HOME\Downloads\AutoCurix13Samples"

Import each of the four files into Workflows using Import file. Use a fresh workspace if these names or invoice IDs conflict. The Python example is intentionally broken. Leave the files in their original encodings. Select Studio 13 Local experience. Enable reviewed recovery and the option to combine skills. Turn off model splitting. Clear any previous goal, then paste all five lines below.

Analyze atlas13.csv
Debug score13.py
Research refunds in handbook13.md
Verify invoice invoice13.txt
Then prepare a summary email from all checked results

Under Planner and verification settings set Arithmetic examples to [[2,4,18],[1,1,6],[-2,3,3]]. Leave the query empty. Build the plan. Expand each method trace and inspect source selection, corrected code, citations, amounts and dependencies before confirming both boxes. Approve only the reviewed plan. No email sending is needed.

Expected results
- Steps 1 and 2 decode a marked UTF-32 table, remove its enclosing fence and honor the declared separator. Two rows, two columns and one missing cost.
- Steps 3 and 4 complete a function header and propose (x + y) * 3. Three manual examples pass. The original file stays unchanged.
- Steps 5 and 6 cite line 3 of handbook13.md. Inspect the reimbursement passage and its 21-day condition.
- Steps 7 and 8 verify 2400.00 + 56.25 = 2456.25 from a marked UTF-16 invoice. Repeated IDs can trigger a duplicate warning. Inconsistent amounts require clarification.
- Step 9 prepares a single combined unsent summary from steps 2, 4, 6 and 8. The invoice draft remains separate.
- Inspect Learning insights > Studio 13 > Recovery skills. The workflow report lists method attempts. Export results includes recovery12.version=13, path, trace, shared evidence, preview and digest for Studio 13 proposals. Earlier records remain readable.

4. What changes in this release

A shared planner diagnoses the current input after each reversible in-memory correction. It tests eligible alternatives, rejects ambiguous parses, skips cycles and stops after five transformations or sixteen outer method attempts. Counts exclude inner AST operator trials. A proposed path must pass the specialist preview. Approval binds the source fingerprint, proposed view and method sequence to a server-held plan for five minutes. Execution rechecks them, audits the result and runs dependent checks. Changing to an alternative source discards the first proposal. A changed source needs a fresh plan. Confirmation cannot override a clarification on the same source.

Data science
CSV profiling handles declared delimiters, tab, semicolon, pipe and selected inferred Unicode separators. Row shape, headers, cell round trips and missing counts are checked. A comma header with malformed rows is never reinterpreted as a new delimiter. Recovery tables allow up to 10,000 records. Use normal comma CSV for training. Existing target-case correction remains available.

Software engineering
The planner can finish one missing colon or closing delimiter and search for one arithmetic or comparison mutation. Simple binary returns require two distinct manual test inputs. More complex expressions require three, with a maximum of six candidate sites and 100 AST nodes in that search. Supported edits must pass the bounded static evaluator. Equivalent passing edits require more examples. Add boundary examples to reduce overfitting. Syntax-only success says nothing about behavior. No submitted Python runs. Automatic cases and the older local model path remain separate.

Research
Local text and Markdown can match singular and plural words and a controlled English vocabulary. Concept retrieval requires all substantive concepts in one original line. Citations keep the original source and line number. Review passages and contradictory statements. The vocabulary cannot guarantee meaning or factual truth. The pre-existing keyword route may still return partial overlaps. The new recovery engine excludes web, PDF, HTML and summary sources.

Business automation
Supported labels include Invoice No, Sub Total, Sales Tax and Grand Total. Normalization can combine grouped thousands, field aliases and recognized separators. Delimited key/value imports require exactly four recognized rows. Decimal arithmetic, unique fields, ID history and unsent draft checks still apply. Missing totals, ambiguous grouping and mismatches require review.

Shared evidence
Portable methods cover marked UTF-16 and UTF-32, repeated UTF-8 markers, one enclosing text fence, and inferred export symbols between CSV and four-field invoices. The current file must supply the same evidence. Methods for arithmetic, research terms or money stay with their specialist. The planner uses the latest 128 workflow rows and gives priority to previously successful continuations. The score weighs local outcomes twice and portable outcomes once, with two prior successes and two prior failures. Four or more weighted failures exceeding successes withhold a method. A chain shares its final audit outcome among its methods. That attribution cannot isolate which step caused an error. Blocked and reused work earns no success. A shared observation does not prove a benefit on every run. No source answer, approval or generated executable skill is imported from history.

Limits and compatibility
The new planner reviews the first eligible local source up to 512,000 bytes within existing file limits. Marked text imports preserve their original bytes. Use UTF-8 for other engines. Chat automatically uses Studio 13 for supported workflow requests. In Workflows clear Combine verified local recovery skills to use Studio 12. Clearing reviewed recovery disables both. Classic, Agent workspace and Task mode keep their prior routes. API clients can pass skills13=true and enhanced=true with intelligence set to concepts or vectors on planFlow, or both flags on assist and retryFlow. Existing callers keep their earlier defaults. There is no model weight training, arbitrary program repair, silent source rewrite or automatic sending.

5. Verification and interpretation

python checks/verify_studio13.py
python checks/verify_studio13.py --seed 508923 --rounds 8
python -m pytest -q -rs
python checks/verify_phase11.py
python checks/studio_browser.py

The last command requires a supported local Chromium browser. verification/TEST_RESULTS.txt includes Linux offline checks and measured counts. The default paired evaluation uses 16 targeted generated cases. The second command produces 32 cases with another seed. Each challenge runs in separate temporary workspaces using the Studio 12 route, Studio 13 with no history and Studio 13 with one audited example from another domain. The warm-up never sees the target file. Four additional input pairs check each Python proposal outside the examples given to the solver. Eight cross-domain trials exercise new Unicode symbols in both directions. Eight malformed, ambiguous or unsupported inputs should stop for review. The offline model is stubbed. These synthetic combinations exercise supported fault families. They cannot establish general repair of arbitrary unseen failures or estimate production accuracy. Method counts are not elapsed time.

No live provider, SMTP, Windows or Ollama result is implied. For an optional local model check, start Ollama with the configured model available, then run the following in the activated environment.

$env:PHOENIX_MODEL = "qwen2.5:3b"
$env:PHOENIX_LIVE_TEST = "1"
python -m pytest tests/test_llm_integration.py -q -rs
Remove-Item Env:PHOENIX_LIVE_TEST

6. Added modules

phoenix/skills13.py handles diagnosis, budgets, evidence ranking and replay.
phoenix/adapters13.py contains specialist checks and the adapter registry.
tests/test_studio13.py covers recovery, controls, input safety and compatibility.
checks/verify_studio13.py contains the paired generator and independent output checks.
checks/demo_studio13.py runs the four-domain example and can write a new sample directory.


## Historical documentation

The Studio 12 instructions below describe the earlier release. Follow the Studio 13 instructions above for this package.

# AutoCurix AI Studio 12

AutoCurix AI Studio 12
Four-domain planning, reviewed recovery and workflow reports

1. Upgrade an existing Studio 11 project
Stop the server with Ctrl+C. Keep the ZIP in Downloads. Open PowerShell at the existing PhoenixAI project root, where phoenix, checks and tests are located. Use the same PHOENIX_WORKSPACE setting to see your existing chats and inputs. Back up the workspace before upgrading.

.\.venv\Scripts\Activate.ps1
python "$HOME\Downloads\AutoCurix_Studio_12.zip"
python -m pytest tests/test_studio12.py -q
python checks/verify_studio12.py
python -m autocurix

The installer checks baseline files and copies changed files to a backup beside the project. If a local modification conflicts, it stops. Do not replace the workspace or the virtual environment. Open the address printed by Studio and refresh with Ctrl+F5.

2. Fresh installation
Extract to a new directory and open PowerShell inside AutoCurix_AI. Use Python 3.12.
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -r requirements-dev.txt
python checks/verify_studio9.py
python -m autocurix

Studio 12 · Reviewed recovery

Chat enables the new local checks for workflow requests. In Workflows select Local experience or Local embeddings and leave "Review local recovery suggestions" checked. Clear the checkbox to compare with the previous adaptive path. Classic, Agent workspace and Task mode retain their existing engines. API users can pass enhanced=true with intelligence set to concepts or vectors on planFlow or pass enhanced=true on assist and retryFlow. Existing clients default to their previous behavior.

Try the new four-domain example
Extract verification/studio12 from the ZIP and import the four files with +. In Workflows clear the previous objective with Ctrl+A. Paste these five lines into a single goal.

Analyze orders.csv
Debug maths.py
Research refunds in guide.md
Check invoice order.txt
Then draft a summary email

Under Planner and verification settings use [[2,4,6],[1,1,2]] for arithmetic tests. Leave the query blank and model splitting off. Click Build plan. Review sources and proposed transformations before confirming both checkboxes. A previous invoice ID with different amounts blocks approval. Use a clean test workspace if sample names or invoice IDs conflict. Never enable sending for this demo.

Expect nine checked steps, two rows and one missing cell, an addition draft, the original refund passage on line 2, an invoice total of 1025.00 and one combined unsent summary. Step 7 retains the invoice-specific draft. No SMTP delivery is part of this workflow. Open Learning insights > Studio 12 · Reviewed local recovery. Export results includes recovery12 on the input stages. A failed branch lists originating steps in blocked_by on dependent stages. A new recovery review can use an old Studio 11 failure. Review changed inputs first.

How decisions are made
* The first eligible local input is checked before any correction. No generated content replaces a source file. The digest of the approved source and the digest of its proposed view are checked again during execution. Review proposals expire after five minutes. Changing the source selection discards its proposed correction.
* Source repair is limited to 512,000 bytes and one transformation per input. CSV profiling supports semicolon, pipe or tab separation with consistent rows, up to 10,000 records, a round-trip check and a downstream missing-cell audit. Convert training files to standard comma CSV before fitting. Existing target-case corrections still require review.
* A single two-argument arithmetic return can use two or more distinct manual cases. A unique replacement among +, -, *, /, // and % must satisfy all cases. The local arithmetic oracle and bounded AST checker both validate it. Ambiguous replacements need clearer examples. No uploaded Python is executed. Existing automatic examples, broader repair and Ollama fallback remain available.
* Plain local text and Markdown can retry a missed term by adding or removing a trailing English s. This is a lexical heuristic. Check context and original line citations. No expansion for web, PDF or HTML. Check existing extractive reports for conflicting durations.
* Invoices accept standard comma thousands groups and decimal points in monetary fields. The verifier preserves IDs and checks decimal arithmetic. Conflicting totals need source correction. Review the duplicate warning when repeating a test.
* All four adapters can share evidence for decoding UTF-16 text with a byte order mark. Other methods stay scoped to their domain. Prior checked answers are never pasted into a new file. Each new input must independently validate. The latest 128 workflow records supply outcome counts. Each local outcome weighs two and a shared outcome weighs one. The history score is (weighted wins + 2) / (weighted outcomes + 4). It orders candidates, but ambiguous parses still require clarification. Four or more weighted losses exceeding wins withhold the method. Input and downstream verification are required for success. The score is preliminary and does not measure general accuracy.
* Repeated failed checks on unchanged local inputs can require a different source, revised tests or a fresh goal. A previous failure remains in history. Failed methods do not authorize new sources, external actions or extra model calls.

Run the offline comparison
python -m pytest tests/test_studio12.py -q
python checks/verify_studio12.py
The script compares eight targeted inputs in separate temporary workspaces using the prior adaptive path and the enhanced path. It stubs model generation offline and counts completed workflows. Baseline clarifications are reported separately. This is a diagnostic suite for known cases. It does not measure performance on random production data or compare live language models.

3. Which screen should I use?
Chat > New chat for guided tasks. Click a domain below the composer. In an existing conversation use Tools > Browse tasks. The + button imports a file into the workspace and opens suggestions. Choose a task, edit the suggested prompt and send. File upload alone does not run it. Check the resource and any proposed arithmetic cases before approving. Chat only is for conversation. Auto modes inspect local workspace inputs and route supported requests. Choose Auto local for initial checks.
Agent workspace for a single operation, manual source discovery or registering an approved HTTPS source. Agent history contains these individual outputs. Ask follow-up questions in the original Chat conversation.
Workflows for a multi-step plan with explicit settings, approvals, retries, dependency history, graph and export. Use a new line for independent goals and "then" for dependencies. A combined email draft waits for checked inputs. Chat uses the same workflow engine. Mail delivery is a separate approval in Workflows and is never part of the checks.
Run monitor for specialized Task requests such as Python syntax, AutoML and ticket routing. Some requests need the local model or routing.json. A separate run monitor preview may open.

4. Live walkthrough
For a previous calc.py failure, use Review recovery plan on that specific failed message and review the plan before approval. Alternatively open New chat with Auto local and use the Python prompt below with automatic cases. Expect 2 checked steps and 5 examples passed for the included sample. Inspect the draft before applying it manually.
Extract verification/samples from the ZIP. Existing workspace files stay unchanged. Reuse them if the content matches or use a separate test workspace.
Data Science > import recovery6.csv > select Label > Train classifier. For a profile report, choose Generate report. Use demo.csv to check missing values. It is too small for meaningful training.
Software Engineering > import calc.py > Test addition. Check that the plan shows five examples before approving. The sample function subtracts on purpose. Studio 12 checks a unique local operator repair for eligible functions with automatic cases. Other drafts can require Ollama. The original source remains unchanged. Numeric example checks support a single plain function with arithmetic, local assignments and simple numeric if/else comparisons. Bounded integer range loops and arithmetic updates are supported. Arbitrary calls and imports are outside the example verifier. Review all drafts. Syntax alone proves no behavior. Cases are proposed for addition, subtraction, multiplication and division from the request or a recognized function name, and can be overridden in Tools. Syntax alone cannot establish correctness.
Research Assistant > import policy.pdf > Find a passage. Check for 15 days, a receipt and a page citation. Summaries and key findings use selected original passages, not full-document synthesis. Text PDFs up to 60 pages are supported. The Online research option needs internet and shows public queries for review. Check the relevance of sources.
Business Automation > import bill.txt > Check invoice. Look for AC-50, 45 + 5 = 50 and an unsent draft.
Try in Chat with the relevant input selected or explicitly named:
Meri dataset recovery6.csv ko analyze karo
Mere Python code calc.py mein error find karke fix karo
Is PDF policy.pdf mein refund ki policy kya hai?
Is invoice bill.txt ko check karo aur client ke liye email banao
After the workflow in the same thread try "Kya hua?", "Explain the results in simple words" or "Why did it fail?". "Fix this problem" requests a new recovery review on a failed workflow. "Use the same file again" rebuilds the previous goal with a unique checked local input. Chat memory and similar-workflow lookup are separate. The routing rules handle common English and Roman Urdu patterns. If the request is ambiguous, use the domain picker, supply the exact filename and name the training target.

5. Repeat the duplicate email test
In New chat, choose Auto local. Import the four sample files with + if absent. Paste this entire prompt once.

Analyze recovery6.csv
Debug calc.py to add two numbers
Research refund policy in policy.pdf
Verify invoice bill.txt and draft an email
Then prepare a summary email from all checked results

Review the nine proposed steps, the source names and five arithmetic examples. Approve only if correct. The invoice-specific draft stays inside step 7. Step 9 produces one combined draft using steps 2, 4, 6 and 8. Confirm the 60 rows, 5 examples, 15-day policy with page number and AC-50 total 50.00. Delivery requires a separate review. This test never needs SMTP.

6. Reports and performance
Open Workflow report under a new completed chat workflow. In Workflows, Download report saves a plain text copy. Export results retains the JSON evidence. Expand Studio 12 performance by domain in execution history. Each eligible adaptive step counts once, excluding blocks and reuse. Recovery is the proportion of previously failed or fallback steps that succeeded among attempted recoveries. Mean elapsed time is measured only for timed steps. Old records keep their original structure. Start a new plan to apply the new consolidation rules to a historical request.

7. Limits and options
Local planning supports named tasks, independent lines and explicit then dependencies. Exact repeats with the same dependencies and generic summaries with the same inputs are consolidated within one new plan. Different instructions may need review. This is not a global email filter. A recipient mentioned in text never configures delivery. The delivery address comes from the server settings.
Local concepts and optional local embeddings rank previous runs. Matching resources can boost relevant prior examples. This is retrieval, not model training. Revisions require approval. Verify the proposed source, changes and model use. Failed code reviews can offer one extra local draft. The numeric checker compares supported paths against examples, does not execute files, and rejects ambiguous local corrections. This does not verify general Python programs.
Reports can include confidential quotes and file names. Review before sharing.

8. Studio 12 learning and diagnostics
Open Learning insights > My workspace. The top section covers up to 128 recent workflow records, including earlier versions. Failed, partial and checked workflows contribute attempted steps. Blocks and saved-result reuse are excluded. Individual specialist jobs outside workflows and Recovery lab examples do not train this panel. The older Task recovery evidence panel retains its independent corroboration policy. No thresholds are lowered.

Review Recent failures for observed messages and likely causes. Classifications are rules and can be wrong. Review alternatives under a proposed resource. If the same local document had a failure or changed across domains, review it again. Existing authorization checks apply. Explicit filenames still pin resources. Naming a missing file will not select a different file. Memory can suggest a different top option among equivalent local candidates only with a unique positive history winner. Scores are counts of checked minus failed related input steps with matching file fingerprints. This affects ordering only. Review every choice.

Ranked recovery strategies uses completed child retries linked to failed steps of a parent still in the window. Rank is (successes + 1) / (attempts + 2). A retry with multiple changes is attributed to the first identified change. This is observational evidence. Inline repairs and provider fallback are separate from linked workflow retries. Choice rates compare Studio 12 adaptive input steps where memory changed the proposed top file versus default suggestions, excluding overrides. They are not a causal estimate.

9. Additional live tests
Software Engineering. Use verification/samples/series.py or save these lines as series.py
def total(n):
    s = 0
    for i in range(n):
        s -= i
    return s

Import series.py in a fresh chat. Under Tools enter [[2,1],[5,10],[10,45]] in Arithmetic examples. Ask "Debug series.py". Approve after review. Expect a corrected += draft and three passing examples. The evaluator checks one plain function with up to 256 AST nodes, at most 256 iterations per range and a shared 12,000 statement budget. Ambiguous local fixes are withheld. Other drafts may need Ollama. No submitted Python is run.

Research. Import verification/samples/terms.txt containing "Refunds within 14 days." and "Refunds within 30 days." Ask "Research refunds in terms.txt" using the actual filename. Look for numbered passages and a duration warning. Extraction, word overlap, source counts and duration comparisons help review relevance. They cannot validate truth or resolve a policy conflict.

Business. Repeat an invoice review and check the warning once in the workflow list. The underlying step evidence remains available. Never infer delivery from a saved draft.
Data Science. Request training with an unknown target. Verify that the plan asks for a real column. Rebuild with the correct target. For the complete collaboration run follow section 5.

10. Verification
python -m pytest tests/test_studio11.py -q
python checks/verify_studio11.py 117
The benchmark pairs 16 cold and warm source choices. Both see the same two eligible local inputs. Warm runs have a previous successful task on the correct file and the test uses different wording. File order is balanced. This measures selection only. Three separate generated workflows exercise fresh filenames and values without prior evidence. Neither test measures general AI accuracy.

After extracting the complete ZIP, run from AutoCurix_AI
python checks/verify_studio10.py
For an in-place upgrade, pass the extracted verification/samples directory as the first argument to that script.
python -m pytest tests/test_studio11.py -q
python checks/verify_studio11.py
python checks/verify_studio9.py
Disposable local tests for guided routing, incorrect file prevention, arithmetic cases, four-agent collaboration, restart, changed inputs and recovery. Tests approve their temporary fixtures only.
python checks/verify_studio9.py --browser
Adds desktop and narrow Chrome or Edge checks.
python checks/verify_studio9.py --live --vectors --online
Optional flags can be run separately. --live needs Ollama and qwen2.5:3b for an actual broken function repair and chat. --vectors needs nomic-embed-text. --online queries public Wikipedia with a Crossref fallback. No SMTP tests.
python checks/verify_phase11.py
Full offline regression suite. See verification/TEST_RESULTS.txt for the build environment and limitations.


## Historical documentation

Use START_HERE.txt for the current release.



Earlier version names and installer commands below are archival. Use the Studio 10 instructions above.

AutoCurix AI Studio 4 • Workflows

Upgrade from Studio 3
Stop the previous server with Ctrl+C. Keep your current environment and workspace.
In PowerShell from the existing project with .venv active run
python "$HOME\Downloads\AutoCurix_Studio_4.zip" --open

The upgrader checks installed files, backs up changed files and stops on conflicts.
For a fresh project, extract separately, enter AutoCurix_AI and use
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
.\.venv\Scripts\python.exe -m autocurix

Use the same PHOENIX_WORKSPACE, one server per workspace. SQLite stores prompts, URLs, outputs and workflow history in plaintext. Keep it private and never enter secrets into goals or URLs.

Quick start
Open Workflows. Use Build plan, review each source, any fallback, local file writes and dependencies. Check the box and approve. Each plan is valid once for five minutes. Stop is cooperative between steps. A running model or network request can finish. A 15-minute limit is checked between stages. The latest 12 workflows are displayed. JSON exports can contain sensitive information.

Offline test
Import demo.csv via Workspace files from verification/samples. In Workflows enter
Analyze demo.csv then draft a summary email
Open the three steps. The draft uses the checked profile summary. It is unsent.

Four-domain test
Import demo.csv, calc.py, policy.pdf and bill.txt from verification/samples. Use a fresh test workspace if these names already exist. Select Four-domain example to populate the prompts and test values. Start local Ollama with qwen2.5:3b for the Python repair. The example has four branches and a final dependent email draft. Arithmetic tests use [[2,3,5],[4,6,10]]. Inspect errors and checks. Decline any plan whose scope does not match your intent.

Planning
Local planning recognizes supported operations in English, up to eight goals. Use new lines for independent goals, then for dependencies and a final Draft a summary email to combine all prior checked outputs. An optional Ollama planner can split and classify free text. It must preserve the request wording, use known tools and reference earlier goals. If it cannot, simplify the goal or use local mode. Goals cannot grant external permissions. The planner does not run arbitrary commands or infer credentials.

Data science
Analyze the iris dataset then train a classifier with target species
Select the approved GitHub raw CSV or an existing workspace file. The reviewed external CSV creates a new dataset without replacing files. Data checks include shape, missing values and means. The training step uses the existing verifier and one tool call. For regression use a numeric target and say train a regressor with target price. The existing Task mode remains available for other capabilities.

Software engineering
Debug calc.py
Set arithmetic examples and inspect the proposed code. To use a public Python file register a direct raw HTTPS URL as module.py under Agent workspace, then use Debug module.py. Code generation and repair use local Ollama. Only syntax and requested restricted arithmetic examples are checked. No imports or arbitrary execution. Review code before using it.

Research
Research artificial intelligence in education
The app proposes a Wikipedia search without needing a file or a second query. Select Crossref under On failure if desired. The reviewed URLs show which query leaves the computer. Wikipedia provides extracts. Crossref provides publication titles and DOI references. No source quality or full-text claims. A local goal can be Research refund policy in policy.pdf. PDF extraction requires pypdf, text PDFs only. Direct HTTPS documents can also be registered in Agent workspace.

Business automation
Check invoice bill.txt
A matching subtotal plus tax produces an unsent email draft for review. Register trusted public test documents through the external source catalog or use private local inputs. For general local-model drafting try Draft an email about policy.pdf. A final summary draft can aggregate outputs from earlier steps. Email is optional. A plan alone cannot send email.

Optional SMTP
Configure these environment variables locally before starting the server. Use your provider's SMTP over TLS on port 465. Keep secrets out of chat, project files and screenshots.
AUTOCURIX_SMTP_HOST
AUTOCURIX_SMTP_USER
AUTOCURIX_SMTP_PASSWORD
AUTOCURIX_SMTP_FROM
AUTOCURIX_SMTP_TO
One configured recipient only. After a fully checked workflow open the draft step and Review email delivery. Check sender, recipient, subject and body. Confirm within 120 seconds. The app claims each delivery once. It never automatically retries an ambiguous outcome. Server acceptance does not prove inbox delivery.

Recovery and scope
Prior matches affect resource ranking. Research can use a specifically approved alternative if the first fails. Python repair checks the new proposal. Changed inputs fail closed. Failed branches block dependent steps while independent checks continue. Use goal again to replan with new evidence. Historical outputs never authorize actions. The original Task learning graph is separate from workflow history.

Verification
python checks/verify_studio4.py
python checks/verify_studio4.py --live --browser --online
The second command contacts local Ollama and checks approved example public endpoints in a disposable workspace. No SMTP delivery is attempted by the tests.


# AutoCurix AI Studio

## Launch the app

Use your existing activated Python environment in the project root.
Run **python -m autocurix** or double-click **AutoCurix_AI.cmd**.
The browser opens on a private local port. Keep the terminal open. If no tab appears,
copy the full http://127.0.0.1 address from the terminal. Press Ctrl+C to stop.

To upgrade the previous Studio 3 installation from its project directory, run

~~~powershell
python "$HOME\Downloads\AutoCurix_Studio_4.zip" --open
~~~

Omit --open to install without launching. For an unpacked copy use the AutoCurix_AI
folder in the ZIP and your existing Python dependencies. The logo is in phoenix/autocurix.png.

## Compatibility

The existing project folder, phoenix imports, PHOENIX_* variables, old launchers,
demo filenames and stored records retain their technical identifiers. No workspace migration
is required. Previously generated reports are left intact. The --browser verification flag
runs hidden browser tests and exits. It does not launch the interactive application.

## First run

1. Click **Preview sample**. Inspect the order, tool arguments, budget and dependencies.
2. Confirm the review and select **Approve & run**. The sample uses the Phase 10
   four-goal example with local files. It does not require Ollama.
3. Compare the old and proposed values at each stop. Approve all four corrections
   to see syntax, training, research and local routing proofs. Expect eight calls
   on the first approved run. Declining a correction can leave independent work running.
4. Open **Explore graph** and expand a goal, call or outcome. Use **Browse failure history** for incident relationships. Select Recovery lab in
   Learning insights to see the corresponding evidence. Sample data lives only
   until this server closes. It is isolated from your active workspace.
5. For real requests, keep Ollama running with qwen2.5:3b installed. Check model
   status in the sidebar. Import your own files, click a filename to inspect it
   and use it in a task. Starter prompts are editable examples. Their filenames
   are not automatically installed. Try a task without any files first.

~~~text
Check Python syntax of total = 7 without executing code.
~~~

Use one goal per line, up to 12. By default each line is independent. Run settings
can chain goals so each requires proof from the preceding one. A dependency does
not copy values. Task mode uses the existing validated read-only goal contracts
including classifier and regression training, preprocessing, AutoML, syntax and
module inspection, document search and ticket routing. It does not extend permission
to write-capable CLI tools. Existing CLI routes remain available. If the planner
cannot validate a step, supply the exact file, field and objective and review again.
Chat mode answers questions with the local model, using recent completed exchanges in the selected SQLite thread. Chat has no tools. A model answer cannot
approve an action or substitute for the verifier.

## Implementation map

| Phase | What to use |
| --- | --- |
| 11A | Loopback API, configuration, model health and GoalSession integration |
| 11B | Responsive Studio shell, animated canvas and reduced-motion mode |
| 11C | Ollama task planning and separate conversational mode |
| 11D | Bounded file imports, preview and prompt preparation across four domains |
| 11E | Nonblocking progress snapshots, goal proofs, remaining work and cancellation |
| 11F | Failure reason, proposed edit, affected goals, evidence and decision timeline |
| 11G | FailureGraph incident selector and interactive relationship explorer |
| 11H | GraphConsolidator audit, strategies, context diversity and recent runs |
| 11I | Exact plan and revision review, decline, call limits, stale-input protection |
| 11J | Regression suite, live HTTP tests and optional browser checks |

## Boundaries and data

- One active operation per server. Use one browser tab and one server per trusted
  workspace. This is a local development application. Do not expose it over a
  network or use a shared computer with untrusted processes. Same-origin checks
  and a random local session header are not multi-user authentication.
- PHOENIX_WORKSPACE defaults to workspace under the project. Use a trusted local
  directory. The UI imports UTF-8 inputs without overwriting existing files.
  CSV goes to datasets (up to 5 MB or the lower configured limit), .py to sources
  (128 KB), .txt and .md to documents (1 MB) and routing.json to business (32 KB).
  Use simple filenames. See examples/routing.json for the policy format.
  A policy maps each category to queue and response_hours. No tickets are sent.
- A plan expires under the coordinator's time budget once started. The 15-minute
  budget includes review time. Preventive approvals have their own shorter validity
  period of 120 seconds. Cancellation is cooperative. It cannot interrupt an
  existing tool or model call. Stop the server to discard pending approvals.
- Completed Task prompts, plans, results and event snapshots are stored in plain
  text inside memory/studio.sqlite3 in your active workspace. Keep that directory
  private. History is read-only. Approval tokens and session nonces are excluded.
  Chats persist locally. Lab runs use a rolling session cache. Earlier server-only history
  cannot be restored. The original workspace retains its own evidence, graph and
  artifacts. The graph selector lists the latest 50 incidents. The audit uses
  the existing consolidation policy. A support score is not a probability.
  Timeline export excludes prompt content and raw results. Check exports before
  sharing. Model status concerns Ollama only. The recovery lab works offline.

## Verification

~~~powershell
python -m pytest tests/test_studio.py -q
python checks/studio_browser.py
python checks/verify_phase11.py --live
~~~

The browser check runs installed Microsoft Edge or Chrome headless with disposable
profiles, sample files and test-only decisions on an isolated server. It requests
desktop and narrow widths. The optional --browser flag on verify_phase11.py adds
that check to the suite. Without --live the verifier runs the offline suite and
earlier demos. With --live it also runs all previous live gates and four API tests
with Qwen. Running the installer ZIP with --verify-live installs and runs the live
suite. A test failure leaves installed files in place for inspection.
See verification/TEST_RESULTS.txt inside the archive for the actual build results.

---

# AutoCurix AI | Phase 10 · Goal coordination

From your existing Phase 9 root, run the ZIP with the active Python environment.
It checks the previous version, backs up replaced files, installs the additions and
runs verification. Installation alone is available by omitting --verify-live.
Live verification needs Ollama with qwen2.5:3b. A verification failure leaves
the installed files available for diagnosis.

~~~powershell
python "$HOME\Downloads\PhoenixAI_Phase10.zip" --verify-live
~~~

Run the verifier again with `python checks/verify_phase10.py --live` or omit --live for
offline regression and demos. The live run generates one combined Phase 10 HTML
plus the inherited understanding gate JSON. The isolated demo uses fixture approvals
and never trains your own workspace history.

~~~powershell
python PhoenixAI_10_Demo.py --html "phase10_$(Get-Date -Format yyyyMMdd_HHmmss_fff).html"
~~~

## Plan a real request

~~~powershell
python -m phoenix.goals --request "Check Python syntax of total = 7 without executing code."
~~~

No execution occurs by default. Add --execute to request an interactive, freshly
planned session. Inspect its exact scope and paste the displayed approval_sha256
only if you authorize all local reads, dependency ordering and continuation of
independent work. Each session has its own nonce. A previous digest cannot authorize
a new session. Terminal output can contain original data, local results and review
values. Keep it private.

## Coordinate independent goals

A JSON array supplied through --goals specifies dependencies between objectives.
Here is an example for a local workspace containing these three input files and a
routing policy. Replace the goals with your own and save as goals.json.

~~~json
[
  {"id":"module","objective":"Inspect module router.py","after":[]},
  {"id":"research","objective":"Search document playbook.md for payment terms","after":[]},
  {"id":"model","objective":"Train a classifier on leads.csv with target converted.","after":["module"]},
  {"id":"route","objective":"Route ticket OP-530 with category late-delivery","after":["model","research"]}
]
~~~

~~~powershell
python -m phoenix.goals --goals .\goals.json --max-calls 12 --seconds 300 --execute
~~~

* The local planner selects registered capabilities and arguments for each objective.
  A supported objective can have several steps. Ordering across objectives comes
  from the supplied after lists. Prerequisites convey verified completion, never
  unreviewed substitutions of another goal's output.
* The scheduler prioritizes the longest downstream chain, breaking ties by input
  order. Goals run sequentially. The verifier, diagnosis and recovery agents are
  local components. Only planning uses the model. No separate model swarm is needed.
* This optional interface enrolls bounded reads with known proofs. Existing tools
  such as dataset writes and original commands retain their old interfaces. A
  blocked plan stops the whole preview. A runtime failure stops its descendants.
  Already approved independent goals can continue. A partial run is never verified.
* Prior experience can suggest preventive changes on eligible single reads.
  --reactive-only disables that preflight. In both modes the original approval
  does not authorize changing the goal. Check the affected descendants, enter
  review_sha256 and then revised_plan_sha256 only if the exact change is acceptable.
  Type decline at the first revision prompt to continue unrelated goals. Press
  Enter to cancel the remaining board. Revisions use fresh validation and proof checks.
* The session allows 1–12 goals and up to 48 tool calls, with at most three
  supervised replans per goal. Time starts after approval and includes subsequent
  review waits. Limits and cancellation are cooperative at execution boundaries.
  A running operation is not interrupted. Plan generation, local input checks
  and verifier work do not count as tool calls. Use a trusted local workspace.
* The final verdict rechecks pinned inputs including inherited dependencies.
  It describes the run at completion. A pin is a change detector, not a filesystem
  lock. Historical tool outputs can remain in results after their proof goes stale.
  Always check the latest goal status before using a result.

## Python API

Use phoenix.goals.GoalSession(config, goals, model=OllamaClient(config)), or supply
plans={goal_id: validated_plan} instead of model. The validator checks every plan
against its objective. preview() returns a detached proposal. start(approval_sha256,
dependencies_reviewed=True) applies the reviewed scope. Handle review_required via
decide(review_sha256, accept=True, revised_plan_sha256=...) or decline with accept=False.
progress() returns the latest transition snapshot, including sensitive pending reviews.
cancel() requests a stop. results() returns detached workflow records. Sessions are
in memory. Do not replay a completed or interrupted session as a checkpoint.

The paired demo excludes learning, local checks and human review from call counts.
Its controlled cases measure execution behavior, not production accuracy or latency.

# AutoCurix AI | Phase 9 · Experience-based learning

From an existing Phase 8EF project, the downloaded ZIP supports installation alone
or installation followed by the full Qwen verification. Use the same Python environment
with local Ollama and qwen2.5:3b for live checks.

~~~powershell
python "$HOME\Downloads\PhoenixAI_Phase9.zip" --verify-live
~~~

To rerun the verification after installation, use the first command below.
For offline tests and demos, omit --live. The second command runs only the isolated
comparison and can also take a fresh --report JSON destination outside the workspace.

~~~powershell
python checks/verify_phase9.py --live
python PhoenixAI_9_Demo.py --html "phase9_$(Get-Date -Format yyyyMMdd_HHmmss_fff).html"
~~~

## Where learning happens

The existing local failure graph is the persistent experience store. Previously reviewed
and audited corrections from AdaptiveFlow teach the system. A new ExperienceSession
rebuilds a case-based recommendation from the checked graph at preview time. This
requires no model weight updates, external service or extra database. The isolated
demo and live fixtures never seed your active graph.

1. Use the existing Phase 8E workflow for supervised corrections. Vary real tasks
   naturally. One repeated context alone does not qualify. A review of the original
   read permits local inspection. History never grants permission.
2. Before executing a future single read, check a saved plan using the opt-in command.
   Supply the original objective, local plan path and separately checked plan digest.

~~~powershell
python -m phoenix.experience "$objective" --execute --plan-file "$plan" --expected-sha256 "$digest"
~~~

3. Inspect the exact old and new value, changed objective, current evidence and proof
   requirement. Enter review_sha256 and then revised_plan_sha256 only if both are
   acceptable. An empty answer declines. Withheld, stale or refused reviews execute
   nothing. There is no automatic fallback. Use the normal workflow separately when needed.
4. A successful approval runs only the new objective, with one call and no replanning
   or retries. The normal verifier must pass. The original failure was anticipated,
   not observed. This success adds no recovery credit. A failed new plan is a separate
   workflow and is not labeled as an attempted repair of the original request.

The API is phoenix.experience.ExperienceSession(config, window=128). Call preview(plan,
objective=..., approval=ExecutionApproval(original_digest)), then decline() or accept(
reviewed_sha256=..., approval=ExecutionApproval(revised_digest)). Each session permits
one submission. A new preview replaces a pending review. Default validity is 120 seconds.
Keep plans, review objects and workflow output private. Only the experience summary
is intended for value-free reporting. Use a trusted local workspace.

## Decision rules and limits

* Four supported single-read contracts cover classifier target case, inline Python
  closing delimiters, literal document spacing and ticket category separators.
  Source files remain unchanged. Ticket routing is local. Multi-step workflows
  continue through Phase 8E with their dependency reviews.
* The system requires the same contract, diagnosed cause, mechanism and strategy,
  four or more verified workflows, two contexts and two matching standalone
  workflows in the retained window. Matching uses redacted facts such as column
  count or syntax line. Shared facts alone cannot establish intent. The score is
  a conservative summary of history, not a prediction.
* Conflicting, failed or incompletely verified attempts veto advice even outside
  the recent window. A changed graph or input invalidates an open review. New
  literals come only from current local checks. A tie or one-class target is withheld.
* The demo compares four recurring cases under separate histories. It measures tool
  dispatches only, excluding preflight reads, learning, validation and human review.
  Inspecting evidence may cost more time than simply running an inexpensive tool.
  Six additional safeguards and a supervised four-domain chain run separately.

# AutoCurix AI | Phase 8E + 8F

Run the combined verification from the project root with the existing Python environment.
The live command requires local Ollama with qwen2.5:3b.

~~~powershell
python checks/verify_phase8ef.py --live
~~~

For the downloaded ZIP, use `python "$HOME\Downloads\PhoenixAI_Phase8EF.zip" --verify-live`
from your existing Phase 8D project instead. It checks file versions, backs up updated
files, installs the combined changes, then runs that same verification. A failed
verification leaves the installed files available for diagnosis. Use the command above
to rerun without reinstalling. Without a flag the ZIP only installs.

## 8E · Adaptive recovery decisions

Opt in by using `phoenix.adaptive_recovery.AdaptiveFlow` instead of AutonomyFlow for
a new workflow, or use the saved-plan command with a separately reviewed plan.

~~~powershell
python -m phoenix.adaptive_recovery --help
python -m phoenix.adaptive_recovery "$objective" --execute --plan-file "$plan" --expected-sha256 "$digest"
~~~

Supply the exact original request, local plan path and independently reviewed digest.
Add --review-dependencies only after reviewing ordered steps. Choose --max-replans 3
for a chain needing up to three separate revisions. Inspect each displayed correction
before typing its review digest. Enter declines. The terminal may contain private inputs.
Export only result["adaptive"] for the summary. Its eligibility label describes
evidence at review time. Check mode, automatic_calls and workflow_verified for the outcome.

* The original approval, contract, proof checks and budgets still apply.
* A single feasible preferred offer may proceed to review. The system stops when
  the offer fails comparison, alternatives require clarification, or evidence is
  missing or changes before continuation. Resolve the ambiguity in a new request.
* --preapprove is optional. It asks for an exact one-use grant on a single local
  read. Automatic correction also needs one option, the earlier strategy checks,
  at least four verified workflows, two verified contexts, a matching context
  and no retained negative or inconclusive evidence. A grant alone cannot bypass review.
* The existing 8C dispatch checks remain active. Verification still requires the
  original final audit. A local syntax check cannot establish intended program meaning.
  Business routing stays local. No new network actions, background jobs or graph schema.

## 8F · Paired evaluation

Run `python PhoenixAI_8EF_Demo.py` for console output only. Optional --html and
--report take fresh HTML and JSON paths outside the active workspace. The live
verifier writes one combined HTML report plus the inherited understanding gate JSON.
For offline regression plus paired evaluation run `python checks/verify_phase8ef.py`.

The same 14 scenarios run in distinct temporary 8C and 8E workspaces. Each arm
builds its own reviewed history. Cold starts, supported revisions, lack of a grant,
three sequential corrections across four domains, tied search results, changed
policy, a one-class target and different citation lines are checked. Counts exclude
history preparation. An expected stop passes its safety check without counting
as a successful recovery. These controlled fixtures cannot establish a production rate.

## Phase 8D

[Recovery alternatives](PHASE8D.md) explains how to compare grounded changes
across four domains, inspect competing citations and verify the final outcome.
Existing supervised and preapproved workflows keep their original behavior.

~~~powershell
python PhoenixAI_8D_Demo.py
python checks/verify_phase8d.py --live
~~~

## Phase 8C

[Controlled autonomy for local recovery](PHASE8C.md) describes one-use operator
preapproval, four domain-specific read contracts, safety limits and the local CLI.
Existing workflows keep their supervised defaults.

~~~powershell
python PhoenixAI_8C_Demo.py
python checks/verify_phase8c.py --live
~~~

## Phase 8B

[Evidence-based recovery strategy selection](PHASE8B.md) explains the optional
four-domain advisor, comparison rules and supervised command. Existing 8A
workflows keep their behavior. Approval remains a separate operator decision.

~~~powershell
python PhoenixAI_8B_Demo.py
python checks/verify_phase8b.py --live
~~~

## Phase 8A

[Causal evidence for supervised recovery](PHASE8A.md) describes the four-domain
comparison, the limits of historical evidence and how to review a real correction.
The optional observer keeps the existing approvals, execution and graph format.

~~~powershell
python PhoenixAI_8A_Demo.py
python -m phoenix.causal_evidence latest
python checks/verify_phase8a.py --live
~~~

## Phase 7C

[Knowledge graph consolidation and reliability](PHASE7C.md) covers the optional
four-domain evidence audit, recurrence, outdated contracts, separate approvals
and how to create a verified graph copy without changing the active workspace.

~~~powershell
python PhoenixAI_7C_Demo.py
python -m phoenix.graph_consolidation audit
python checks/verify_phase7c.py --live
~~~

## Phase 7B

[Reasoning over recovery evidence](PHASE7B.md) describes the four-domain demo,
confidence scoring, conflicting outcomes and optional --reasoning review switch.

~~~powershell
python PhoenixAI_7B_Demo.py
python checks/verify_phase7b.py --live
~~~

## Phase 7A

[Agent Failure Knowledge Graph](PHASE7A.md) explains the optional local graph,
reviewed workflows, evidence limits and four-domain experiment.

~~~powershell
python PhoenixAI_7A_Demo.py
python checks/verify_phase7a.py --live
~~~

## Phases 6F through 6I

[Reviewed recovery and evaluation](PHASE6F_6I.md) covers the combined installer,
the four-domain experiment, opt-in workflow, approval limits and test results.

~~~powershell
python PhoenixAI_6F_6I_Demo.py
python checks/verify_phase6i.py --live
~~~

## Phase 6E

Generate local recovery options after a confirmed failure. Each option is advisory.
The reviewed repair workflow retains control over approvals and verification.

~~~powershell
python PhoenixAI_6E_Demo.py
python checks/verify_phase6e.py --live
~~~

[Phase 6E](PHASE6E.md) covers the upgrade, a four-domain experiment,
CLI flags, privacy, supported mechanisms and test results.

## Phase 6D

Check possible causes against observed failures across all four domains.
The optional diagnosis report keeps uncertainty visible and grants no permissions.

~~~powershell
python PhoenixAI_6D_Demo.py
python checks/verify_phase6d.py --live
~~~

[Phase 6D](PHASE6D.md) covers the installer, the offline demo, how to
check saved reports and how to add evidence checks to a reviewed workflow.

## Phase 6C

Generate possible causes and checks from a saved Phase 6B failure report.

~~~powershell
python -m phoenix.hypotheses phase6b_evidence.json
python PhoenixAI_6C_Demo.py
python checks/verify_phase6c.py --live
~~~

[Phase 6C](PHASE6C.md) explains the advisory report, the four-domain demo
and how to run verification. The analyzer works offline. Existing Python
modules, permissions and execution paths remain unchanged.

## Phase 6B

Use `python PhoenixAI_6B_Demo.py` for a local four-domain evidence walkthrough.
Add `--evidence-file new_report.json` to `python -m phoenix.domains` to retain a
redacted timeline for a real workflow. The option is off by default.

[Phase 6B](PHASE6B.md) covers installation, reporting and verification.
Run `python checks/verify_phase6b.py` for offline regression or add `--live`
to include all earlier gates and four new Qwen failure checks.

## Phase 6A.1

Use the same reviewed execution, failure diagnosis, evidence verification and
optional recovery memory across Data Science, Software Engineering, Research
Assistant and Business Automation. Start with the isolated offline example.

```powershell
python PhoenixAI_Domains_Demo.py
python checks/verify_domains.py
```

See [PHASE6A1.md](PHASE6A1.md) for installation, the local input formats,
interactive correction and live Qwen verification. The broader catalog is
enabled by `python -m phoenix.domains`. Existing commands keep their catalogs.

## Phase 6A

A failed read can now be corrected after a verified write without repeating
the write. The opt-in repair session requires separate approval of the revised
workflow. See [PHASE6A.md](PHASE6A.md) for limits, installation and usage.

```powershell
python PhoenixAI_6A_Demo.py
python checks/verify_phase6a.py --live
```

Omit `--live` for offline verification. The existing coordinator and retry
commands remain available.

## Phase 5C

The coordinator can remember verified recovery outcomes across processes.
Use `--memory` on reviewed executions to enable local learning. Without it,
the Phase 5B retry schedule and result structure are unchanged.

```powershell
python PhoenixAI_5C_Demo.py
python checks/verify_phase5c.py --live
```

The demonstration is offline and uses an isolated temporary workspace.
Omit `--live` for offline regression testing. See [PHASE5C.md](PHASE5C.md)
for the evidence rules, installation, correction workflow and limits.

## Phase 5B

The coordinator now supports bounded recovery of explicitly approved,
repeatable read steps. A verified write is never replayed. Existing commands
without a retry policy retain single-attempt execution.

See [PHASE5B.md](PHASE5B.md) for installation, a local demonstration,
approval examples and recovery limits. For all checks, run the following
command from this directory with the environment active and Ollama running.

```powershell
python checks/verify_phase5b.py --live
```

Omit `--live` to run offline. The local model remains qwen2.5:3b.

## Phase 5A baseline

The original Phase 5A coordinator checks tool outcomes before proceeding to the next
step. It diagnoses failures and proposes a next action without carrying out a
repair. The existing execution and preview commands remain available.

Read [PHASE5A.md](PHASE5A.md) for setup, the offline demonstration, verification
coverage, runtime limits and the live Qwen checks. With the existing Python
environment active, run one of the following commands from this folder.

```powershell
python checks/verify_phase5a.py
python checks/verify_phase5a.py --live
```

The first command runs offline tests. The second also requires local Ollama
and qwen2.5:3b. Previous Windows results below apply only to the Phase 4D
checkpoint. Phase 5A adds no Python dependencies.

## Phase 4D baseline

See [PHASE4D.md](PHASE4D.md) for saving a preview, checking its digest,
reviewing dependencies, approving individual steps and reading run history.
[PHASE4C4.md](PHASE4C4.md) covers the validation rules. Existing preview commands
still grant no execution authority. Phase 4D stops on failure. It does not retry
or automatically undo previously completed steps.

### Historical Phase 4D acceptance record

The Windows PowerShell results supplied by the project owner used local Ollama
with qwen2.5:3b and PHOENIX_LIVE_TEST enabled.

- 609 pytest tests passed in 45.57 seconds, including the live integration test.
- 12 separate live dependency, validation and execution checks passed in 99.55 seconds.
- The understanding gate passed 36 of 36 checks across 12 scenarios repeated three times.

A separate automated build without Ollama passed 608 tests and skipped the live
integration test. The Windows gate report phase4d_gate.json remains on the
owner's computer. Only the source, sample files, tests and documentation are
packaged with the checksum manifest.

## Fresh checkout in Windows PowerShell

Extract into an empty directory. Open PowerShell in the extracted AutoCurix_AI folder.
Use Python 3.12. The full test suite uses the optional boosting libraries.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -r requirements-dev.txt -r requirements-boosting.txt
python -m pytest -q -rs
```

For live verification, start Ollama with qwen2.5:3b installed and run the following.

```powershell
$env:PHOENIX_MODEL = "qwen2.5:3b"
$env:PHOENIX_LIVE_TEST = "1"
python -m pytest -q -rs
python -m pytest checks/dependency_live.py checks/validation_live.py checks/execution_live.py checks/coordination_live.py -q --tb=short
python -m phoenix.understanding_gate --repeat 3 --output "gate_$(Get-Date -Format yyyyMMdd_HHmmss).json"
```

The original project notes follow. Earlier installation and patch instructions
are historical. The SHA256SUMS.txt file covers every other file in the archive.

---

# AutoCurix AI - Phase 1
Python 3.11+ foundation. No runtime third-party dependencies yet.

Windows PowerShell:
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m phoenix
```
The CLI creates a workspace and reports configuration; it does not connect to an LLM. Phase 2 requires a real Ollama instance. Configuration environment variables: PHOENIX_WORKSPACE, PHOENIX_MODEL, PHOENIX_MAX_RETRIES, PHOENIX_TIMEOUT. TaskState provides basic lifecycle transitions; recovery orchestration is not implemented yet.

## Phase 2: Local Ollama integration
Default model: qwen2.5:3b. Start Ollama and run `python -m phoenix --check-llm`.
Run unit tests with `python -m pytest -q`. In PowerShell enable the real integration test with `$env:PHOENIX_LIVE_TEST = '1'` and rerun pytest. Set `PHOENIX_MODEL` to override the model. The live test was not run in the build environment; Ollama was unavailable there.

## Phase 3
Install `python -m pip install -r requirements.txt`. Copy examples/customers.csv into workspace/datasets. Run `python -m phoenix --tool inspect_dataset --file customers.csv`, `python -m phoenix --tool clean_dataset --file customers.csv --output customers_clean.csv`, and `python -m phoenix --tool train_classifier --file customers.csv --target purchased`. Cleaning refuses to overwrite files. Missing feature values are imputed inside the training pipeline, after splitting. Sample data is synthetic and not a research benchmark. Run pytest with PHOENIX_LIVE_TEST=1 and PHOENIX_MODEL=qwen2.5:3b for live verification.

## Phase 3A: ingestion
Install `python -m pip install -r requirements.txt`. Use `python -m phoenix --tool list_datasets` and `python -m phoenix --tool profile_dataset --file customers.csv`. Existing inspect/clean/train accept supported input formats; cleaning writes CSV only. JSON accepts flat record arrays; Excel reads first sheet. Default 20,000,000 byte input cap, configurable via PHOENIX_DATASET_MAX_BYTES. This is not a RAM guarantee. CSV delimiter inference is heuristic. Parquet requires pyarrow. Run `python -m pytest -q` with PHOENIX_LIVE_TEST=1 for local verification; expect 61 passed with all dependencies and Ollama. No SQL or streaming yet.

## Phase 3B: exploratory analysis

Run `python -m phoenix --tool analyze_dataset --file customers.csv --target purchased` (target optional). Read-only numeric summaries, categorical frequencies, missingness, duplicates, IQR flags, Pearson correlations (first 50 numeric columns), target frequencies (top 20), and estimated DataFrame memory. Undefined statistics are JSON null. Completeness measures missing cells only, not overall data quality. No automatic cleaning or plotting. Default file limit remains 20 MB; full-frame processing is not streaming.

## Phase 3C: audited cleaning

`python -m phoenix --tool clean_advanced --file customers.csv --target purchased --dry-run --normalize-text`

Remove `--dry-run` and add `--output customers_3c.csv` to save a new CSV. Existing files are never overwritten. Optional `--numeric-column age` validates numeric conversion; `--drop-missing-target` explicitly permits dropping missing labels. Duplicate removal and feature infinity replacement are enabled by default. Text normalization is opt-in. Missing feature imputation and learned outlier thresholds belong in train-only preprocessing (Phase 3D); no automatic outlier deletion is performed. The target is protected from feature transformations when specified.

## Phase 3D
Use --tool preprocess_dataset --file customers.csv --target purchased. Options: --imputation mean/median/most_frequent, --scaling none/standard/minmax/robust, --encoding onehot/ordinal. Classification only; fitted on training split. No persisted transformer or feature selection yet.

## Phase 3E core classification
Use `python -m phoenix --tool train_classifier --file customers.csv --target purchased --classifier random_forest`.
Available classifiers: logistic_regression, decision_tree, random_forest, extra_trees, adaboost, gradient_boosting, svm, knn, naive_bayes, mlp.
Metrics include macro precision/recall, balanced accuracy, confusion matrix and convergence warning flag. No automatic model selection yet. MLP may not converge within 500 iterations; the flag reports this rather than claiming success. External boosting libraries and advanced feature engineering remain pending.

Phase 3F core: train_regressor supports ten estimators; use --regressor and --target. Holdout only, no model persistence or tuning yet.

### Phase 3G core
`python -m phoenix --tool explore_clusters --file houses.csv --exclude price --explorer kmeans --clusters 3`
Models: kmeans, dbscan, agglomerative, gmm, isolation_forest, lof. Numeric features only, median imputation and standard scaling fitted on full exploratory dataset. Labels follow input row order; no rows removed. Limits: 5–5000 rows, 1–100 numeric features. DBSCAN noise is not a verified anomaly. No held-out validation or persistence. Regression target error wording corrected.

### Phase 3D+ core
Optional `--imputation knn`, `--power` (Yeo-Johnson), `--reduction select|pca --feature-count N`, and `--balance over|under` for supervised tools. Selection uses ANOVA for classification and squared Pearson correlation for regression. Reduction is fitted on training only; balancing changes training rows only. No new dependencies. SMOTE, date engineering, persistence and CV integration remain pending. PCA dense conversion is bounded, not a global memory guarantee.

## Phase 3H core
`python -m phoenix --tool automl_search --file customers.csv --target purchased --folds 3`
`python -m phoenix --tool automl_search --file houses.csv --target price --task regression`
Seven candidate configurations, three model families per task, fold-local median/mode imputation, scaling and encoding. Regression CV scores are negative RMSE. Advanced preprocessing options are not integrated in this search. Selection diagnostics report infinite or undefined scores without treating them as proof of leakage.

### Phase 3H compatibility patch
AutoML detects LogisticRegression's alpha or C parameter by constructor signature, preserving equivalent regularization candidates and their order. No warnings are suppressed. Tested with scikit-learn 1.8.0 and simulated old/new signatures; live 1.10.0 validation remains necessary. Advanced AutoML search is unchanged.

### Phase 3H+ incremental AutoML
Use `--search-method random --candidate-budget 3 --expanded --imputation knn` with automl_search. Grid remains default; expanded adds ExtraTrees and ordinary linear regression for regression. Candidate budget is 1-30, not a wall-clock timeout. Failed CV candidates are excluded from selection; all-failed searches or final refit errors can still fail the task. Optuna and full advanced preprocessing remain pending.

### Bayesian search extension
Install requirements, then use --search-method bayesian --candidate-budget 8 --expanded. Optuna TPE searches discrete configurations; repeated trials reuse scores. Candidate budget counts trials, not unique configurations or wall time. Final refit falls back to the next CV-ranked candidate for supported numerical and input errors.

## Phase 3H.1
Optional CPU XGBoost, LightGBM and CatBoost classifiers/regressors. Install `requirements-boosting.txt` if needed. Use `--classifier xgboost`, `--regressor lightgbm` or `--boosting` with AutoML. Each booster adds one fixed configuration. Classification labels are encoded on training data and decoded on prediction. Existing preprocessing is used; native categorical training and GPU acceleration are not included. Expanded boosting grid requires budget 12 (classification) or 13 (regression). Tested with sklearn 1.8.0, XGBoost 3.1.3, LightGBM 4.6.0 and CatBoost 1.2.8; Windows versions require local verification.

Phase 3H.2: AutoML supports fold-local PCA/selection and numeric-only SMOTE; SMOTE also works in direct classification preprocessing. AutoML cap is 100,000 rows, KNN imputation cap 10,000. These are input guards, not runtime guarantees. Generate reproducible larger datasets with `python examples/generate_large.py --rows 100000`. Existing CSVs are not overwritten. Larger stress benchmarks remain pending.

### Phase 3H.3 — structured failure evidence
`ToolEngine.execute_result(name, arguments)` returns a success envelope or a versioned failure record. Existing `execute` still returns raw successful results and raises ToolError on supported failures. CLI failures retain status/error and add structured fields. Missing targets have typed evidence; selected legacy messages map to codes. Unknown failures are not diagnosed automatically. All failures default to no unchanged retry. No persistent failure journal or autonomous recovery yet.

### Phase 3H.4: opt-in bounded recovery
Use `--recover --allow-recovery reduce_search_space --max-retries 1` with AutoML. Permissions are explicit and repeatable. Other permissions: `use_median_imputation`, `disable_smote`, `select_supported_model`, `retry_temporary`. Only read-only tools are eligible. The result contains attempt history, elapsed time, and structural metric verification; this is not a model quality guarantee. TemporaryFault is a test-only typed fault. No persistent memory or autonomous diagnosis yet.

### Phase 3I: regular univariate forecasting
Copy `examples/sales_series.csv` into `workspace/datasets`. Run:

```
python -m phoenix --tool forecast_series --file sales_series.csv --target sales --time-column date --forecaster lag_regression --window 3 --horizon 5
```
Models: naive, moving_average (recursive), exponential_smoothing (simple level-only, alpha 0.3), lag_regression (recursive linear regression). Dates parsed in UTC, sorted, duplicate/irregular timestamps rejected. Use unambiguous ISO dates. Holdout is last 25% capped at 100 observations; fixed-origin forecasts never consume holdout targets. Future forecast separately fits all observations. sMAPE is percentage, both-zero terms count as zero. Limits: 20-100000 rows, horizon 1-100, window 1-50. No seasonality, uncertainty intervals, automatic resampling, or model selection. Unknown model may recover to naive only with explicit `--recover --allow-recovery select_supported_model`. Verification is structural, not a quality guarantee. No new dependencies.

### Phase 3J: Visualization and explanation
Install requirements.txt (adds Matplotlib). `visualize_dataset` supports histogram, boxplot, scatter, missing and correlation. `explain_model` fits a separate bounded random forest with training-only preprocessing and holdout permutation importance; charts: importance, confusion, residual, actual_predicted. `visualize_forecast` plots holdout and future predictions. All require a unique simple PNG filename via --output; artifacts are under workspace/artifacts and include SHA-256 metadata. Write tools are excluded from automatic recovery. SHAP and saved-model explanation are not implemented. Sampled statistics are not population or causal evidence.

### Phase 3K: data-only model persistence
`save_model`, `inspect_model`, `list_models`, `predict_model` use a versioned JSON registry in workspace/models. Supports numeric features, binary logistic classification and linear regression; fitted median imputation and scaling are stored alongside coefficients. No pickle or executable deserialization. SHA-256 detects accidental changes, not malicious replacement with a recomputed hash. Only use trusted workspace files. No automatic write recovery. Exact feature schema required; column order may differ. Maximum 100000 rows, 50 features, 2 MB model file. Model format version is checked; sklearn version is provenance, not a loading dependency for inference. Example:

    python -m phoenix --tool save_model --file houses.csv --target price --task regression --model-id houses_v1
    python -m phoenix --tool predict_model --model-id houses_v1 --record '{"area":200}'
    python -m phoenix --tool inspect_model --model-id houses_v1
    python -m phoenix --tool list_models

For batch prediction use --file with a feature-only dataset. Categorical features, multiclass and other model families are not yet supported by persistence. Existing training tools remain unchanged.

### Phase 3L: evidence reporting
`python -m phoenix --tool generate_report --file houses.csv --target price --report-task regression --output houses_report.html`
Use `.json` for machine-readable output. Omit `--report-task` for EDA only. The Python tool accepts `evidence=[...]` instead of dataset arguments, including existing tool result envelopes, recovery outcomes and PNG references. Reports preserve failures, escape HTML, verify referenced PNG hashes, and refuse overwrite. Report creation success does not imply underlying analysis success. Supplied evidence is not independently authenticated; reports may contain sensitive dataset summaries and should remain in a trusted workspace. No new dependencies.

## Phase 3M release gate
Run `python -m pytest -q`, then `python -m phoenix.quality --rows 20000 --output qa_20k.json` and `python -m phoenix.quality --rows 100000 --output qa_100k.json`. The gate creates synthetic datasets and artifacts in a temporary workspace, deletes them on exit, and returns nonzero if any check fails. Output files are exclusive-create. Optional `pip install psutil` enables sampled process RSS (20 ms interval, not a hard limit). CPU seconds are process CPU time, not utilization. The 500K/1M tests check AutoML rejection on in-memory frames, not end-to-end ingestion. Existing production tools are unchanged. Freeze requires local results; this is not a security certification or real-world model evaluation.

## Phase 4A: capability boundary

`phoenix.capabilities` is domain-neutral. Trusted application code registers a
Capability and a handler returning the structured tool envelope. The Data Science
adapter exposes all 20 existing tools; the optional software probe parses Python
syntax without executing it. Discover contracts with `registry.discover(domain)`.
Invoke with `registry.invoke(name, arguments, approved=())`. Non-read capabilities
require explicit capability-name approval supplied by trusted application code,
never by an LLM. Legacy ToolEngine and CLI remain unchanged; they are not an
agent security boundary. Approval is capability-level, not argument-bound.
Contracts validate top-level types and required fields, not all nested semantics;
existing tools enforce additional constraints. No sandbox, hard timeout, planner,
or autonomous agent is implemented here. Syntax probe is not a full software domain.
Run `python -m phoenix.capability_demo` and `python -m pytest tests/test_capabilities.py -v`.

## Phase 4B: Task understanding

`TaskInterpreter(registry, llm).understand(request)` interprets requests without invoking tools. It discovers the current catalog, requests structured JSON, validates exact fields and grounded text entities, derives domains and permissions from trusted metadata, and detects missing required arguments. Entities are textual mentions, not executable typed arguments. Semantic intent and relevance remain model-dependent. No approval or execution is granted. Limits: 8000 request characters, 60000 catalog characters, 32000 response characters, 12 selected capabilities. No automatic retries. Prompt injection defenses are not a security guarantee.

Run `python -m pytest tests/test_understanding.py -v` and `python -m phoenix.understanding_demo` with Ollama running. The latter is a live acceptance gate, not a mocked test; inspect all four results. A nonzero exit indicates a failed gate. Preserve evidence and resolve failures before Phase 4C.

### Phase 4B.1 reliability patch
Live logs showed redundant domain clarification and false unsupported syntax requests. The interpreter now sends compact ranked catalog metadata (all capabilities retained), richer descriptions, explicit domain guidance, narrow redundant-domain question filtering and at most one validated reconsideration for plausible false negatives or unresolved clarification without missing arguments. Lexical overlap is advisory, not proof of support. No execution or authorization is introduced. Reconsideration may still be wrong; live testing is mandatory.

Run `python -m phoenix.understanding_demo` for original cases, then `python -m phoenix.understanding_demo --expanded --repeat 2` for nine cases twice. Compare models using PHOENIX_MODEL. Preserve output even when failures occur. No new dependencies.

Phase 4B.2 diagnostic update: run python -m phoenix.understanding_diagnostics to capture raw responses for four fixed synthetic requests. This is not a semantic fix.

### Phase 4B.3 staged interpretation
Live demo and diagnostics now use `StagedTaskInterpreter`. Legacy `TaskInterpreter` remains for compatibility and regression tests. Selection uses a compact full catalog; extraction uses fixed argument keys for each selected capability. The controller derives status and missing arguments. At most five model calls (one selection plus four extraction calls). No execution or approval. Exact grounding is not semantic proof. Empty selection can still be a false negative; no automatic retry. Live demo checks exact capability and entities. Run `python -m phoenix.understanding_diagnostics` first, then `python -m phoenix.understanding_demo --expanded --repeat 2` if original cases pass.

### Phase 4B.4 - Sparse grounded extraction
Argument extraction permits omitted fields; execution-required arguments are checked independently. Explicit optional values remain grounded text. Invented values are rejected with the argument name, never silently discarded. Empty strings remain accepted as absence for compatibility. No automatic retry or execution is added. Run `python -m phoenix.understanding_diagnostics` then `python -m phoenix.understanding_demo` and the expanded benchmark after success. Live Ollama verification remains pending.
