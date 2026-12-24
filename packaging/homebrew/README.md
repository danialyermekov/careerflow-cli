# Homebrew tap preparation (`danialyermekov/homebrew-careerflow`)

This directory holds a ready-to-publish Homebrew formula for `careerflow-cli`.

## How to publish the tap

1. Create a public GitHub repository named **`danialyermekov/homebrew-careerflow`**.
2. Copy `Formula/careerflow.rb` into that repository at `Formula/careerflow.rb` and push to `main`.
3. On macOS, verify the formula locally:
   ```bash
   brew tap danialyermekov/careerflow
   brew install --build-from-source danialyermekov/careerflow/careerflow
   brew test danialyermekov/careerflow/careerflow
   brew audit --strict danialyermekov/careerflow/careerflow
   ```
4. Users can then install and upgrade with:
   ```bash
   brew tap danialyermekov/careerflow
   brew install careerflow
   brew upgrade careerflow
   ```

## Updating for a new release

Once the version is on PyPI, on its tag:

```bash
uv run --locked --no-dev python packaging/homebrew/update_formula.py 0.5.4
```

It takes the source and its hash from PyPI and the Python resources from `uv.lock`, for macOS and Python 3.13. The formula has not been run by Homebrew itself: check it on macOS with the commands above before publishing the tap.
