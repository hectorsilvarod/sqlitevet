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

## Building a release

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install build twine
python -m build
python -m twine check dist/*
```

This creates a source distribution (`.tar.gz`) and a wheel (`.whl`) in `dist/`. Tagged releases are published on GitHub with both files attached.

## Future PyPI publishing

sqlitevet is currently distributed only through GitHub Releases. If the maintainer later decides to publish to PyPI:

1. The maintainer creates their own [PyPI](https://pypi.org/) account and checks that the name `sqlitevet` is available. A dedicated test account can also be created on [TestPyPI](https://test.pypi.org/).
2. Build and check fresh distributions as shown above. Test the upload on TestPyPI first with `python -m twine upload --repository testpypi dist/*`, then install from TestPyPI in a clean environment and run `sqlitevet --version`.
3. With the maintainer's approval, upload using `python -m twine upload dist/*` and a project-scoped API token, or use [PyPI Trusted Publishing](https://docs.pypi.org/trusted-publishers/) from a GitHub Actions workflow. Store any token outside the repository.
4. Add the `pip install sqlitevet` instructions to the README. PyPI does not allow reusing a version number after it has been uploaded, so every later upload needs a new version.
