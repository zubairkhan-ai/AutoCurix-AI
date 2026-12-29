"""Read-only, capability-specific evidence checks for the two local domains."""
import ast
from collections import Counter
from datetime import datetime
from functools import partial
import hashlib
import json
import math
import re

from . import persistence
from .cleaning import clean_frame
from .diagnosis import Finding
from .ingestion import DatasetStore, FORMATS
from .verification import Artifact, Rejected, Verified, require


def _count(value):
    return type(value) is int and value > 0


def _number(value, lower=-math.inf, upper=math.inf):
    return type(value) in (int, float) and math.isfinite(value) and lower <= value <= upper


def _data(config, args):
    return DatasetStore(config).load(args["file_name"])[0]


def _listing(config, kind, args, result):
    root = config.workspace / kind
    paths = root.iterdir() if kind == "datasets" else root.glob("*.json")
    files = [p for p in sorted(paths) if not p.is_symlink() and p.is_file()] if root.exists() else []
    if kind == "datasets":
        expected = [{"file": p.name, "size_bytes": p.stat().st_size}
                    for p in files if p.suffix.lower() in FORMATS]
    else:
        expected = sorted(p.stem for p in files if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", p.stem))
    require(result[kind] == expected, "listing_mismatch")
    return Verified("workspace_listing")


def _summary(config, name, args, result):
    frame = _data(config, args)
    require(_count(result["rows"]) and result["rows"] == len(frame), "row_count_mismatch")
    if name == "analyze_dataset":
        require(set(result["profiles"]) == set(map(str, frame.columns))
                and result["column_count"] == len(frame.columns)
                and result["missing_cells"] == int(frame.isna().sum().sum()), "profile_mismatch")
        if args.get("target") is not None:
            require(result["target_distribution"]["column"] == args["target"], "target_mismatch")
    else:
        require(list(map(str, result["columns"])) == list(map(str, frame.columns))
                and result["missing_values"] == {str(c): int(frame[c].isna().sum()) for c in frame},
                "profile_mismatch")
    return Verified("dataset_summary")


def _clean(config, advanced, args, result):
    frame = _data(config, args)
    if advanced:
        options = {k: v for k, v in args.items() if k not in {"file_name", "output_name", "dry_run"}}
        expected, audit = clean_frame(frame, **options)
        require(all(result[k] == v for k, v in audit.items()), "cleaning_audit_mismatch")
        require(result["dry_run"] is args.get("dry_run", False), "dry_run_mismatch")
        if result["dry_run"]:
            require(result["output"] is None, "unexpected_output")
            return Verified("cleaning_preview")
    else:
        expected = frame.drop_duplicates()
        require(result["rows"] == len(expected)
                and result["duplicates_removed"] == len(frame) - len(expected), "row_count_mismatch")
    require(result["output"] == args["output_name"], "output_binding_mismatch")
    artifact = Artifact.inspect(config.workspace / "datasets" / args["output_name"],
                                config.dataset_max_bytes)
    # CSV serialization uses the same platform newline as the tool. A plausible
    # row count cannot hide swapped values, an altered header or truncated data.
    digest = hashlib.sha256()

    class HashWriter:
        def write(self, text):
            digest.update(text.encode("utf-8"))
            return len(text)

    expected.to_csv(HashWriter(), index=False)
    require(artifact.sha256 == digest.hexdigest(), "csv_content_mismatch")
    return Verified("cleaned_csv", artifact)


def _scores(metrics):
    require(all(_number(metrics[k], 0, 1) for k in ("accuracy", "macro_f1")), "invalid_classification_metric")


def _classification(result):
    _scores(result)
    matrix = result["confusion_matrix"]
    n = len(result["classes"])
    require(n >= 2 and len(matrix) == n and all(
        len(row) == n and all(type(v) is int and v >= 0 for v in row) for row in matrix),
        "invalid_confusion_matrix")
    require(sum(map(sum, matrix)) == result["test_rows"], "holdout_count_mismatch")
    accuracy = sum(row[i] for i, row in enumerate(matrix)) / result["test_rows"]
    denominators = [sum(row) + sum(column) for row, column in zip(matrix, zip(*matrix))]
    f1 = [2 * matrix[i][i] / d for i, d in enumerate(denominators) if d]
    require(math.isclose(result["accuracy"], accuracy)
            and math.isclose(result["macro_f1"], sum(f1) / len(f1)), "classification_metric_mismatch")


def _training(config, name, args, result):
    frame = _data(config, args).drop_duplicates()
    require(args["target"] in frame.columns, "target_mismatch")
    train, test = result["train_rows"], result["test_rows"]
    require(_count(train) and _count(test) and test == math.ceil(len(frame) / 4),
            "holdout_count_mismatch")
    if args.get("balance", "none") == "none" or name == "automl_search":
        require(train + test == len(frame), "split_size_mismatch")
    if name == "preprocess_dataset":
        require(_count(result["feature_count"]) and len(result["feature_names"]) == result["feature_count"]
                and result["fit_scope"] == "training_only", "feature_count_mismatch")
        return Verified("training_split")
    require(type(result["seed"]) is int and result["seed"] == args.get("seed", 42), "seed_mismatch")
    if name == "automl_search":
        require(result["task"] == args.get("task", "classification")
                and result["fit_scope"] == "cv_fold_training_only"
                and 0 < result["evaluated_candidates"] <= args.get("budget", 12)
                and result["folds"] == args.get("folds", 3), "search_mismatch")
        if result["task"] == "classification":
            _scores(result["holdout_metrics"])
        else:
            require(_number(result["holdout_metrics"]["rmse"], 0), "invalid_regression_metric")
        return Verified("search_holdout")
    classifier = name == "train_classifier"
    default = "logistic_regression" if classifier else "linear_regression"
    require(result["model"] == args.get("model", default), "model_mismatch")
    if classifier:
        _classification(result)
        return Verified("classification_holdout")
    require(all(_number(result[k], 0) for k in ("mse", "rmse", "mae"))
            and math.isclose(result["rmse"], math.sqrt(result["mse"]))
            and result["mae"] <= result["rmse"] + 1e-9, "invalid_regression_metric")
    return Verified("regression_holdout")


def _clusters(config, args, result):
    labels = result["labels"]
    require(result["rows"] == len(labels) == len(_data(config, args))
            and result["model"] == args.get("model", "kmeans")
            and dict(Counter(map(str, labels))) == result["label_counts"], "cluster_mismatch")
    return Verified("cluster_counts")


def _forecast(args, result):
    horizon, holdout = result["forecast"], result["holdout"]
    require(len(horizon) == args.get("horizon", 5) and _count(result["test_rows"])
            and len(holdout) == result["test_rows"] and result["model"] == args.get("model", "naive"),
            "forecast_length_mismatch")
    sequence = holdout + horizon
    times = [datetime.fromisoformat(p["timestamp"]) for p in sequence]
    require(all(a < b for a, b in zip(times, times[1:])), "forecast_order_mismatch")
    require(all(_number(p["prediction"]) for p in sequence)
            and all(_number(p["actual"]) for p in holdout), "invalid_forecast_values")
    errors = [p["actual"] - p["prediction"] for p in holdout]
    require(_number(result["rmse"], 0)
            and math.isclose(result["rmse"], math.sqrt(sum(x*x for x in errors) / len(errors))),
            "forecast_metric_mismatch")
    return Verified("forecast_holdout")


def _file(config, name, args, result):
    filename = args["output_name"]
    require(result["artifact"] == "artifacts/" + filename, "output_binding_mismatch")
    report = name == "generate_report"
    artifact = Artifact.inspect(config.workspace / "artifacts" / filename,
                                4_000_000 if report else 10_000_000)
    require(artifact.size == result["bytes"] and artifact.sha256 == result["sha256"], "artifact_mismatch")
    with artifact.path.open("rb") as stream:
        if report:
            findings = result["findings"]
            require(_count(result["evidence_count"]) and result["evidence_count"] == len(findings),
                    "incomplete_report")
            if args.get("evidence") is None:
                expected = ["analyze_dataset"]
                if args.get("task"):
                    expected.append("train_classifier" if args["task"] == "classification" else "train_regressor")
                require([f["tool"] for f in findings] == expected
                        and all(f["status"] == "ok" for f in findings), "incomplete_report")
            else:
                # A report explicitly documenting a failure is a valid deliverable.
                require([(f["tool"], f["status"]) for f in findings] ==
                        [(f["tool"], f["status"]) for f in args["evidence"]], "evidence_mismatch")
            if filename.endswith(".json"):
                require(json.load(stream)["findings"] == result["findings"], "invalid_report")
            else:
                require(stream.read(15) == b"<!doctype html>", "invalid_report")
        else:
            require(stream.read(8) == b"\x89PNG\r\n\x1a\n", "invalid_image")
            stream.seek(-12, 2)
            require(stream.read() == b"\x00\x00\x00\x00IEND\xaeB\x60\x82", "invalid_image")
            if name == "visualize_forecast":
                _forecast(args, result)
    return Verified("report_integrity" if report else "chart_integrity", artifact)


def _model(config, name, args, result):
    model_id = args["model_id"]
    filename = model_id + ".json"
    artifact = Artifact.inspect(config.workspace / "models" / filename, persistence.LIMIT)
    with artifact.path.open("rb") as stream:
        envelope = json.load(stream)
    payload = envelope["payload"]
    digest = hashlib.sha256(persistence.canonical(payload)).hexdigest()
    require(digest == envelope["sha256"] == result["sha256"]
            and payload["model_id"] == model_id == result["model_id"], "model_integrity_mismatch")
    if name == "predict_model":
        rows = 1 if args.get("record") is not None else len(_data(config, args))
        predictions = result["predictions"]
        require(len(predictions) == result["rows"] == rows and result["task"] == payload["task"],
                "prediction_count_mismatch")
        require(all(v in payload["classes"] if payload["task"] == "classification" else _number(v)
                    for v in predictions), "invalid_predictions")
    elif name == "save_model":
        require(result["artifact"] == "models/" + filename and payload["target"] == args["target"]
                and payload["task"] == args.get("task", "classification")
                and result["metrics"] == payload["metrics"], "model_metadata_mismatch")
    else:
        require(result == {**payload, "sha256": digest}, "model_metadata_mismatch")
    return Verified("model_integrity", artifact)


def _syntax(args, result):
    try:
        tree = ast.parse(args["source"])
    except SyntaxError:
        raise Rejected("syntax_mismatch") from None
    require(result["valid"] is True and _count(result["node_count"])
            and result["node_count"] == sum(1 for _ in ast.walk(tree)), "syntax_mismatch")
    return Verified("syntax_tree")


def outcome_checks(config):
    checks = {
        "list_datasets": partial(_listing, config, "datasets"),
        "list_models": partial(_listing, config, "models"),
        "clean_dataset": partial(_clean, config, False),
        "clean_advanced": partial(_clean, config, True),
        "forecast_series": _forecast,
        "explore_clusters": partial(_clusters, config),
    }
    groups = (
        (_summary, ("inspect_dataset", "profile_dataset", "analyze_dataset")),
        (_training, ("preprocess_dataset", "train_classifier", "train_regressor", "automl_search")),
        (_file, ("visualize_dataset", "explain_model", "visualize_forecast", "generate_report")),
        (_model, ("save_model", "inspect_model", "predict_model")),
    )
    for check, names in groups:
        for name in names:
            checks[name] = partial(check, config, name)
    mapping = {("data_science", name, 1): check for name, check in checks.items()}
    mapping[("software_engineering", "check_python_syntax", 1)] = _syntax
    return mapping


def _dataset_failure(args, code, evidence):
    if code == "TARGET_NOT_FOUND":
        columns = evidence.get("available_columns")
        target = args.get("target")
        if (type(target) is str and target == evidence.get("requested_target")
                and isinstance(columns, list) and all(type(c) is str for c in columns)
                and 0 < len(columns) == evidence.get("column_count") and target not in columns):
            return Finding("input", "requested_target_absent", "request_target_correction")
    if code == "DATASET_NOT_FOUND" and args.get("file_name"):
        return Finding("input", "dataset_unavailable", "request_dataset")
    if code == "OUTPUT_EXISTS" and (args.get("output_name") or args.get("model_id")):
        return Finding("conflict", "destination_occupied", "review_existing_output")
    if code == "UNKNOWN_MODEL" and args.get("model"):
        return Finding("configuration", "unsupported_model", "request_model_correction")
    return None


def _syntax_failure(args, code, evidence):
    if code == "PYTHON_SYNTAX_ERROR" and _count(evidence.get("line")):
        return Finding("syntax", "invalid_python_syntax", "request_source_correction")
    return None


def diagnosis_rules(checks):
    rules = {k: _dataset_failure for k in checks if k[0] == "data_science"}
    rules[("software_engineering", "check_python_syntax", 1)] = _syntax_failure
    return rules
