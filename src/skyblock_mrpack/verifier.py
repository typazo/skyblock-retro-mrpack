"""Modrinth .mrpack archive validator."""

from __future__ import annotations

import json
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import LOADER_DEPENDENCY_KEYS, VALID_SIDES
from .lockfile import Lockfile

_SHA1_RE = re.compile(r"^[0-9a-fA-F]{40}$")
_SHA512_RE = re.compile(r"^[0-9a-fA-F]{128}$")
_KNOWN_LOADERS = set(LOADER_DEPENDENCY_KEYS.values())


@dataclass
class VerificationResult:
    """Outcome of verifying a .mrpack archive."""

    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "errors": self.errors,
            "warnings": self.warnings,
            "summary": self.summary,
        }


def _validate_relative_path(raw_path: Any, index: int, errors: list[str]) -> str | None:
    if not isinstance(raw_path, str) or not raw_path.strip():
        errors.append(f"files[{index}].path must be a non-empty string")
        return None
    if raw_path.startswith("/") or raw_path.startswith("\\"):
        errors.append(f"files[{index}].path must be relative, got {raw_path!r}")
    if "\\" in raw_path:
        errors.append(f"files[{index}].path must use forward slashes, got {raw_path!r}")
    parts = raw_path.split("/")
    if any(part in ("", ".", "..") for part in parts):
        errors.append(f"files[{index}].path contains invalid path segments: {raw_path!r}")
    return raw_path


