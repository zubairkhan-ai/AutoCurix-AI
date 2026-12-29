# Verification report

This release adds documentation, examples, presentation assets and external test tools. The application payload remains byte-for-byte identical to Studio 15. The tests below were run locally on Linux with Python 3.12.16. The [environment record](evidence/environment.txt) lists versions used. Optional boosting packages were installed.

| Check | Result | Evidence |
| --- | --- | --- |
| Offline regression and legacy scenarios | 2,636 passed, one opt-in Ollama test skipped. All subsequent offline scenarios passed | [Console output](evidence/regression.log) |
| Standalone and workflow integration | Same 200 cases through both routes. Each route recovered 160, stopped on 40 controls | [Counts by domain](evidence/end.log) |
| Four ranking comparisons | 36 audited inputs. Neural ordering changed the first choice in each family while preserving the final digest | [Isolated comparison](evidence/learning.log) |
| Combined demonstration | Five active families after reopening and clearing the model cache. Nine workflow steps checked, summary unsent | [Demo log](evidence/demo.log) |
| Browser checks | Chromium, 23 approved inputs and four clarification cases. Learning view checked at 1440 and 390 pixels. No JavaScript errors observed | [Browser log](evidence/browser.log) |
| Rebuilt planner benchmark | 96 development records, 600 held-out inputs, 9 policies, 2 limits. All 10,800 receipts audited | [Run](evidence/study.log) and [comparison](evidence/reproduction.txt) |

The study and demo populations overlap in purpose and the examples are synthetic. Do not add these totals together as independent successes. The browser check used a separate automation harness. The CI workflow runs the Python checks alone. Hosted GitHub Actions was not run here.

## Run the same checks

Start at repository root after [setup](SETUP.md). These commands assume a root-level virtual environment on Windows. On Linux use the corresponding `.venv/bin/python` interpreter.

```powershell
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $py tools\check_release.py
& $py tools\demo.py
Set-Location AutoCurix_AI
& $py -m pip install -r requirements-boosting.txt
& $py -m pytest -q tests/test_studio15.py
& $py checks/verify_phase11.py
& $py checks/verify_studio15.py --rounds 5
& $py ..\tools\Studio15_Check_Learning.py
```

Run normally, without Python's `-O` flag. The supplied test programs use assertions. The focused tests are part of the regression total. If a command exits with a nonzero code, inspect its first failure before continuing. The release checker verifies all 336 original manifest entries, resolves the public guide links and audits a temporary copy of the original benchmark.

## Live verification

A separate Windows session on the original Studio 15 build reported five passes in 14.87 seconds using Python 3.12.10. This covered the model integration test and four Studio domain cases. The Linux packaging run did not have a running Ollama server. It does not certify a fresh Windows or model run.

To repeat those five checks, run from `AutoCurix_AI` with Ollama running and `qwen2.5:3b` installed. The script isolates demo history and sets the live-test flag for its subprocess.

```powershell
..\.venv\Scripts\python.exe ..\tools\Studio15_Check_Learning.py --live
```

Look for five collected and five passed. A skip does not demonstrate a live connection. The broader optional command `python checks/verify_phase11.py --live` also runs earlier live suites. Run it with the environment active.

## Rebuild the recovery study

Use PowerShell in `AutoCurix_AI`. The output directory must be new. The audit writes a sensitivity table, so reserve the published directory for reference.

```powershell
$py = (Resolve-Path ..\.venv\Scripts\python.exe).Path
$run = Join-Path (Get-Location) ("Research15_" + [guid]::NewGuid().ToString("N"))
& $py checks/benchmark15.py $run
& $py checks/audit15.py $run
& $py checks/classifier15.py (Join-Path $run "classifier.json")
Import-Csv (Join-Path $run "summary.csv") |
  Where-Object { $_.domain -eq "all" } |
  Format-Table budget,arm,recovered,recoverable,wrong,safe_escalation,probes -AutoSize
```

The separate classifier check uses masked Iris and Wine features. It is outside the recovery comparison. For the rerun of the planner, all non-timing trial fields matched the original when joined on input ID, policy and budget. CPU and elapsed times vary by machine.

## Interpret failures carefully

- `Clarification required` is a correct outcome for deliberately contradictory controls. A stop on a recoverable input counts against recovery.
- A failed trial under `intervention15` means a local check failed when one repair was removed. A withheld trial gives no such evidence.
- Rejected probes are search attempts. Look at the final audit separately.
- The [study](../verification/research15/REPORT.md) describes uncertainty, removal studies and limitations. Its offline comparison does not measure model quality, real mail delivery, open web accuracy or arbitrary program repair.
