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

## Updating for a new release (`0.5.0`, etc.)

Update `url` and `sha256` from `https://pypi.org/pypi/careerflow-cli/<version>/json` (`sdist`), then refresh Python resources on macOS with:

```bash
brew update-python-resources Formula/careerflow.rb
```
