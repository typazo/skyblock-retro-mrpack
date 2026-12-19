# Retro SkyBlock Modpack (`skyblock-retro-mrpack`)

Declarative, reproducible Modrinth `.mrpack` builder, updater, and verifier for **Retro SkyBlock 26.3** — a 100% client-side, Watchdog-safe Fabric Hypixel SkyBlock modpack for Minecraft `26.3` recreating a classic 1.8.9 mod folder with Programmer Art visuals, crashpack HUD/menus/title, PacksHQ textures, and retro animations.

## Features

- **Declarative manifest (`pack.toml`)** — Define Minecraft version (`26.3`), mod loader (`fabric` `0.20.1`, or `neoforge`/`forge`/`quilt`), Modrinth mod & resourcepack slugs, client/server sides, optional pins, per-entry `game_versions` fallbacks, and overrides in one readable file.
- **Reproducible lockfile (`pack.lock.json`)** — Pins all 42 resolved Modrinth files (40 mods + 2 resourcepacks) with SHA-1 & SHA-512 hashes, file sizes, download URLs, and env sides.
- **Custom overrides (`overrides/`)** — Bundles your `options.txt`, `servers.dat`, mod configs (`overrides/config/*.json`), custom resource packs (`overrides/resourcepacks/*.zip`), and any custom non-Modrinth mods (`overrides/mods/*.jar`). Existing `resourcePacks` ordering in `overrides/options.txt` is preserved non-destructively.
- **Zero runtime dependencies** — Uses Python 3.11+ standard library (`tomllib`, `urllib`, `zipfile`, `json`).
- **Automated weekly updates & releases** — GitHub Actions workflow checks Modrinth for updates, rebuilds and verifies the `.mrpack`, commits the updated lockfile, and publishes a GitHub Release with auto-generated mod-change release notes.

## Repository Structure

```text
.
├── .github/workflows/
│   ├── ci.yml                     # Unit tests + frozen build & verify on PRs/pushes
│   └── update-and-release.yml     # Weekly + manual Modrinth update & GitHub Release
├── overrides/
│   ├── options.txt                # Client settings, keybinds & resourcePacks priority order
│   ├── servers.dat                # Saved server list
│   ├── config/                    # Mod config files (e.g. blockoutlinecustomizer.json, sodium-extra-options.json)
│   ├── resourcepacks/             # Custom/local texture packs (crashpack32xrevamp, PacksHQ v13 OG overlay)
│   └── mods/                      # Optional: drop custom / non-Modrinth .jar mods here
├── src/skyblock_mrpack/
│   ├── cli.py                     # CLI entrypoints: check-updates, build, verify
│   ├── config.py                  # pack.toml / pack.json parser & validator
│   ├── modrinth.py                # Modrinth v2 REST API client
│   ├── resolver.py                # Version selection, dependency resolution & MC version checks
│   ├── lockfile.py                # pack.lock.json I/O, diffing & Markdown release notes
│   ├── builder.py                 # .mrpack zip archive builder
│   └── verifier.py                # .mrpack schema, hash & lockfile verifier
├── tests/                         # Offline unit tests (mocked Modrinth HTTP responses)
├── pack.toml                      # Declarative pack definition (MC 26.3, Fabric 0.20.1)
├── pack.lock.json                 # Locked mod/resourcepack versions & hashes (42 Modrinth files)
└── pyproject.toml
```

## Customizing Overrides

Everything placed inside `overrides/` is bundled verbatim into the `.mrpack` archive:

- **Custom mods (non-Modrinth / private builds):** Drop `.jar` files into `overrides/mods/`. They will be installed alongside the Modrinth mods without needing an entry in `pack.toml`.
- **Custom resource / texture packs:** Drop `.zip` packs into `overrides/resourcepacks/` (for example, `crashpack32xrevamp_26.3.zip` and `PacksHQ_v13_32x_OG_Overlay_1.21.11.zip`) and add `"file/<filename>.zip"` to `resourcePacks:[...]` in `overrides/options.txt` in your desired priority order. The builder preserves your existing `resourcePacks` list and only appends missing Modrinth packs marked `enable_in_options = true`.
- **Mod configs:** Drop or edit JSON/TOML/CFG files under `overrides/config/` (such as `blockoutlinecustomizer.json` or `sodium-extra-options.json`).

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
  --output dist/Retro-SkyBlock-26.3.mrpack \
  --changelog-out release-notes.md
```

Build **offline / reproducibly** strictly from `pack.lock.json`:

```bash
skyblock-mrpack build --frozen --output dist/Retro-SkyBlock-26.3.mrpack
```

Override the archive's `versionId` (used by CI releases):

```bash
skyblock-mrpack build --version 26.3-2026.12.19 --output dist/Retro-SkyBlock-26.3.mrpack
```

### 3. Verify a `.mrpack` Archive

Validates `modrinth.index.json` schema, required fields, SHA-1/SHA-512 hash formats, download URLs, `env` values, relative paths, duplicate paths, and (optionally) exact parity with `pack.lock.json`:

```bash
skyblock-mrpack verify dist/Retro-SkyBlock-26.3.mrpack --lock pack.lock.json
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
