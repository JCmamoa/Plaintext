# Contributing

1. Fork or branch from `main`.
2. Run bytecode compilation and all tests before opening a PR:
   ```bash
   python3 -m compileall -q backend frontend db tests scripts
   python3 -m unittest discover -s tests -p "test_*.py" -v
   python3 scripts/generate_showcase.py
   ```
3. Ensure any architectural trade-offs include an ADR in `docs/adr/`.
