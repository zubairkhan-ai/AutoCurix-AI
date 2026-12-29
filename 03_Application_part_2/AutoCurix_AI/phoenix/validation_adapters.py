"""Side-effect-free data-science checks for the optional plan validator."""
import re
from pathlib import PureWindowsPath

from .forecasting import MODELS as FORECAST_MODELS
from .ingestion import FORMATS


def _filename(value, source):
    if (not isinstance(value, str) or value in ("", ".", "..") or value != value.strip()
            or value.endswith(".") or re.search(r'[\x00-\x1f<>:"/\\|?*]', value)
            or PureWindowsPath(value).is_reserved()):
        return False
    # A simple name extracted from the tail of a path is not a safe binding.
    pattern = r"(?<![\w./\\:-])" + re.escape(value) + r"(?![\w/\\:-]|\.\w)"
    return bool(re.search(pattern, source))


def data_science_policy(name, args, source):
    """Check static tool restrictions without touching the workspace."""
    input_name = args.get("file_name")
    if input_name is not None:
        if not _filename(input_name, source) or PureWindowsPath(input_name).suffix.lower() not in FORMATS:
            return "invalid_input_filename"
    output = args.get("output_name")
    if name == "clean_advanced" and not args.get("dry_run") and output is None:
        return "missing_output"
    if output is not None:
        if not _filename(output, source):
            return "invalid_output_filename"
        if name in ("clean_dataset", "clean_advanced"):
            if not output.lower().endswith(".csv"):
                return "invalid_output_filename"
            if input_name and input_name.casefold() == output.casefold():
                return "input_output_collision"
            # A supplied destination takes precedence over a guessed file role.
            marker = re.search(r"\b(?:save|write|export|store)\s+(?:it\s+)?(?:as|to)\s+", source, re.I)
            if marker:
                tail = source[marker.end():].lstrip(" \"'`")
                if not re.match(re.escape(output) + r"(?![\w/\\:-]|\.\w)", tail):
                    return "output_binding_mismatch"
        elif name in ("generate_report", "visualize_dataset", "visualize_forecast", "explain_model"):
            ext = r"(?:html|json)" if name == "generate_report" else "png"
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}\." + ext, output):
                return "invalid_output_filename"
    if "model_id" in args and not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", args["model_id"]):
        return "invalid_model_id"
    if name in ("forecast_series", "visualize_forecast") and "model" in args:
        if args["model"] not in FORECAST_MODELS:
            return "unsupported_option"
    return None