def verify_mrpack(
    archive_path: str | Path,
    *,
    lockfile_path: str | Path | None = None,
) -> VerificationResult:
    """Validate a Modrinth .mrpack archive against the Modrinth modpack specification."""
    path = Path(archive_path)
    errors: list[str] = []
    warnings: list[str] = []
    summary: dict[str, Any] = {"archive": str(path)}

    if not path.is_file():
        return VerificationResult(ok=False, errors=[f"Archive not found: {path}"], summary=summary)

    try:
        zf_ctx = zipfile.ZipFile(path, "r")
    except zipfile.BadZipFile:
        return VerificationResult(
            ok=False,
            errors=[f"File is not a valid zip archive: {path}"],
            summary=summary,
        )

    with zf_ctx as zf:
        names = zf.namelist()
        summary["archiveEntries"] = len(names)
        if "modrinth.index.json" not in names:
            return VerificationResult(
                ok=False,
                errors=["Missing required 'modrinth.index.json' at archive root"],
                summary=summary,
            )

        try:
            index_data = json.loads(zf.read("modrinth.index.json").decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return VerificationResult(
                ok=False,
                errors=[f"Invalid JSON in modrinth.index.json: {exc}"],
                summary=summary,
            )

    if not isinstance(index_data, dict):
        return VerificationResult(
            ok=False,
            errors=["modrinth.index.json root must be a JSON object"],
            summary=summary,
        )

    # Top-level schema checks
    if index_data.get("formatVersion") != 1:
        errors.append(
            f"formatVersion must be 1, got {index_data.get('formatVersion')!r}"
        )
    if index_data.get("game") != "minecraft":
        errors.append(f"game must be 'minecraft', got {index_data.get('game')!r}")

    version_id = index_data.get("versionId")
    if not isinstance(version_id, str) or not version_id.strip():
        errors.append("versionId must be a non-empty string")
    else:
        summary["versionId"] = version_id

    name = index_data.get("name")
    if not isinstance(name, str) or not name.strip():
        errors.append("name must be a non-empty string")
    else:
        summary["name"] = name

    deps = index_data.get("dependencies")
    if not isinstance(deps, dict):
        errors.append("dependencies must be a JSON object")
    else:
        mc_ver = deps.get("minecraft")
        if not isinstance(mc_ver, str) or not mc_ver.strip():
            errors.append("dependencies.minecraft must be a non-empty string")
        loader_keys = [k for k in deps if k in _KNOWN_LOADERS]
        if not loader_keys:
            warnings.append(
                f"dependencies does not specify a known mod loader ({sorted(_KNOWN_LOADERS)})"
            )
        else:
            for lk in loader_keys:
                if not isinstance(deps[lk], str) or not deps[lk].strip():
                    errors.append(f"dependencies.{lk} must be a non-empty string")
        summary["dependencies"] = deps

    files = index_data.get("files")
    if not isinstance(files, list):
        errors.append("files must be a JSON array")
        return VerificationResult(ok=False, errors=errors, warnings=warnings, summary=summary)

    summary["fileCount"] = len(files)
    if not files:
        warnings.append("files list is empty")

    seen_paths: set[str] = set()
    archive_files_by_path: dict[str, dict[str, Any]] = {}

    for idx, entry in enumerate(files):
        if not isinstance(entry, dict):
            errors.append(f"files[{idx}] must be a JSON object")
            continue

        rel_path = _validate_relative_path(entry.get("path"), idx, errors)
        if rel_path is not None:
            if rel_path in seen_paths:
                errors.append(f"Duplicate file path in modrinth.index.json: {rel_path!r}")
            else:
                seen_paths.add(rel_path)
                archive_files_by_path[rel_path] = entry

        hashes = entry.get("hashes")
        if not isinstance(hashes, dict):
            errors.append(f"files[{idx}].hashes must be a JSON object")
        else:
            sha1 = hashes.get("sha1")
            sha512 = hashes.get("sha512")
            if not isinstance(sha1, str) or not _SHA1_RE.match(sha1):
                errors.append(f"files[{idx}].hashes.sha1 is missing or invalid hex (40 chars)")
            if not isinstance(sha512, str) or not _SHA512_RE.match(sha512):
                errors.append(
                    f"files[{idx}].hashes.sha512 is missing or invalid hex (128 chars)"
                )

        downloads = entry.get("downloads")
        if not isinstance(downloads, list) or not downloads:
            errors.append(f"files[{idx}].downloads must be a non-empty list of URLs")
        else:
            for url in downloads:
                if not isinstance(url, str) or not (
                    url.startswith("https://") or url.startswith("http://")
                ):
                    errors.append(f"files[{idx}].downloads contains invalid URL: {url!r}")

        file_size = entry.get("fileSize")
        if isinstance(file_size, bool) or not isinstance(file_size, int) or file_size <= 0:
            errors.append(f"files[{idx}].fileSize must be a positive integer")

        env = entry.get("env")
        if env is not None:
            if not isinstance(env, dict):
                errors.append(f"files[{idx}].env must be a JSON object if provided")
            else:
                for side_key in ("client", "server"):
                    if side_key in env and env[side_key] not in VALID_SIDES:
                        errors.append(
                            f"files[{idx}].env.{side_key} must be one of {VALID_SIDES}, "
                            f"got {env[side_key]!r}"
                        )

    # Optional lockfile cross-check
    if lockfile_path is not None:
        try:
            lock = Lockfile.load(lockfile_path)
        except Exception as exc:
            errors.append(f"Failed to load lockfile {lockfile_path}: {exc}")
        else:
            locked_by_path = {f.path: f for f in lock.files}
            for lp, lf in locked_by_path.items():
                if lp not in archive_files_by_path:
                    errors.append(f"Lockfile entry missing from archive: {lp}")
                    continue
                ae = archive_files_by_path[lp]
                ah = ae.get("hashes", {})
                if ah.get("sha1") != lf.sha1 or ah.get("sha512") != lf.sha512:
                    errors.append(f"Hash mismatch between archive and lockfile for {lp}")
                if ae.get("fileSize") != lf.file_size:
                    errors.append(f"fileSize mismatch between archive and lockfile for {lp}")
            for ap in archive_files_by_path:
                if ap not in locked_by_path:
                    errors.append(f"Extra archive file not present in lockfile: {ap}")

    return VerificationResult(
        ok=len(errors) == 0,
        errors=errors,
        warnings=warnings,
        summary=summary,
    )
