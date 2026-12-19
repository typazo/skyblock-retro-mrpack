"""Modrinth .mrpack archive builder."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any

from .config import PackConfig
from .lockfile import Lockfile


def build_options_txt(
    base_options_text: str | None,
    base_resource_packs: list[str],
    enabled_pack_filenames: list[str],
) -> str:
    """Merge missing resourcePacks entries into Minecraft's options.txt without wiping existing ones."""
    desired_entries: list[str] = list(base_resource_packs)
    for filename in enabled_pack_filenames:
        entry = f"file/{filename}"
        if entry not in desired_entries:
            desired_entries.append(entry)

    if base_options_text is None:
        if not desired_entries:
            return ""
        return f"resourcePacks:{json.dumps(desired_entries)}\n"

    lines = base_options_text.splitlines()
    for idx, line in enumerate(lines):
        if line.startswith("resourcePacks:"):
            raw_value = line[len("resourcePacks:") :].strip()
            try:
                existing = json.loads(raw_value)
                if not isinstance(existing, list):
                    existing = []
            except json.JSONDecodeError:
                existing = []

            merged = list(existing)
            changed = False
            for entry in desired_entries:
                if entry not in merged:
                    merged.append(entry)
                    changed = True

            if not changed:
                return base_options_text

            lines[idx] = f"resourcePacks:{json.dumps(merged)}"
            return "\n".join(lines) + "\n"

    if not desired_entries:
        return (
            base_options_text
            if base_options_text.endswith("\n")
            else base_options_text + "\n"
        )

    return "\n".join([f"resourcePacks:{json.dumps(desired_entries)}", *lines]) + "\n"


def build_index_dict(
    config: PackConfig,
    lockfile: Lockfile,
    *,
    version_override: str | None = None,
) -> dict[str, Any]:
    """Construct the modrinth.index.json dictionary for a pack."""
    return {
        "formatVersion": 1,
        "game": "minecraft",
        "versionId": version_override or config.version,
        "name": config.name,
        "summary": config.summary,
        "files": [f.to_mrpack_entry() for f in lockfile.files],
        "dependencies": {
            "minecraft": lockfile.minecraft,
            config.game.loader_dependency_key: lockfile.loader_version,
        },
    }


def build_mrpack(
    config: PackConfig,
    lockfile: Lockfile,
    output_path: str | Path,
    *,
    version_override: str | None = None,
    base_dir: str | Path | None = None,
) -> Path:
    """Write a valid Modrinth .mrpack zip archive containing modrinth.index.json and overrides/."""
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    root = Path(base_dir) if base_dir is not None else (
        config.source_path.parent if config.source_path is not None else Path.cwd()
    )
    overrides_dir = (root / config.overrides.dir).resolve()

    index_dict = build_index_dict(config, lockfile, version_override=version_override)

    enabled_rp_filenames = [
        f.filename
        for f in lockfile.files
        if f.project_type == "resourcepack" and f.enable_in_options
    ]
    needs_options_txt = bool(config.overrides.base_resource_packs or enabled_rp_filenames)

    override_files: dict[str, bytes] = {}
    if overrides_dir.is_dir():
        for file_path in sorted(overrides_dir.rglob("*")):
            if file_path.is_file():
                rel = file_path.relative_to(overrides_dir).as_posix()
                override_files[f"overrides/{rel}"] = file_path.read_bytes()

    if needs_options_txt:
        existing_bytes = override_files.get("overrides/options.txt")
        existing_text = existing_bytes.decode("utf-8") if existing_bytes is not None else None
        merged = build_options_txt(
            existing_text,
            config.overrides.base_resource_packs,
            enabled_rp_filenames,
        )
        override_files["overrides/options.txt"] = merged.encode("utf-8")

    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("modrinth.index.json", json.dumps(index_dict, indent=2) + "\n")
        for arcname in sorted(override_files):
            zf.writestr(arcname, override_files[arcname])

    return out_path
