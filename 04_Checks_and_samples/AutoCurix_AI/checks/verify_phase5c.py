"""Run the regressions and optionally the complete Phase 5C Qwen checks."""
if __package__:
    from .verify_phase5a import main
else:
    from verify_phase5a import main


if __name__ == "__main__":
    raise SystemExit(main(include_recovery=True, include_memory=True))
