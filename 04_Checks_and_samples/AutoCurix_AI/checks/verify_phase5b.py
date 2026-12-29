"""Same regression and Qwen gates as 5A, plus isolated recovery cases."""
if __package__:
    from .verify_phase5a import main
else:
    from verify_phase5a import main


if __name__ == "__main__":
    raise SystemExit(main(include_recovery=True))
