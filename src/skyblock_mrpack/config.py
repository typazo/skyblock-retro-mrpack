"""Declarative pack manifest (pack.toml / pack.json) parsing and validation."""

from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

VALID_SIDES = ("required", "optional", "unsupported")
VALID_CHANNELS = ("release", "beta", "alpha")

LOADER_DEPENDENCY_KEYS: dict[str, str] = {
    "fabric": "fabric-loader",
    "quilt": "quilt-loader",
    "forge": "forge",
    "neoforge": "neoforge",
}


class ConfigError(ValueError):
    """Raised when a pack manifest is missing required fields or has invalid values."""


@dataclass(frozen=True)
class ProjectEntry:
    """A single Modrinth mod or resource pack entry in the pack manifest."""

    slug: str
    project_type: str = "mod"
    client: str = "required"
    server: str = "unsupported"
    optional: bool = False
    pin: str | None = None
    game_versions: list[str] | None = None
    category: str = ""
    notes: str = ""
    enable_in_options: bool = False


@dataclass(frozen=True)
class OverridesConfig:
    """Configuration for pack override files."""

    dir: str = "overrides"
    base_resource_packs: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class GameConfig:
    """Minecraft version, loader, and resolution settings."""

    minecraft: str
    loader: str
    loader_version: str
    preferred_channels: list[str] = field(default_factory=lambda: ["release", "beta", "alpha"])
    default_client: str = "required"
    default_server: str = "unsupported"
    resolve_dependencies: bool = True

    @property
    def loader_dependency_key(self) -> str:
        return LOADER_DEPENDENCY_KEYS[self.loader]


@dataclass(frozen=True)
class PackConfig:
    """Top-level declarative pack configuration."""

    name: str
    version: str
    summary: str
    output_filename: str
    game: GameConfig
    overrides: OverridesConfig
    mods: list[ProjectEntry]
    resourcepacks: list[ProjectEntry] = field(default_factory=list)
    source_path: Path | None = None

    @property
    def all_entries(self) -> list[ProjectEntry]:
        return [*self.mods, *self.resourcepacks]


def _validate_side(value: str, field_name: str) -> str:
    if value not in VALID_SIDES:
        raise ConfigError(f"Invalid {field_name} value {value!r}; expected one of {VALID_SIDES}")
    return value


def _parse_entries(
    raw_entries: Any,
    *,
    project_type: str,
    default_client: str,
    default_server: str,
) -> list[ProjectEntry]:
    if raw_entries is None:
        return []
    if not isinstance(raw_entries, list):
        raise ConfigError(f"Expected a list for {project_type}s")

    entries: list[ProjectEntry] = []
    seen_slugs: set[str] = set()

    for idx, item in enumerate(raw_entries):
        if isinstance(item, str):
            item = {"slug": item}
        if not isinstance(item, dict):
            raise ConfigError(f"Entry #{idx} in {project_type}s must be a string or table")

        slug = item.get("slug")
        if not isinstance(slug, str) or not slug.strip():
            raise ConfigError(f"Entry #{idx} in {project_type}s is missing a valid 'slug'")
        slug = slug.strip()

        if slug in seen_slugs:
            raise ConfigError(f"Duplicate {project_type} slug {slug!r} in pack manifest")
        seen_slugs.add(slug)

        optional = bool(item.get("optional", False))
        raw_client = item.get("client")
        if raw_client is None:
            client = "optional" if optional else default_client
        else:
            client = _validate_side(str(raw_client), f"{slug}.client")

        raw_server = item.get("server")
        server = (
            default_server
            if raw_server is None
            else _validate_side(str(raw_server), f"{slug}.server")
        )

        pin = item.get("pin")
        if pin is not None and (not isinstance(pin, str) or not pin.strip()):
            raise ConfigError(f"{slug}.pin must be a non-empty string if provided")

        raw_gvs = item.get("game_versions")
        game_versions: list[str] | None = None
        if raw_gvs is not None:
            if (
                not isinstance(raw_gvs, list)
                or not raw_gvs
                or not all(isinstance(v, str) and v.strip() for v in raw_gvs)
            ):
                raise ConfigError(
                    f"{slug}.game_versions must be a non-empty list of strings if provided"
                )
            game_versions = [v.strip() for v in raw_gvs]

        entries.append(
            ProjectEntry(
                slug=slug,
                project_type=project_type,
                client=client,
                server=server,
                optional=optional,
                pin=pin.strip() if isinstance(pin, str) else None,
                game_versions=game_versions,
                category=str(item.get("category", "")),
                notes=str(item.get("notes", "")),
                enable_in_options=bool(item.get("enable_in_options", False)),
            )
        )

    return entries


