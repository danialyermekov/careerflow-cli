# WinGet packaging (`DanialYermekov.CareerFlowCLI`)

This directory holds a WinGet manifest template (`v1.6.0`) prepared for `microsoft/winget-pkgs`.

## Prerequisite: standalone Windows binary in GitHub Release

WinGet does not install Python wheels (`.whl`) directly; it requires a standalone `.exe`, `.msi`, or portable `.zip` containing `careerflow.exe`.

1. Build a standalone Windows executable in CI (e.g. PyInstaller one-file `careerflow.exe`) and zip it as `careerflow-<version>-windows-x64.zip` attached to the GitHub Release.
2. Compute its uppercase SHA-256:
   ```powershell
   (Get-FileHash .\careerflow-0.5.0-windows-x64.zip -Algorithm SHA256).Hash
   ```
3. Update `PackageVersion`, `InstallerUrl`, `InstallerSha256`, and `ReleaseNotesUrl` in the three YAML files under `manifests/d/DanialYermekov/CareerFlowCLI/<version>/`.

## How to validate and submit to `microsoft/winget-pkgs`

1. Validate locally on Windows:
   ```powershell
   winget validate --manifest .\packaging\winget\manifests\d\DanialYermekov\CareerFlowCLI\0.5.0\
   ```
2. Test installing locally:
   ```powershell
   winget settings --enable LocalManifestFiles
   winget install --manifest .\packaging\winget\manifests\d\DanialYermekov\CareerFlowCLI\0.5.0\
   careerflow --version
   ```
3. Submit a PR to `microsoft/winget-pkgs`:
   - Either fork `https://github.com/microsoft/winget-pkgs`, copy `manifests/d/DanialYermekov/CareerFlowCLI/<version>/` into your fork, and open a PR;
   - Or use Microsoft's CLI helper:
     ```powershell
     winget install Microsoft.WingetCreate
     wingetcreate submit .\packaging\winget\manifests\d\DanialYermekov\CareerFlowCLI\0.5.0\
     ```
