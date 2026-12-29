# Phase 5A.1 | Ordered read requests

Apply the changes archive to an existing Phase 5A checkout, or extract the
complete archive separately. Both contain the same implementation. The top
directory is PhoenixAI. Merge its contents into the project root containing
phoenix, checks and tests. Keep a copy of your original checkout. No package,
workspace, approval or model configuration changes are required.

## Verify in Windows PowerShell

From the project folder, with your virtual environment active and the
local qwen2.5:3b model available in Ollama, run the normal acceptance command.

```powershell
python checks/verify_phase5a.py --live
```

It sets the model and opt-in flag, runs the regression suite, runs the
16 live scenarios and runs the 36 interpretation checks only after the
earlier suites pass. An old Phase 4D gate file does not verify this release.

For the two affected live scenarios alone, use the following optional check.

```powershell
$env:PHOENIX_MODEL = "qwen2.5:3b"
$env:PHOENIX_LIVE_TEST = "1"
python -m pytest checks/coordination_live.py -k "cross_domain or missing_input" -q --tb=short
```

## Evidence and scope

Both reported failures occurred before the coordinator received a plan.
The previous output hid the inner planning reason. It cannot identify
the specific Qwen response. The same ordered request previously passed
earlier planning and execution checks in that suite.

A controlled model replay reproduced one path to the reported symptom.
The argument schema offered a number from a later action to an earlier
action. If the whole-request extractor used that number and the local
extractor omitted it, the typed plans disagreed. Validation correctly
refused the plan. Production code now limits the available evidence instead
of relaxing that comparison.

For two distinct read operations explicitly named on either side of a
single ordering connector, the whole request still drives selection.
The classifier and syntax tools are examples. The rule uses registry
metadata for any domain. Each selected operation gets its own verbatim
argument context. The original connector remains in the task source for
dependency validation. A task-local pass still checks selection and
arguments. Conflicting values, unsupported actions and unresolved user
questions continue to block. A question about the schema alone is resolved
only when the typed evidence agrees. Other workflows, including writes,
use the existing general decomposition path.

The live checks make fresh requests and retain their original assertions.
They now show compact upstream diagnostics on failure. These include a
reason, a stage or task when available, and registered field names for
argument differences. They exclude raw model replies and field values.
No successful prior plan is cached or substituted.

## Offline checks

Run python -m pytest tests/test_ordered_reads.py -q for the 30 targeted
tests. They use controlled model responses with the actual interpreter,
planner, validator, approval boundary, coordinator and isolated local tools.
In the positive scenario both steps verify. In the missing-input scenario,
planning passes, the tool reports a missing dataset and the dependent step
stays skipped. The tests also cover ambiguous text, schema-only questions,
explicit seeds, conflicting evidence and other domains.

The build environment did not have a running Ollama service. Live results
for this version must come from the local run above.
