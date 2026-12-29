# Contributing to sqlitevet

Thanks for considering a contribution!

## Design principles

1. **Zero runtime dependencies**: Python 3.9+ standard library only.
2. **Read-only by default**: Always open user databases with SQLite read-only URI mode (`mode=ro`) so `sqlitevet` never mutates or creates database files.
3. **Actionable findings**: Lint rules should explain *why* an issue matters and include a concrete SQL fix whenever possible.
4. **Offline & safe HTML**: Generated documentation makes zero network requests and escapes all untrusted identifiers, defaults, and DDL.

## Local development

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

To generate sample databases locally:

```sh
python3 examples/make_examples.py examples
```

## Submitting a PR

- Keep changes focused and small.
- Add or update unit tests in `tests/`.
- Verify tests pass on Python 3.9+ (`from __future__ import annotations`).

## Continuous integration

To enable CI, move `docs/ci-workflow.yml` to `.github/workflows/ci.yml` and push with credentials that have the GitHub `workflow` scope.
