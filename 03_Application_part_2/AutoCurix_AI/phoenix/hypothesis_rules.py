"""Trusted, bounded explanations for Phase 6B observations. No dispatch or fixes."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Candidate:
    key: str
    possibility: str
    check: str


# Each alternative names a separate observation that could discriminate it.
# The engine only consults these after checking the 6B contract and facts.
_TARGET = (
    Candidate("target_label_difference", "The requested label may differ in spelling, case or spacing.",
              "Compare the intended target with the exact header in the reviewed dataset."),
    Candidate("dataset_revision", "A different dataset revision may have been selected.",
              "Compare the input revision and column list with the expected schema."),
)
_SYNTAX = (
    Candidate("incomplete_expression", "A statement or delimiter may be incomplete at or before the reported line.",
              "Inspect the reported line and the previous complete statement for missing tokens."),
    Candidate("source_boundary", "The supplied snippet may have lost surrounding code or indentation.",
              "Compare the approved snippet boundaries and whitespace with the original source."),
)
_MODULE = (
    _SYNTAX[0],
    Candidate("parser_compatibility", "The module may use syntax from a different Python version.",
              "Compare the project's declared Python version with the parser used for inspection."),
)
_SEARCH = (
    Candidate("phrase_difference", "The document may express the concept using different wording.",
              "Compare the approved search phrase with wording in the relevant section."),
    Candidate("document_scope", "The selected document or edition may not contain the intended section.",
              "Check the document title, edition and section list against the intended reference."),
)
_CATEGORY = (
    Candidate("category_label_difference", "The supplied category may be a typo or an unsupported alias.",
              "Compare the reviewed category with the exact keys in the approved routing policy."),
    Candidate("policy_coverage", "The active policy may lack a rule for a legitimate category.",
              "Compare the approved category catalog and policy revision with the loaded rules."),
)
_MISSING = (
    Candidate("input_binding", "The reviewed input name may refer to a different local resource.",
              "Compare the requested identifier and extension with the intended workspace entry."),
    Candidate("input_availability", "The expected input may be absent from this workspace.",
              "Check the approved workspace inventory and any earlier producer's verified output."),
)
_POLICY = (
    Candidate("policy_setup", "The workspace may lack the expected routing configuration.",
              "Check the routing policy location and the approved deployment revision."),
    Candidate("policy_structure", "A routing policy may have an invalid shape or duplicate keys.",
              "Compare the local policy with the queue and response-hour contract."),
)
_CHANGED = (
    Candidate("input_revision_changed", "The input may have changed since its earlier verification.",
              "Compare the reviewed revision with the current input using the existing verification records."),
    Candidate("binding_changed", "The same reference may now resolve to a different resource.",
              "Check workspace selection and resource identity across the two observations."),
)
_VERIFICATION = (
    Candidate("adapter_result_mismatch", "The adapter may have produced a result inconsistent with its contract.",
              "Compare the adapter result with the independent verifier's expected fields."),
    Candidate("verification_context", "The handler and verifier may have observed different input states.",
              "Compare their input versions, bindings and verification times."),
)
_TIME = Candidate("elapsed_limit", "Processing or an approved wait may have exceeded the time available.",
                  "Compare elapsed time and scheduled waits with the run's time budget.")
_CONTENTION = Candidate("resource_contention", "Another operation may have temporarily held the resource.",
                        "Check concurrent access and the timing of the reported busy condition.")
_DELAY = Candidate("read_latency", "The input may have been too slow to read within the available interval.",
                   "Compare read latency with the timeout and the timing of other attempts.")
_HOLD = Candidate("persistent_contention", "The resource may have remained locked across attempts.",
                  "Check whether the same lock holder spanned the recorded attempts.")
_REPEATED_DELAY = Candidate("persistent_latency", "The delay may have persisted across the observed reads.",
                            "Compare the duration of each read with the same timeout.")
_RELEASED = Candidate("short_lived_obstruction", "A temporary obstruction may have cleared between attempts.",
                      "Compare the failed read window with the next verified attempt on the same step.")
_STALE = Candidate("stale_review", "The proposed work may differ from the version previously reviewed.",
                   "Compare the current plan and approval scope with the saved review.")
_REVIEW = Candidate("review_gap", "A required review or permission may be missing for this exact plan.",
                    "Compare the requested operations with the recorded review scope.")
_CONFLICT = Candidate("existing_destination", "A prior run or an independent file may occupy the destination.",
                      "Inspect the existing entry's provenance and the approved output binding.")
_DEPENDENCY = Candidate("runtime_dependency", "A required component may be absent from this runtime.",
                        "Compare the active environment with the adapter's declared dependencies.")

# Domain and contract eligibility comes from the versioned evidence rules.
_BY_CODE = {
    "TARGET_NOT_FOUND": _TARGET,
    "PYTHON_SYNTAX_ERROR": _SYNTAX,
    "MODULE_SYNTAX_ERROR": _MODULE,
    "QUERY_NOT_FOUND": _SEARCH,
    "UNKNOWN_TICKET_CATEGORY": _CATEGORY,
    "DOCUMENT_NOT_FOUND": _MISSING, "MODULE_NOT_FOUND": _MISSING,
    "DATASET_NOT_FOUND": _MISSING, "MODEL_NOT_FOUND": _MISSING,
    "INVALID_ROUTING_POLICY": (_POLICY[1],), "ROUTING_POLICY_MISSING": (_POLICY[0],),
    "OUTPUT_EXISTS": (_CONFLICT,), "plan_file_exists": (_CONFLICT,),
    "DEPENDENCY_UNAVAILABLE": (_DEPENDENCY,),
    "source_changed": _CHANGED, "artifact_changed": _CHANGED,
    "plan_changed": (_STALE,), "contract_changed": (_STALE,),
    "time_budget_exhausted": (_TIME,),
    "retry_budget_exhausted": (
        Candidate("retry_cap", "The permitted additional attempts were consumed before verification.",
                  "Compare the run-wide retry count and approved limit with the earlier tool events."),),
    "call_budget_exceeded": (
        Candidate("call_capacity", "Remaining operations may require more calls than the approved budget allows.",
                  "Compare the available calls with pending steps and reserved retries."),),
    "unknown_verifier": (
        Candidate("missing_verifier_registration", "A capability version may lack a registered verification check.",
                  "Compare the contract key with the installed verifier catalog before dispatch."),),
    "incomplete_verification": (
        Candidate("missing_verification_record", "The run may be missing a required step verdict.",
                  "Compare the expected step list with recorded checks and completion events."),),
    "INGESTION_FAILED": (
        Candidate("input_format", "The input structure may differ from the declared format.",
                  "Compare the format, encoding and table shape with the ingestion contract."),
        Candidate("reader_support", "A required format reader may be unavailable or incompatible.",
                  "Check the local reader and its version for the requested input format."),),
    "dependency_not_satisfied": (
        Candidate("prerequisite_incomplete", "A required parent may lack verified completion.",
                  "Compare the approved dependencies with the recorded parent outcomes."),),
    "verifier_error": (
        Candidate("verification_interrupted", "The verification check itself may have failed.",
                  "Review the verifier's local diagnostics and runtime dependencies."),),
    "UNKNOWN_MODEL": (
        Candidate("algorithm_selection", "The requested algorithm may be unavailable for this capability.",
                  "Compare the requested option with the registered choices for this task."),),
    "MEMORY_EXHAUSTED": (
        Candidate("memory_pressure", "Available memory may have been insufficient for the workload.",
                  "Compare peak working memory and concurrent load with the available capacity."),),
    "UNSTABLE_LOCAL_INPUT": (
        Candidate("empty_or_changing_input", "The resource may be empty or undergoing an update.",
                  "Check its size and revision during the read window."),),
    "INVALID_LOCAL_TEXT": (
        Candidate("text_format", "The input may be empty or use an unexpected text encoding.",
                  "Check its encoding and whether it contains nonempty UTF-8 text."),),
    "invalid_llm_response": (
        Candidate("response_contract", "The model output may have failed a structure or grounding check.",
                  "Review the recorded interpretation stage against its expected schema."),),
    "llm_unavailable": (
        Candidate("local_model_access", "The configured local model may have been unavailable.",
                  "Check the local service status, installed model tag and request timing."),),
    "clarification_required": (
        Candidate("ambiguous_request", "A required value may be missing or ambiguous.",
                  "Compare the original request with the capability's required fields."),),
}

_BY_CATEGORY = {
    "approval": (_REVIEW,),
    "verification": _VERIFICATION,
    "access": (Candidate("local_access", "The resource may violate workspace or access requirements.",
                         "Check its location, file type and access policy in the approved workspace."),),
    "resource": (Candidate("workload_limit", "The input or requested work may exceed a configured limit.",
                           "Compare the workload dimensions with the capability's published limits."),),
    "integrity": (Candidate("integrity_mismatch", "The artifact may differ from the expected version.",
                            "Compare the recorded artifact identity and revision with the reviewed version."),),
    "configuration": (Candidate("configuration_mismatch", "An option may be incompatible with the selected operation.",
                                "Check the registered option constraints and the approved configuration."),),
    "audit": (Candidate("audit_storage", "The execution journal may be unavailable or incomplete.",
                        "Check the last persisted event and the journal's storage status before any further action."),),
    "workspace": (Candidate("workspace_access", "The local workspace may have been inaccessible.",
                            "Check the workspace location and directory permissions."),),
    "contract": (Candidate("contract_boundary", "The registered adapter and request may disagree on the contract.",
                           "Compare the schema version, arguments and required result fields."),),
}


def propose(event, *, repeated, recovered, corrected, prior_corrections):
    """Select only explanations compatible with the observed failure and its follow-up."""
    code = event.get("upstream_status", event["code"])
    if code == "TEMPORARY_EXECUTION":
        condition = event["facts"]["io_condition"]
        if condition == "unspecified":
            return (_RELEASED,) if recovered else ()
        slow = condition == "read_timeout"
        base = _DELAY if slow else _CONTENTION
        if recovered:
            return base, _RELEASED
        if repeated:
            return base, _REPEATED_DELAY if slow else _HOLD
        return (base,)
    candidates = _BY_CODE.get(code, _BY_CATEGORY.get(event["category"], ()))
    if code == "TARGET_NOT_FOUND" and event["facts"]["column_count"] == 1:
        candidates += (Candidate(
            "single_column_parse", "Multiple fields may have been interpreted as a single column.",
            "Compare the file delimiter and header with the ingestion settings."),)
    if corrected and code in ("TARGET_NOT_FOUND", "QUERY_NOT_FOUND", "UNKNOWN_TICKET_CATEGORY",
                               "DOCUMENT_NOT_FOUND", "MODULE_NOT_FOUND", "DATASET_NOT_FOUND"):
        # The revision is evidence that a different input worked. The timeline
        # cannot exclude simultaneous changes to the workspace.
        return (candidates[0], Candidate(
            "concurrent_revision", "The input correction may have coincided with a resource or policy change.",
            "Compare both resource revisions before attributing success solely to the corrected field."))
    if prior_corrections and event.get("field") and 0 < len(candidates) < 3:
        candidates += (Candidate(
            "recurring_input_mismatch", "A recurring input convention may be contributing to these failures.",
            "Compare the current field with prior reviewed corrections for this operation without reusing values."),)
    return candidates
