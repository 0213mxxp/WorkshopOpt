# Contributing

## Development setup

Use Python 3.11 or newer. From the repository root, create an isolated environment and install the project with development dependencies.

~~~bash
python -m venv .venv
~~~

On Windows, activate it with `.\.venv\Scripts\Activate.ps1`. On macOS or Linux, use `source .venv/bin/activate`.

~~~bash
python -m pip install -e ".[dev]"
python -m pytest -q
python scripts/validate_delivery.py
~~~

The validation command replays saved results and checks the generated reports. It can take longer than the unit tests.

## Changes to results

- Keep a fixed input, random seed, and evaluation budget when comparing optimization behavior.
- Regenerate derived reports with their documented script, then run the verification command before committing them.
- Treat the bundled factory scenarios as synthetic. Do not describe model outputs as measured waiting times or production gains.
- Add regression coverage for changed model, routing, validation, export, or dashboard behavior.

## Pull requests

Describe the problem, the change, and the verification commands you ran. Include small before/after result tables when a change affects model outcomes. Never include credentials, private scenario records, or unrelated machine-specific files.
