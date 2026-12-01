# Contributing

Herdwright is a personal engineering assistant, so changes should stay consistent with its core design:
- one coordinator, one profile
- guardrails over convenience
- test-backed claims in the README
- core vs. profile separation

Before sending a change:
1. Run `cd tests && python3 -B -m unittest discover -v`.
2. Run `tests/test_readme_claims.py` if you touched README.md.
3. Keep commits core-only unless you are intentionally changing your profile.

For larger changes, open an issue first.