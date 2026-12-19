"""Unit tests for .mrpack archive verification."""

from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from typing import Any

from skyblock_mrpack.lockfile import LockedFile, Lockfile
from skyblock_mrpack.verifier import verify_mrpack


def _valid_index() -> dict[str, Any]:
    return {
        "formatVersion": 1,
        "game": "minecraft",
        "versionId": "1.0.0",
        "name": "Test Pack",
        "summary": "Valid test pack",
        "dependencies": {
            "minecraft": "1.21.11",
            "fabric-loader": "0.20.1",
        },
        "files": [
            {
                "path": "mods/sodium.jar",
                "hashes": {
                    "sha1": "a" * 40,
                    "sha512": "b" * 128,
                },
                "env": {
                    "client": "required",
                    "server": "unsupported",
                },
                "downloads": ["https://cdn.modrinth.com/data/A/versions/1/sodium.jar"],
                "fileSize": 12345,
            }
        ],
    }


def _write_archive(path: Path, index_data: Any) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("modrinth.index.json", json.dumps(index_data))
    return path


class TestVerifier(unittest.TestCase):
    def test_valid_archive_and_lockfile_match(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = _write_archive(Path(tmp) / "ok.mrpack", _valid_index())
            lock = Lockfile(
                minecraft="1.21.11",
                loader="fabric",
                loader_version="0.20.1",
                files=[
                    LockedFile(
                        slug="sodium",
                        project_id="A",
                        title="Sodium",
                        project_type="mod",
                        version_id="1",
                        version_number="0.8.14",
                        version_type="release",
                        path="mods/sodium.jar",
                        filename="sodium.jar",
                        url="https://cdn.modrinth.com/data/A/versions/1/sodium.jar",
                        file_size=12345,
                        sha1="a" * 40,
                        sha512="b" * 128,
                    )
                ],
            )
            lock_path = lock.save(Path(tmp) / "pack.lock.json")
            res = verify_mrpack(p, lockfile_path=lock_path)
            self.assertTrue(res.ok, res.errors)

    def test_rejects_duplicate_paths_bad_hashes_and_traversal(self) -> None:
        idx = _valid_index()
        idx["files"].append(
            {
                "path": "mods/sodium.jar",  # duplicate
                "hashes": {"sha1": "not-hex", "sha512": "short"},
                "env": {"client": "invalid-side", "server": "unsupported"},
                "downloads": ["ftp://invalid.example/mod.jar"],
                "fileSize": -5,
            }
        )
        idx["files"].append(
            {
                "path": "../escape.jar",
                "hashes": {"sha1": "a" * 40, "sha512": "b" * 128},
                "downloads": ["https://cdn.modrinth.com/data/B/versions/1/escape.jar"],
                "fileSize": 100,
            }
        )
        with tempfile.TemporaryDirectory() as tmp:
            p = _write_archive(Path(tmp) / "bad.mrpack", idx)
            res = verify_mrpack(p)
            self.assertFalse(res.ok)
            joined = "\n".join(res.errors)
            self.assertIn("Duplicate file path", joined)
            self.assertIn("hashes.sha1", joined)
            self.assertIn("hashes.sha512", joined)
            self.assertIn("invalid URL", joined)
            self.assertIn("fileSize", joined)
            self.assertIn("env.client", joined)
            self.assertIn("invalid path segments", joined)

    def test_rejects_missing_index_and_bad_zip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad_zip = Path(tmp) / "notazip.mrpack"
            bad_zip.write_text("not a zip", encoding="utf-8")
            self.assertFalse(verify_mrpack(bad_zip).ok)

            no_idx = Path(tmp) / "empty.mrpack"
            with zipfile.ZipFile(no_idx, "w") as zf:
                zf.writestr("overrides/options.txt", "a:1\n")
            res = verify_mrpack(no_idx)
            self.assertFalse(res.ok)
            self.assertIn("modrinth.index.json", res.errors[0])

    def test_detects_lockfile_hash_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = _write_archive(Path(tmp) / "ok.mrpack", _valid_index())
            lock = Lockfile(
                minecraft="1.21.11",
                loader="fabric",
                loader_version="0.20.1",
                files=[
                    LockedFile(
                        slug="sodium",
                        project_id="A",
                        title="Sodium",
                        project_type="mod",
                        version_id="1",
                        version_number="0.8.14",
                        version_type="release",
                        path="mods/sodium.jar",
                        filename="sodium.jar",
                        url="https://cdn.modrinth.com/data/A/versions/1/sodium.jar",
                        file_size=12345,
                        sha1="f" * 40,
                        sha512="f" * 128,
                    )
                ],
            )
            lock_path = lock.save(Path(tmp) / "pack.lock.json")
            res = verify_mrpack(p, lockfile_path=lock_path)
            self.assertFalse(res.ok)
            self.assertIn("Hash mismatch", res.errors[0])


if __name__ == "__main__":
    unittest.main()
