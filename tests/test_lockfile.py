"""Unit tests for lockfile serialization, diffing, and Markdown changelog generation."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from skyblock_mrpack.lockfile import LockedFile, Lockfile, diff_lockfiles


def _lf(slug: str, ver: str, *, vid: str | None = None, sha_char: str = "a") -> LockedFile:
    return LockedFile(
        slug=slug,
        project_id=f"PID_{slug}",
        title=slug.title(),
        project_type="mod",
        version_id=vid or f"V_{ver}",
        version_number=ver,
        version_type="release",
        path=f"mods/{slug}-{ver}.jar",
        filename=f"{slug}-{ver}.jar",
        url=f"https://cdn.modrinth.com/data/PID_{slug}/versions/{vid or f'V_{ver}'}/{slug}-{ver}.jar",
        file_size=1024,
        sha1=sha_char * 40,
        sha512=sha_char * 128,
    )


class TestLockfile(unittest.TestCase):
    def test_save_and_load_roundtrip(self) -> None:
        lock = Lockfile(
            minecraft="1.21.11",
            loader="fabric",
            loader_version="0.20.1",
            files=[_lf("sodium", "0.8.14")],
        )
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "pack.lock.json"
            lock.save(p)
            loaded = Lockfile.load(p)
        self.assertEqual(loaded, lock)

    def test_diff_detects_added_removed_updated_and_unchanged(self) -> None:
        old = Lockfile(
            minecraft="1.21.11",
            loader="fabric",
            loader_version="0.20.1",
            files=[
                _lf("sodium", "0.8.14", sha_char="a"),
                _lf("lithium", "0.21.4", sha_char="b"),
                _lf("removed-mod", "1.0.0", sha_char="c"),
            ],
        )
        new = Lockfile(
            minecraft="1.21.11",
            loader="fabric",
            loader_version="0.20.1",
            files=[
                _lf("sodium", "0.8.15", sha_char="d"),
                _lf("lithium", "0.21.4", sha_char="b"),
                _lf("added-mod", "2.0.0", sha_char="e"),
            ],
        )
        diff = diff_lockfiles(old, new)
        self.assertTrue(diff.has_changes)
        self.assertEqual([c.slug for c in diff.updated], ["sodium"])
        self.assertEqual([c.slug for c in diff.added], ["added-mod"])
        self.assertEqual([c.slug for c in diff.removed], ["removed-mod"])
        self.assertEqual(diff.unchanged_count, 1)

        md = diff.to_markdown()
        self.assertIn("### Updated (1)", md)
        self.assertIn("`0.8.14` -> `0.8.15`", md)
        self.assertIn("### Added (1)", md)
        self.assertIn("### Removed (1)", md)

    def test_diff_no_changes(self) -> None:
        lock = Lockfile(
            minecraft="1.21.11",
            loader="fabric",
            loader_version="0.20.1",
            files=[_lf("sodium", "0.8.14")],
        )
        diff = diff_lockfiles(lock, lock)
        self.assertFalse(diff.has_changes)
        self.assertIn("Up to date", diff.to_text())


if __name__ == "__main__":
    unittest.main()
