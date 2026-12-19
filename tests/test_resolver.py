"""Unit tests for Modrinth version resolution and MC compatibility checking."""

from __future__ import annotations

import unittest
import urllib.parse
from typing import Any

from skyblock_mrpack.config import parse_pack_dict
from skyblock_mrpack.modrinth import ModrinthClient
from skyblock_mrpack.resolver import (
    ResolutionError,
    check_mc_version_compatibility,
    pick_best_version,
    resolve_pack,
)

SHA1_A = "a" * 40
SHA512_A = "a" * 128
SHA1_B = "b" * 40
SHA512_B = "b" * 128
SHA1_C = "c" * 40
SHA512_C = "c" * 128


def _make_mock_client(
    projects: dict[str, dict[str, Any]],
    versions: dict[str, list[dict[str, Any]]],
) -> ModrinthClient:
    """Create a ModrinthClient backed by in-memory project & version fixtures."""

    def fake_get(url: str, headers: dict[str, str], timeout: float) -> Any:
        parsed = urllib.parse.urlparse(url)
        parts = parsed.path.strip("/").split("/")
        # /v2/project/<ident> or /v2/project/<ident>/version
        ident = parts[2]
        if len(parts) == 3:
            return projects[ident]
        if len(parts) == 4 and parts[3] == "version":
            qs = urllib.parse.parse_qs(parsed.query)
            all_vers = versions[ident]
            if "game_versions" in qs:
                import json

                req_gvs = set(json.loads(qs["game_versions"][0]))
                all_vers = [v for v in all_vers if req_gvs.intersection(v.get("game_versions", []))]
            if "loaders" in qs:
                import json

                req_loaders = set(json.loads(qs["loaders"][0]))
                all_vers = [v for v in all_vers if req_loaders.intersection(v.get("loaders", []))]
            return all_vers
        raise AssertionError(f"Unexpected URL: {url}")

    return ModrinthClient(http_get=fake_get)


