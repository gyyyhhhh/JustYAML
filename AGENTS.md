# Primary verification gate

Run from a clean checkout with Git Bash or Bash after dependency setup.

```bash
sha256sum -c oracle/FROZEN_SHA256.txt && bash oracle/verify_all.sh
```

- Work in src/, tests/, scripts/, web/, docs/TRADE_OFFS.md and FINAL_VERIFICATION_REPORT.md.
- Treat oracle/, its digest manifest and .github/workflows/release-gate.yml as read-only.
- Preserve all tests and thresholds. Never hide a failure through skips, expected failures or coverage exclusions.
- Implement the YAML grammar from the specification and public test data. Never copy code from other parsers.
- Use real command output for all reported measurements. Preserve failing runs when investigating regressions.
- Leave release announcements and README copy to the maintainer.
