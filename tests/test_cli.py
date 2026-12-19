"""End-to-end offline CLI tests with mocked Modrinth API responses."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from skyblock_mrpack.cli import main
from tests.test_resolver import SHA1_A, SHA1_B, SHA512_A, SHA512_B, _make_mock_client


class TestCLI(unittest.TestCase):
    def test_check_updates_build_and_verify_flow(self) -> None:
        projects = {
            "sodium": {"id": "PID_SOD", "slug": "sodium", "title": "Sodium", "project_type": "mod"},
            "PID_SOD": {"id": "PID_SOD", "slug": "sodium", "title": "Sodium", "project_type": "mod"},
        }
        v1 = {
            "id": "VER_1",
            "version_number": "0.8.14",
            "version_type": "release",
            "game_versions": ["1.21.11"],
            "loaders": ["fabric"],
            "dependencies": [],
            "files": [
                {
                    "primary": True,
                    "filename": "sodium-0.8.14.jar",
                    "url": "https://cdn.modrinth.com/data/PID_SOD/versions/VER_1/sodium-0.8.14.jar",
                    "size": 1000,
                    "hashes": {"sha1": SHA1_A, "sha512": SHA512_A},
                }
            ],
        }
        v2 = {
            "id": "VER_2",
            "version_number": "0.8.15",
            "version_type": "release",
            "game_versions": ["1.21.11"],
            "loaders": ["fabric"],
            "dependencies": [],
            "files": [
                {
                    "primary": True,
                    "filename": "sodium-0.8.15.jar",
                    "url": "https://cdn.modrinth.com/data/PID_SOD/versions/VER_2/sodium-0.8.15.jar",
                    "size": 1100,
                    "hashes": {"sha1": SHA1_B, "sha512": SHA512_B},
                }
            ],
        }

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg_path = root / "pack.toml"
            cfg_path.write_text(
                """
[pack]
name = "CLI Test"
version = "1.0.0"

[game]
minecraft = "1.21.11"
loader = "fabric"
loader_version = "0.20.1"

[[mods]]
slug = "sodium"
""".strip()
                + "\n",
                encoding="utf-8",
            )
            lock_path = root / "pack.lock.json"
            out_v1 = root / "v1.mrpack"
            out_v2 = root / "v2.mrpack"
            report_json = root / "report.json"
            notes_md = root / "notes.md"

            # 1. Initial build with v1
            client_v1 = _make_mock_client(projects, {"PID_SOD": [v1]})
            rc = main(
                ["build", "--config", str(cfg_path), "--lock", str(lock_path), "-o", str(out_v1)],
                client=client_v1,
            )
            self.assertEqual(rc, 0)
            self.assertTrue(lock_path.is_file())
            self.assertTrue(out_v1.is_file())

            # 2. Verify v1 against lockfile
            rc = main(["verify", str(out_v1), "--lock", str(lock_path)])
            self.assertEqual(rc, 0)

            # 3. Check updates against v2 -> exit 2 with --fail-on-updates
            client_v2 = _make_mock_client(projects, {"PID_SOD": [v2, v1]})
            rc = main(
                [
                    "check-updates",
                    "--config",
                    str(cfg_path),
                    "--lock",
                    str(lock_path),
                    "--json-out",
                    str(report_json),
                    "--markdown-out",
                    str(notes_md),
                    "--fail-on-updates",
                ],
                client=client_v2,
            )
            self.assertEqual(rc, 2)
            report = json.loads(report_json.read_text(encoding="utf-8"))
            self.assertTrue(report["hasUpdates"])
            self.assertEqual(report["updated"][0]["oldVersion"], "0.8.14")
            self.assertEqual(report["updated"][0]["newVersion"], "0.8.15")
            self.assertIn("`0.8.14` -> `0.8.15`", notes_md.read_text(encoding="utf-8"))

            # 4. Build v2, update lockfile, then frozen rebuild & verify
            rc = main(
                [
                    "build",
                    "--config",
                    str(cfg_path),
                    "--lock",
                    str(lock_path),
                    "--version",
                    "1.0.1",
                    "-o",
                    str(out_v2),
                ],
                client=client_v2,
            )
            self.assertEqual(rc, 0)
            rc = main(["verify", str(out_v2), "--lock", str(lock_path)])
            self.assertEqual(rc, 0)

            # 5. Frozen build requires no network
            out_frozen = root / "frozen.mrpack"
            rc = main(
                [
                    "build",
                    "--frozen",
                    "--config",
                    str(cfg_path),
                    "--lock",
                    str(lock_path),
                    "-o",
                    str(out_frozen),
                ],
            )
            self.assertEqual(rc, 0)
            self.assertEqual(main(["verify", str(out_frozen), "--lock", str(lock_path)]), 0)


if __name__ == "__main__":
    unittest.main()
