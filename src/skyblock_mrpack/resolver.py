"""Modrinth version resolution, dependency traversal, and MC version compatibility checking."""

from __future__ import annotations

import re
from collections import deque
from typing import Any

from .config import PackConfig, ProjectEntry
from .lockfile import LockedFile, Lockfile
from .modrinth import ModrinthClient

_RELEASE_MC_RE = re.compile(r"^\d+\.\d+(?:\.\d+)?$")


class ResolutionError(RuntimeError):
    """Raised when a mod or resourcepack cannot be resolved for the target game/loader."""


def pick_best_version(
    versions: list[dict[str, Any]],
    preferred_channels: list[str],
    *,
    pin: str | None = None,
) -> dict[str, Any]:
    """Select the best matching Modrinth version object."""
    if not versions:
        raise ResolutionError("No compatible versions available")

    if pin is not None:
        for v in versions:
            if v.get("version_number") == pin or v.get("id") == pin:
                return v
        raise ResolutionError(f"Pinned version {pin!r} not found among compatible versions")

    for channel in preferred_channels:
        for v in versions:
            if v.get("version_type") == channel:
                return v

    return versions[0]


def get_primary_file(version_obj: dict[str, Any]) -> dict[str, Any]:
    """Return the primary downloadable file from a Modrinth version object."""
    files = version_obj.get("files") or []
    if not files:
        raise ResolutionError(f"Version {version_obj.get('id')!r} has no downloadable files")
    for fobj in files:
        if fobj.get("primary"):
            return fobj
    return files[0]


def resolve_pack(config: PackConfig, client: ModrinthClient) -> Lockfile:
    """Resolve all configured mods, resourcepacks, and required transitive dependencies."""
    queue: deque[tuple[str, ProjectEntry | None, str, bool]] = deque()
    for entry in config.mods:
        queue.append((entry.slug, entry, "mod", False))
    for entry in config.resourcepacks:
        queue.append((entry.slug, entry, "resourcepack", False))

    seen_keys: set[str] = set()
    resolved_by_id: dict[str, LockedFile] = {}

    while queue:
        ident, entry, expected_type, is_dep = queue.popleft()
        if ident in seen_keys:
            continue

        proj = client.get_project(ident)
        pid = str(proj["id"])
        slug = str(proj["slug"])
        title = str(proj.get("title", slug))
        proj_type = str(proj.get("project_type", expected_type))

        seen_keys.add(ident)
        seen_keys.add(pid)
        seen_keys.add(slug)

        if pid in resolved_by_id:
            continue

        is_resourcepack = proj_type == "resourcepack" or expected_type == "resourcepack"
        if is_dep and not is_resourcepack:
            proj_loaders = proj.get("loaders")
            if (
                isinstance(proj_loaders, list)
                and proj_loaders
                and config.game.loader not in proj_loaders
            ):
                # Skip loader-specific dependencies from universal jars (e.g. Kotlin for Forge on Fabric)
                continue

        loaders = None if is_resourcepack else [config.game.loader]
        target_gvs = entry.game_versions if (entry and entry.game_versions) else [config.game.minecraft]
        versions = client.get_project_versions(
            pid,
            game_versions=target_gvs,
            loaders=loaders,
        )
        if not versions:
            raise ResolutionError(
                f"No compatible {', '.join(target_gvs)}"
                f"{'' if is_resourcepack else f' ({config.game.loader})'} "
                f"version found for {slug!r} ({pid})"
            )

        ver = pick_best_version(
            versions,
            config.game.preferred_channels,
            pin=entry.pin if entry else None,
        )
        fobj = get_primary_file(ver)

        folder = "resourcepacks" if is_resourcepack else "mods"
        filename = str(fobj["filename"])
        hashes = fobj.get("hashes", {})

        client_side = entry.client if entry else config.game.default_client
        server_side = entry.server if entry else config.game.default_server

        resolved_by_id[pid] = LockedFile(
            slug=slug,
            project_id=pid,
            title=title,
            project_type="resourcepack" if is_resourcepack else "mod",
            version_id=str(ver["id"]),
            version_number=str(ver["version_number"]),
            version_type=str(ver.get("version_type", "release")),
            path=f"{folder}/{filename}",
            filename=filename,
            url=str(fobj["url"]),
            file_size=int(fobj["size"]),
            sha1=str(hashes["sha1"]),
            sha512=str(hashes["sha512"]),
            client=client_side,
            server=server_side,
            is_dependency=is_dep,
            enable_in_options=bool(entry.enable_in_options) if entry else False,
        )

        if config.game.resolve_dependencies and not is_resourcepack:
            for dep in ver.get("dependencies", []):
                if dep.get("dependency_type") == "required":
                    dep_pid = dep.get("project_id")
                    if dep_pid and dep_pid not in seen_keys:
                        queue.append((str(dep_pid), None, "mod", True))

    sorted_files = sorted(
        resolved_by_id.values(),
        key=lambda f: (f.project_type != "mod", f.title.lower(), f.slug.lower()),
    )

    return Lockfile(
        minecraft=config.game.minecraft,
        loader=config.game.loader,
        loader_version=config.game.loader_version,
        files=sorted_files,
    )


def _mc_version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def check_mc_version_compatibility(
    config: PackConfig,
    client: ModrinthClient,
    *,
    target_versions: list[str] | None = None,
) -> dict[str, Any]:
    """Check whether configured mods/resourcepacks support newer Minecraft release versions."""
    entries = config.all_entries
    per_entry_versions: dict[str, set[str]] = {}
    discovered_releases: set[str] = set()

    for entry in entries:
        is_rp = entry.project_type == "resourcepack"
        loaders = None if is_rp else [config.game.loader]
        versions = client.get_project_versions(entry.slug, loaders=loaders)
        supported: set[str] = set()
        for v in versions:
            for gv in v.get("game_versions", []):
                supported.add(str(gv))
                if _RELEASE_MC_RE.match(str(gv)):
                    discovered_releases.add(str(gv))
        per_entry_versions[entry.slug] = supported

    if target_versions:
        candidates = list(target_versions)
    else:
        current_key = (
            _mc_version_key(config.game.minecraft)
            if _RELEASE_MC_RE.match(config.game.minecraft)
            else None
        )
        candidates = sorted(
            [
                gv
                for gv in discovered_releases
                if current_key is None or _mc_version_key(gv) > current_key
            ],
            key=_mc_version_key,
            reverse=True,
        )[:5]

    report: dict[str, Any] = {
        "currentMinecraft": config.game.minecraft,
        "totalEntries": len(entries),
        "candidates": [],
    }

    for mc_ver in candidates:
        missing = sorted(
            slug for slug, gvs in per_entry_versions.items() if mc_ver not in gvs
        )
        supported_count = len(entries) - len(missing)
        report["candidates"].append(
            {
                "minecraft": mc_ver,
                "supportedCount": supported_count,
                "totalCount": len(entries),
                "allSupported": len(missing) == 0,
                "missing": missing,
            }
        )

    return report