def parse_pack_dict(data: dict[str, Any], *, source_path: Path | None = None) -> PackConfig:
    """Parse and validate a raw dictionary loaded from pack.toml or pack.json."""
    pack_section = data.get("pack")
    if not isinstance(pack_section, dict):
        raise ConfigError("Missing required [pack] table")

    name = pack_section.get("name")
    version = pack_section.get("version")
    summary = pack_section.get("summary", "")
    if not isinstance(name, str) or not name.strip():
        raise ConfigError("[pack].name must be a non-empty string")
    if not isinstance(version, str) or not version.strip():
        raise ConfigError("[pack].version must be a non-empty string")

    default_out = f"{name.replace(' ', '-')}.mrpack"
    output_filename = str(pack_section.get("output_filename", default_out)).strip()
    if not output_filename:
        raise ConfigError("[pack].output_filename must be non-empty")

    game_section = data.get("game")
    if not isinstance(game_section, dict):
        raise ConfigError("Missing required [game] table")

    minecraft = game_section.get("minecraft")
    loader = game_section.get("loader")
    loader_version = game_section.get("loader_version")
    if not isinstance(minecraft, str) or not minecraft.strip():
        raise ConfigError("[game].minecraft must be a non-empty string")
    if not isinstance(loader, str) or loader.strip().lower() not in LOADER_DEPENDENCY_KEYS:
        raise ConfigError(
            f"[game].loader must be one of {tuple(LOADER_DEPENDENCY_KEYS)}, got {loader!r}"
        )
    if not isinstance(loader_version, str) or not loader_version.strip():
        raise ConfigError("[game].loader_version must be a non-empty string")

    raw_channels = game_section.get("preferred_channels", ["release", "beta", "alpha"])
    if not isinstance(raw_channels, list) or not raw_channels:
        raise ConfigError("[game].preferred_channels must be a non-empty list")
    preferred_channels = []
    for ch in raw_channels:
        if ch not in VALID_CHANNELS:
            raise ConfigError(f"Invalid channel {ch!r}; expected one of {VALID_CHANNELS}")
        preferred_channels.append(ch)

    default_client = _validate_side(
        str(game_section.get("default_client", "required")), "[game].default_client"
    )
    default_server = _validate_side(
        str(game_section.get("default_server", "unsupported")), "[game].default_server"
    )
    resolve_dependencies = bool(game_section.get("resolve_dependencies", True))

    game = GameConfig(
        minecraft=minecraft.strip(),
        loader=loader.strip().lower(),
        loader_version=loader_version.strip(),
        preferred_channels=preferred_channels,
        default_client=default_client,
        default_server=default_server,
        resolve_dependencies=resolve_dependencies,
    )

    overrides_section = data.get("overrides", {})
    if not isinstance(overrides_section, dict):
        raise ConfigError("[overrides] must be a table")
    base_rps = overrides_section.get("base_resource_packs", [])
    if not isinstance(base_rps, list) or not all(isinstance(x, str) for x in base_rps):
        raise ConfigError("[overrides].base_resource_packs must be a list of strings")

    overrides = OverridesConfig(
        dir=str(overrides_section.get("dir", "overrides")),
        base_resource_packs=list(base_rps),
    )

    mods = _parse_entries(
        data.get("mods"),
        project_type="mod",
        default_client=game.default_client,
        default_server=game.default_server,
    )
    resourcepacks = _parse_entries(
        data.get("resourcepacks"),
        project_type="resourcepack",
        default_client=game.default_client,
        default_server=game.default_server,
    )

    if not mods and not resourcepacks:
        raise ConfigError("Pack manifest must declare at least one mod or resourcepack")

    return PackConfig(
        name=name.strip(),
        version=version.strip(),
        summary=str(summary),
        output_filename=output_filename,
        game=game,
        overrides=overrides,
        mods=mods,
        resourcepacks=resourcepacks,
        source_path=source_path,
    )


def load_pack_config(path: str | Path) -> PackConfig:
    """Load a PackConfig from a TOML or JSON file."""
    cfg_path = Path(path)
    if not cfg_path.exists():
        raise ConfigError(f"Pack manifest not found: {cfg_path}")

    raw_bytes = cfg_path.read_bytes()
    suffix = cfg_path.suffix.lower()
    if suffix == ".json":
        data = json.loads(raw_bytes.decode("utf-8"))
    else:
        data = tomllib.loads(raw_bytes.decode("utf-8"))

    if not isinstance(data, dict):
        raise ConfigError(f"Expected top-level object/table in {cfg_path}")

    return parse_pack_dict(data, source_path=cfg_path.resolve())