class TestResolver(unittest.TestCase):
    def test_pick_best_version_prefers_release_over_beta(self) -> None:
        versions = [
            {"id": "v2", "version_number": "2.0.0-beta.1", "version_type": "beta"},
            {"id": "v1", "version_number": "1.9.0", "version_type": "release"},
        ]
        chosen = pick_best_version(versions, ["release", "beta", "alpha"])
        self.assertEqual(chosen["id"], "v1")

    def test_pick_best_version_respects_pin(self) -> None:
        versions = [
            {"id": "v2", "version_number": "2.0.0", "version_type": "release"},
            {"id": "v1", "version_number": "1.9.0", "version_type": "release"},
        ]
        chosen = pick_best_version(versions, ["release"], pin="1.9.0")
        self.assertEqual(chosen["id"], "v1")

    def test_resolve_pack_with_transitive_dep_and_resourcepack(self) -> None:
        projects = {
            "my-mod": {"id": "PID_MOD", "slug": "my-mod", "title": "My Mod", "project_type": "mod"},
            "PID_MOD": {"id": "PID_MOD", "slug": "my-mod", "title": "My Mod", "project_type": "mod"},
            "PID_DEP": {"id": "PID_DEP", "slug": "core-lib", "title": "Core Lib", "project_type": "mod"},
            "retro-rp": {
                "id": "PID_RP",
                "slug": "retro-rp",
                "title": "Retro Pack",
                "project_type": "resourcepack",
            },
        }
        versions = {
            "PID_MOD": [
                {
                    "id": "VER_MOD_BETA",
                    "version_number": "2.0.0-beta.1",
                    "version_type": "beta",
                    "game_versions": ["1.21.11"],
                    "loaders": ["fabric"],
                    "dependencies": [],
                    "files": [],
                },
                {
                    "id": "VER_MOD_REL",
                    "version_number": "1.5.0",
                    "version_type": "release",
                    "game_versions": ["1.21.11"],
                    "loaders": ["fabric"],
                    "dependencies": [
                        {"project_id": "PID_DEP", "dependency_type": "required"},
                        {"project_id": "PID_OPT", "dependency_type": "optional"},
                    ],
                    "files": [
                        {
                            "primary": True,
                            "filename": "my-mod-1.5.0.jar",
                            "url": "https://cdn.modrinth.com/data/PID_MOD/versions/VER_MOD_REL/my-mod-1.5.0.jar",
                            "size": 12345,
                            "hashes": {"sha1": SHA1_A, "sha512": SHA512_A},
                        }
                    ],
                },
            ],
            "PID_DEP": [
                {
                    "id": "VER_DEP",
                    "version_number": "1.0.0",
                    "version_type": "release",
                    "game_versions": ["1.21.11"],
                    "loaders": ["fabric"],
                    "dependencies": [],
                    "files": [
                        {
                            "primary": True,
                            "filename": "core-lib-1.0.0.jar",
                            "url": "https://cdn.modrinth.com/data/PID_DEP/versions/VER_DEP/core-lib-1.0.0.jar",
                            "size": 5555,
                            "hashes": {"sha1": SHA1_B, "sha512": SHA512_B},
                        }
                    ],
                }
            ],
            "PID_RP": [
                {
                    "id": "VER_RP",
                    "version_number": "3.0",
                    "version_type": "release",
                    "game_versions": ["1.21.11"],
                    "loaders": ["minecraft"],
                    "dependencies": [],
                    "files": [
                        {
                            "primary": True,
                            "filename": "RetroPack.zip",
                            "url": "https://cdn.modrinth.com/data/PID_RP/versions/VER_RP/RetroPack.zip",
                            "size": 99999,
                            "hashes": {"sha1": SHA1_C, "sha512": SHA512_C},
                        }
                    ],
                }
            ],
        }

        cfg = parse_pack_dict(
            {
                "pack": {"name": "Demo", "version": "1.0.0"},
                "game": {"minecraft": "1.21.11", "loader": "fabric", "loader_version": "0.20.1"},
                "mods": [{"slug": "my-mod", "client": "optional", "server": "unsupported"}],
                "resourcepacks": [{"slug": "retro-rp", "enable_in_options": True}],
            }
        )
        client = _make_mock_client(projects, versions)
        lock = resolve_pack(cfg, client)

        self.assertEqual([f.slug for f in lock.files], ["core-lib", "my-mod", "retro-rp"])
        dep = lock.files[0]
        mod = lock.files[1]
        rp = lock.files[2]

        self.assertTrue(dep.is_dependency)
        self.assertEqual(dep.client, "required")
        self.assertFalse(mod.is_dependency)
        self.assertEqual(mod.client, "optional")
        self.assertEqual(mod.version_number, "1.5.0")
        self.assertEqual(rp.path, "resourcepacks/RetroPack.zip")
        self.assertTrue(rp.enable_in_options)

    def test_missing_compatible_version_raises(self) -> None:
        projects = {
            "old-mod": {"id": "PID_OLD", "slug": "old-mod", "title": "Old Mod", "project_type": "mod"}
        }
        versions = {
            "PID_OLD": [
                {
                    "id": "V1",
                    "version_number": "1.0.0",
                    "version_type": "release",
                    "game_versions": ["1.20.4"],
                    "loaders": ["fabric"],
                    "files": [],
                }
            ]
        }
        cfg = parse_pack_dict(
            {
                "pack": {"name": "Demo", "version": "1.0.0"},
                "game": {"minecraft": "1.21.11", "loader": "fabric", "loader_version": "0.20.1"},
                "mods": ["old-mod"],
            }
        )
        client = _make_mock_client(projects, versions)
        with self.assertRaises(ResolutionError):
            resolve_pack(cfg, client)

    def test_check_mc_version_compatibility(self) -> None:
        projects = {
            "mod-a": {"id": "A", "slug": "mod-a", "title": "Mod A", "project_type": "mod"},
            "mod-b": {"id": "B", "slug": "mod-b", "title": "Mod B", "project_type": "mod"},
        }
        versions = {
            "mod-a": [
                {"id": "1", "game_versions": ["26.1", "1.21.11"], "loaders": ["fabric"]},
                {"id": "2", "game_versions": ["26.2"], "loaders": ["fabric"]},
            ],
            "mod-b": [
                {"id": "3", "game_versions": ["26.1", "1.21.11"], "loaders": ["fabric"]},
            ],
        }
        cfg = parse_pack_dict(
            {
                "pack": {"name": "Demo", "version": "1.0.0"},
                "game": {"minecraft": "1.21.11", "loader": "fabric", "loader_version": "0.20.1"},
                "mods": ["mod-a", "mod-b"],
            }
        )
        client = _make_mock_client(projects, versions)
        report = check_mc_version_compatibility(cfg, client)

        by_mc = {c["minecraft"]: c for c in report["candidates"]}
        self.assertIn("26.1", by_mc)
        self.assertTrue(by_mc["26.1"]["allSupported"])
        self.assertIn("26.2", by_mc)
        self.assertFalse(by_mc["26.2"]["allSupported"])
        self.assertEqual(by_mc["26.2"]["missing"], ["mod-b"])


if __name__ == "__main__":
    unittest.main()
