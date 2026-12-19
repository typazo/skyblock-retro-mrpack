# Retro SkyBlock Modpack (`skyblock-retro-mrpack`)

Declarative, reproducible Modrinth `.mrpack` builder, updater, and verifier for **Retro SkyBlock 1.21.11** — a Fabric Hypixel SkyBlock modpack recreating a classic 1.8.9 mod folder with Programmer Art visuals and client-side retro animations.

## Features

- **Declarative manifest (`pack.toml`)** — Define Minecraft version, mod loader (`fabric`, `neoforge`, `forge`, `quilt`), mod/resourcepack slugs, client/server sides, optional pins, and overrides in one readable file.
- **Reproducible lockfile (`pack.lock.json`)** — Pins resolved Modrinth project/version IDs, SHA-1 & SHA-512 hashes, file sizes, download URLs, and transitive required dependencies.
- **Zero runtime dependencies** — Uses Python 3.11+ standard library (`tomllib`, `urllib`, `zipfile`, `json`).
- **Automated weekly updates & releases** — GitHub Actions workflow checks Modrinth for updates, rebuilds and verifies the `.mrpack`, commits the updated lockfile, and publishes a GitHub Release with auto-generated mod-change release notes.

## Repository Structure

```text
.
├── .github/workflows/
│   ├── ci.yml                     # Unit tests + frozen build & verify on PRs/pushes
│   └── update-and-release.yml     # Weekly + manual Modrinth update & GitHub Release
├── overrides/
│   └── options.txt                # Retro client defaults (auto-merged with enabled resourcepacks)
├── src/skyblock_mrpack/
│   ├── cli.py                     # CLI entrypoints: check-updates, build, verify
│   ├── config.py                  # pack.toml / pack.json parser & validator
│   ├── modrinth.py                # Modrinth v2 REST API client
│   ├── resolver.py                # Version selection, dependency resolution & MC version checks
│   ├── lockfile.py                # pack.lock.json I/O, diffing & Markdown release notes
│   ├── builder.py                 # .mrpack zip archive builder
│   └── verifier.py                # .mrpack schema, hash & lockfile verifier
├── tests/                         # Offline unit tests (mocked Modrinth HTTP responses)
├── pack.toml                      # Declarative pack definition
├── pack.lock.json                 # Locked mod/resourcepack versions & hashes
└── pyproject.toml
```

## Installation

Requires Python 3.11+.

```bash
pip install -e ".[dev]"
```

Or run directly without installing via `PYTHONPATH=src python3 -m skyblock_mrpack`.

## CLI Usage

### 1. Check for Mod Updates

Queries Modrinth for newer compatible versions of every mod and resource pack in `pack.toml`, diffs against `pack.lock.json`, and optionally checks compatibility with newer Minecraft releases:

```bash
skyblock-mrpack check-updates \
  --config pack.toml \
  --lock pack.lock.json \
  --check-mc-versions \
  --json-out update-report.json \
  --markdown-out release-notes.md
```

Pass `--fail-on-updates` to exit with status code `2` when updates are detected.

### 2. Build a `.mrpack` Archive

Resolve latest compatible versions from Modrinth, update `pack.lock.json`, and build the `.mrpack`:

```bash
skyblock-mrpack build \
  --config pack.toml \
  --lock pack.lock.json \
  --output dist/Retro-SkyBlock-1.21.11.mrpack \
  --changelog-out release-notes.md
```

Build **offline / reproducibly** strictly from `pack.lock.json`:

```bash
skyblock-mrpack build --frozen --output dist/Retro-SkyBlock-1.21.11.mrpack
```

Override the archive's `versionId` (used by CI releases):

```bash
skyblock-mrpack build --version 1.21.11-2026.12.19 --output dist/Retro-SkyBlock.mrpack
```

### 3. Verify a `.mrpack` Archive

Validates `modrinth.index.json` schema, required fields, SHA-1/SHA-512 hash formats, download URLs, `env` values, relative paths, duplicate paths, and (optionally) exact parity with `pack.lock.json`:

```bash
skyblock-mrpack verify dist/Retro-SkyBlock-1.21.11.mrpack --lock pack.lock.json
```

## Running Tests

```bash
pytest -v
# or without pytest installed:
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## GitHub Actions Automation

- **CI (`.github/workflows/ci.yml`)**: Runs unit tests across Python 3.11–3.13, performs an offline `--frozen` build, and verifies the archive against `pack.lock.json`.
- **Update & Release (`.github/workflows/update-and-release.yml`)**: Runs weekly on Mondays at 09:00 UTC (and via manual `workflow_dispatch`). When Modrinth updates are found (or `force_release` is checked), it rebuilds the `.mrpack`, verifies it, commits the updated `pack.lock.json`, and publishes a GitHub Release with the `.mrpack` asset and Markdown changelog.
