"""Reproducible lockfile (pack.lock.json) loading, saving, diffing, and changelog formatting."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

LOCKFILE_VERSION = 1


@dataclass(frozen=True)
class LockedFile:
    """A resolved Modrinth file pinned in pack.lock.json."""

    slug: str
    project_id: str
    title: str
    project_type: str  # "mod" or "resourcepack"
    version_id: str
    version_number: str
    version_type: str
    path: str
    filename: str
    url: str
    file_size: int
    sha1: str
    sha512: str
    client: str = "required"
    server: str = "unsupported"
    is_dependency: bool = False
    enable_in_options: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "slug": self.slug,
            "projectId": self.project_id,
            "title": self.title,
            "projectType": self.project_type,
            "versionId": self.version_id,
            "versionNumber": self.version_number,
            "versionType": self.version_type,
            "path": self.path,
            "filename": self.filename,
            "url": self.url,
            "fileSize": self.file_size,
            "hashes": {
                "sha1": self.sha1,
                "sha512": self.sha512,
            },
            "env": {
                "client": self.client,
                "server": self.server,
            },
            "isDependency": self.is_dependency,
            "enableInOptions": self.enable_in_options,
        }

    def to_mrpack_entry(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "hashes": {
                "sha1": self.sha1,
                "sha512": self.sha512,
            },
            "env": {
                "client": self.client,
                "server": self.server,
            },
            "downloads": [self.url],
            "fileSize": self.file_size,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LockedFile:
        hashes = data.get("hashes", {})
        env = data.get("env", {})
        return cls(
            slug=str(data["slug"]),
            project_id=str(data["projectId"]),
            title=str(data["title"]),
            project_type=str(data.get("projectType", "mod")),
            version_id=str(data["versionId"]),
            version_number=str(data["versionNumber"]),
            version_type=str(data.get("versionType", "release")),
            path=str(data["path"]),
            filename=str(data["filename"]),
            url=str(data["url"]),
            file_size=int(data["fileSize"]),
            sha1=str(hashes["sha1"]),
            sha512=str(hashes["sha512"]),
            client=str(env.get("client", "required")),
            server=str(env.get("server", "unsupported")),
            is_dependency=bool(data.get("isDependency", False)),
            enable_in_options=bool(data.get("enableInOptions", False)),
        )


@dataclass(frozen=True)
class Lockfile:
    """Complete lockfile representing a reproducible modpack resolution."""

    minecraft: str
    loader: str
    loader_version: str
    files: list[LockedFile]
    lockfile_version: int = LOCKFILE_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "lockfileVersion": self.lockfile_version,
            "minecraft": self.minecraft,
            "loader": self.loader,
            "loaderVersion": self.loader_version,
            "files": [f.to_dict() for f in self.files],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Lockfile:
        version = int(data.get("lockfileVersion", LOCKFILE_VERSION))
        if version != LOCKFILE_VERSION:
            raise ValueError(f"Unsupported lockfileVersion: {version}")
        return cls(
            lockfile_version=version,
            minecraft=str(data["minecraft"]),
            loader=str(data["loader"]),
            loader_version=str(data["loaderVersion"]),
            files=[LockedFile.from_dict(item) for item in data.get("files", [])],
        )

    @classmethod
    def load(cls, path: str | Path) -> Lockfile:
        lock_path = Path(path)
        data = json.loads(lock_path.read_text(encoding="utf-8"))
        return cls.from_dict(data)

    def save(self, path: str | Path) -> Path:
        lock_path = Path(path)
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock_path.write_text(json.dumps(self.to_dict(), indent=2) + "\n", encoding="utf-8")
        return lock_path


@dataclass(frozen=True)
class FileChange:
    """Single mod/resourcepack change between two lockfiles."""

    kind: str  # "added" | "removed" | "updated"
    slug: str
    title: str
    project_type: str
    old_version: str | None = None
    new_version: str | None = None
    old_filename: str | None = None
    new_filename: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "slug": self.slug,
            "title": self.title,
            "projectType": self.project_type,
            "oldVersion": self.old_version,
            "newVersion": self.new_version,
            "oldFilename": self.old_filename,
            "newFilename": self.new_filename,
        }


@dataclass(frozen=True)
class LockfileDiff:
    """Structured diff between an old lockfile and a new lockfile."""

    added: list[FileChange] = field(default_factory=list)
    removed: list[FileChange] = field(default_factory=list)
    updated: list[FileChange] = field(default_factory=list)
    unchanged_count: int = 0
    minecraft_changed: tuple[str, str] | None = None
    loader_changed: tuple[str, str] | None = None

    @property
    def has_changes(self) -> bool:
        return bool(
            self.added
            or self.removed
            or self.updated
            or self.minecraft_changed
            or self.loader_changed
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "hasUpdates": self.has_changes,
            "summary": {
                "added": len(self.added),
                "removed": len(self.removed),
                "updated": len(self.updated),
                "unchanged": self.unchanged_count,
            },
            "minecraftChanged": list(self.minecraft_changed) if self.minecraft_changed else None,
            "loaderChanged": list(self.loader_changed) if self.loader_changed else None,
            "added": [c.to_dict() for c in self.added],
            "removed": [c.to_dict() for c in self.removed],
            "updated": [c.to_dict() for c in self.updated],
        }

    def to_text(self) -> str:
        if not self.has_changes:
            return f"Up to date ({self.unchanged_count} files unchanged)."

        lines: list[str] = []
        if self.minecraft_changed:
            lines.append(
                f"Minecraft: {self.minecraft_changed[0]} -> {self.minecraft_changed[1]}"
            )
        if self.loader_changed:
            lines.append(f"Loader: {self.loader_changed[0]} -> {self.loader_changed[1]}")
        if self.updated:
            lines.append(f"Updated ({len(self.updated)}):")
            for c in self.updated:
                lines.append(f"  ~ {c.title} ({c.slug}): {c.old_version} -> {c.new_version}")
        if self.added:
            lines.append(f"Added ({len(self.added)}):")
            for c in self.added:
                lines.append(f"  + {c.title} ({c.slug}): {c.new_version}")
        if self.removed:
            lines.append(f"Removed ({len(self.removed)}):")
            for c in self.removed:
                lines.append(f"  - {c.title} ({c.slug}): {c.old_version}")
        lines.append(f"Unchanged: {self.unchanged_count}")
        return "\n".join(lines)

    def to_markdown(self, *, heading: str = "Modpack Changes") -> str:
        lines: list[str] = [f"## {heading}", ""]
        if not self.has_changes:
            lines.append(f"No mod changes ({self.unchanged_count} files unchanged).")
            return "\n".join(lines) + "\n"

        if self.minecraft_changed:
            lines.append(
                f"- **Minecraft:** `{self.minecraft_changed[0]}` -> `{self.minecraft_changed[1]}`"
            )
        if self.loader_changed:
            lines.append(
                f"- **Loader:** `{self.loader_changed[0]}` -> `{self.loader_changed[1]}`"
            )
        if self.minecraft_changed or self.loader_changed:
            lines.append("")

        if self.updated:
            lines.append(f"### Updated ({len(self.updated)})")
            for c in self.updated:
                lines.append(
                    f"- **{c.title}** (`{c.slug}`): `{c.old_version}` -> `{c.new_version}`"
                )
            lines.append("")

        if self.added:
            lines.append(f"### Added ({len(self.added)})")
            for c in self.added:
                lines.append(f"- **{c.title}** (`{c.slug}`): `{c.new_version}`")
            lines.append("")

        if self.removed:
            lines.append(f"### Removed ({len(self.removed)})")
            for c in self.removed:
                lines.append(f"- **{c.title}** (`{c.slug}`): `{c.old_version}`")
            lines.append("")

        lines.append(f"*{self.unchanged_count} files unchanged.*")
        return "\n".join(lines) + "\n"


def diff_lockfiles(old: Lockfile | None, new: Lockfile) -> LockfileDiff:
    """Compute a deterministic diff between an optional previous lockfile and a new lockfile."""
    if old is None:
        added = [
            FileChange(
                kind="added",
                slug=f.slug,
                title=f.title,
                project_type=f.project_type,
                new_version=f.version_number,
                new_filename=f.filename,
            )
            for f in sorted(new.files, key=lambda x: x.slug)
        ]
        return LockfileDiff(added=added, unchanged_count=0)

    old_by_slug = {f.slug: f for f in old.files}
    new_by_slug = {f.slug: f for f in new.files}

    added: list[FileChange] = []
    removed: list[FileChange] = []
    updated: list[FileChange] = []
    unchanged = 0

    for slug in sorted(new_by_slug):
        nf = new_by_slug[slug]
        of = old_by_slug.get(slug)
        if of is None:
            added.append(
                FileChange(
                    kind="added",
                    slug=nf.slug,
                    title=nf.title,
                    project_type=nf.project_type,
                    new_version=nf.version_number,
                    new_filename=nf.filename,
                )
            )
        elif (
            of.version_id != nf.version_id
            or of.version_number != nf.version_number
            or of.sha512 != nf.sha512
        ):
            updated.append(
                FileChange(
                    kind="updated",
                    slug=nf.slug,
                    title=nf.title,
                    project_type=nf.project_type,
                    old_version=of.version_number,
                    new_version=nf.version_number,
                    old_filename=of.filename,
                    new_filename=nf.filename,
                )
            )
        else:
            unchanged += 1

    for slug in sorted(old_by_slug):
        if slug not in new_by_slug:
            of = old_by_slug[slug]
            removed.append(
                FileChange(
                    kind="removed",
                    slug=of.slug,
                    title=of.title,
                    project_type=of.project_type,
                    old_version=of.version_number,
                    old_filename=of.filename,
                )
            )

    mc_changed = (old.minecraft, new.minecraft) if old.minecraft != new.minecraft else None
    old_loader = f"{old.loader} {old.loader_version}"
    new_loader = f"{new.loader} {new.loader_version}"
    loader_changed = (old_loader, new_loader) if old_loader != new_loader else None

    return LockfileDiff(
        added=added,
        removed=removed,
        updated=updated,
        unchanged_count=unchanged,
        minecraft_changed=mc_changed,
        loader_changed=loader_changed,
    )
