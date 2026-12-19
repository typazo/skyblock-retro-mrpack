"""Unit tests for declarative pack manifest parsing."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from skyblock_mrpack.config import ConfigError, load_pack_config, parse_pack_dict


class TestConfig(unittest.TestCase):
    def test_load_repo_pack_toml(self) -> None:
        repo_pack = Path(__file__).resolve().parent.parent / "pack.toml"
        cfg = load_pack_config(repo_pack)
        self.assertEqual(cfg.name, "Retro SkyBlock 26.3")
        self.assertEqual(cfg.output_filename, "Retro-SkyBlock-26.3.mrpack")
        self.assertEqual(cfg.game.minecraft, "26.3")
        self.assertEqual(cfg.game.loader, "fabric")
        self.assertEqual(cfg.game.loader_version, "0.20.1")
        self.assertEqual(cfg.game.loader_dependency_key, "fabric-loader")
        self.assertEqual(len(cfg.mods), 40)
        self.assertEqual(len(cfg.resourcepacks), 2)
        self.assertEqual([r.slug for r in cfg.resourcepacks], ["pacp", "packshq"])
        self.assertTrue(cfg.resourcepacks[0].enable_in_options)
        self.assertEqual(cfg.resourcepacks[1].game_versions, ["26.3", "1.21.11"])

    def test_load_json_manifest_and_side_overrides(self) -> None:
        raw = {
            "pack": {
                "name": "Test Pack",
                "version": "0.1.0",
                "summary": "A test pack",
            },
            "game": {
                "minecraft": "1.21.11",
                "loader": "neoforge",
                "loader_version": "21.11.5",
                "default_client": "required",
                "default_server": "required",
            },
            "mods": [
                "shorthand-mod",
                {"slug": "client-opt", "optional": True, "server": "unsupported", "pin": "1.2.3"},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "pack.json"
            p.write_text(json.dumps(raw), encoding="utf-8")
            cfg = load_pack_config(p)

        self.assertEqual(cfg.game.loader_dependency_key, "neoforge")
        self.assertEqual(cfg.output_filename, "Test-Pack.mrpack")
        self.assertEqual(cfg.mods[0].slug, "shorthand-mod")
        self.assertEqual(cfg.mods[0].client, "required")
        self.assertEqual(cfg.mods[0].server, "required")
        self.assertEqual(cfg.mods[1].client, "optional")
        self.assertEqual(cfg.mods[1].server, "unsupported")
        self.assertEqual(cfg.mods[1].pin, "1.2.3")

    def test_invalid_loader_raises(self) -> None:
        with self.assertRaises(ConfigError):
            parse_pack_dict(
                {
                    "pack": {"name": "X", "version": "1.0.0"},
                    "game": {"minecraft": "1.21.11", "loader": "rift", "loader_version": "1.0"},
                    "mods": ["fabric-api"],
                }
            )

    def test_duplicate_mod_slug_raises(self) -> None:
        with self.assertRaises(ConfigError):
            parse_pack_dict(
                {
                    "pack": {"name": "X", "version": "1.0.0"},
                    "game": {"minecraft": "1.21.11", "loader": "fabric", "loader_version": "0.20.1"},
                    "mods": ["sodium", {"slug": "sodium"}],
                }
            )

    def test_invalid_side_raises(self) -> None:
        with self.assertRaises(ConfigError):
            parse_pack_dict(
                {
                    "pack": {"name": "X", "version": "1.0.0"},
                    "game": {"minecraft": "1.21.11", "loader": "fabric", "loader_version": "0.20.1"},
                    "mods": [{"slug": "sodium", "client": "mandatory"}],
                }
            )


if __name__ == "__main__":
    unittest.main()
