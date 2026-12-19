"""Unit tests for .mrpack archive building."""

from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from skyblock_mrpack.builder import build_mrpack, build_options_txt
from skyblock_mrpack.config import parse_pack_dict
from skyblock_mrpack.lockfile import LockedFile, Lockfile


class TestBuilder(unittest.TestCase):
    def test_build_options_txt_preserves_existing_custom_resource_packs(self) -> None:
        base = (
            'resourcePacks:["vanilla","oneconfig_sounds","programmer_art",'
            '"file/PACP_Base_Release.zip","file/crashpack32xrevamp_26.3.zip",'
            '"file/PacksHQ_v15_16x.zip","file/PacksHQ_v13_32x_OG_Overlay_1.21.11.zip"]\n'
            "menuBackgroundBlurriness:0\n"
            "damageTiltStrength:0.0\n"
        )
        # When all desired entries are already present, options.txt is preserved verbatim
        unchanged = build_options_txt(
            base,
            ["vanilla", "programmer_art"],
            ["PACP_Base_Release.zip", "PacksHQ_v15_16x.zip"],
        )
        self.assertEqual(unchanged, base)

        # When a new enabled pack is added, existing custom entries & order stay intact
        updated = build_options_txt(
            base,
            ["vanilla", "programmer_art"],
            ["PACP_Base_Release.zip", "NewPack.zip"],
        )
        lines = updated.splitlines()
        rp_list = json.loads(lines[0].split(":", 1)[1])
        self.assertEqual(
            rp_list,
            [
                "vanilla",
                "oneconfig_sounds",
                "programmer_art",
                "file/PACP_Base_Release.zip",
                "file/crashpack32xrevamp_26.3.zip",
                "file/PacksHQ_v15_16x.zip",
                "file/PacksHQ_v13_32x_OG_Overlay_1.21.11.zip",
                "file/NewPack.zip",
            ],
        )
        self.assertEqual(lines[1], "menuBackgroundBlurriness:0")
        self.assertEqual(lines[2], "damageTiltStrength:0.0")

    def test_build_mrpack_writes_index_and_overrides(self) -> None:
        cfg = parse_pack_dict(
            {
                "pack": {
                    "name": "Retro Test",
                    "version": "1.0.0",
                    "summary": "Summary",
                },
                "game": {
                    "minecraft": "1.21.11",
                    "loader": "fabric",
                    "loader_version": "0.20.1",
                },
                "overrides": {
                    "dir": "overrides",
                    "base_resource_packs": ["vanilla", "programmer_art"],
                },
                "mods": ["sodium"],
                "resourcepacks": [{"slug": "pacp", "enable_in_options": True}],
            }
        )
        lock = Lockfile(
            minecraft="1.21.11",
            loader="fabric",
            loader_version="0.20.1",
            files=[
                LockedFile(
                    slug="sodium",
                    project_id="AANobbMI",
                    title="Sodium",
                    project_type="mod",
                    version_id="V1",
                    version_number="0.8.14",
                    version_type="release",
                    path="mods/sodium.jar",
                    filename="sodium.jar",
                    url="https://cdn.modrinth.com/data/AANobbMI/versions/V1/sodium.jar",
                    file_size=1000,
                    sha1="a" * 40,
                    sha512="a" * 128,
                ),
                LockedFile(
                    slug="pacp",
                    project_id="PACP1234",
                    title="PACP",
                    project_type="resourcepack",
                    version_id="V2",
                    version_number="2.5.4",
                    version_type="release",
                    path="resourcepacks/PACP.zip",
                    filename="PACP.zip",
                    url="https://cdn.modrinth.com/data/PACP1234/versions/V2/PACP.zip",
                    file_size=2000,
                    sha1="b" * 40,
                    sha512="b" * 128,
                    enable_in_options=True,
                ),
            ],
        )

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ov = tmp_path / "overrides"
            ov.mkdir()
            (ov / "options.txt").write_text("menuBackgroundBlurriness:0\n", encoding="utf-8")
            (ov / "config").mkdir()
            (ov / "config" / "example.json").write_text('{"ok": true}\n', encoding="utf-8")
            (ov / "mods").mkdir()
            (ov / "mods" / "custom-local-mod.jar").write_bytes(b"PK\x03\x04fakejar")

            out = tmp_path / "out.mrpack"
            build_mrpack(cfg, lock, out, version_override="1.2.3", base_dir=tmp_path)

            with zipfile.ZipFile(out, "r") as zf:
                names = zf.namelist()
                self.assertIn("modrinth.index.json", names)
                self.assertIn("overrides/options.txt", names)
                self.assertIn("overrides/config/example.json", names)
                self.assertIn("overrides/mods/custom-local-mod.jar", names)

                idx = json.loads(zf.read("modrinth.index.json").decode("utf-8"))
                self.assertEqual(idx["versionId"], "1.2.3")
                self.assertEqual(idx["dependencies"]["fabric-loader"], "0.20.1")
                self.assertEqual(len(idx["files"]), 2)

                opts = zf.read("overrides/options.txt").decode("utf-8")
                self.assertIn('resourcePacks:["vanilla", "programmer_art", "file/PACP.zip"]', opts)
                self.assertIn("menuBackgroundBlurriness:0", opts)


if __name__ == "__main__":
    unittest.main()
