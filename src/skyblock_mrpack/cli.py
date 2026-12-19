"""Command-line interface for skyblock-mrpack."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from . import __version__
from .builder import build_mrpack
from .config import ConfigError, load_pack_config
from .lockfile import Lockfile, diff_lockfiles
from .modrinth import ModrinthAPIError, ModrinthClient
from .resolver import ResolutionError, check_mc_version_compatibility, resolve_pack
from .verifier import verify_mrpack


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="skyblock-mrpack",
        description="Build, update, and verify Modrinth .mrpack modpacks from a declarative manifest.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    subparsers = parser.add_subparsers(dest="command", required=True)

    # check-updates
    p_check = subparsers.add_parser(
        "check-updates",
        help="Check Modrinth for newer compatible versions of mods in the pack.",
    )
    p_check.add_argument(
        "--config",
        default="pack.toml",
        help="Path to declarative pack manifest (default: pack.toml)",
    )
    p_check.add_argument(
        "--lock",
        default="pack.lock.json",
        help="Path to existing lockfile to diff against (default: pack.lock.json)",
    )
    p_check.add_argument(
        "--check-mc-versions",
        action="store_true",
        help="Also check whether newer Minecraft release versions are supported across the pack.",
    )
    p_check.add_argument(
        "--mc-versions",
        nargs="+",
        default=None,
        help="Explicit Minecraft versions to check compatibility against (implies --check-mc-versions).",
    )
    p_check.add_argument(
        "--json-out",
        default=None,
        help="Optional path to write a structured JSON update report.",
    )
    p_check.add_argument(
        "--markdown-out",
        default=None,
        help="Optional path to write a Markdown changelog summary.",
    )
    p_check.add_argument(
        "--fail-on-updates",
        action="store_true",
        help="Exit with code 2 when updates are detected.",
    )

    # build
    p_build = subparsers.add_parser(
        "build",
        help="Resolve Modrinth files (or use lockfile) and assemble a .mrpack archive.",
    )
    p_build.add_argument(
        "--config",
        default="pack.toml",
        help="Path to declarative pack manifest (default: pack.toml)",
    )
    p_build.add_argument(
        "--lock",
        default="pack.lock.json",
        help="Path to lockfile (default: pack.lock.json)",
    )
    p_build.add_argument(
        "-o",
        "--output",
        default=None,
        help="Output .mrpack file path (defaults to [pack].output_filename).",
    )
    p_build.add_argument(
        "--version",
        dest="pack_version",
        default=None,
        help="Override versionId written to modrinth.index.json.",
    )
    p_build.add_argument(
        "--frozen",
        action="store_true",
        help="Build offline strictly from pack.lock.json without querying Modrinth.",
    )
    p_build.add_argument(
        "--no-lock-update",
        action="store_true",
        help="Resolve from Modrinth without overwriting pack.lock.json.",
    )
    p_build.add_argument(
        "--changelog-out",
        default=None,
        help="Optional path to write Markdown release notes comparing previous vs new lockfile.",
    )

    # verify
    p_verify = subparsers.add_parser(
        "verify",
        help="Validate a .mrpack archive (schema, hashes, required fields, duplicate paths).",
    )
    p_verify.add_argument("archive", help="Path to the .mrpack archive to verify.")
    p_verify.add_argument(
        "--lock",
        default=None,
        help="Optional lockfile path to verify exact file/hash parity.",
    )
    p_verify.add_argument(
        "--json",
        dest="as_json",
        action="store_true",
        help="Output verification result as JSON.",
    )

    return parser


def _cmd_check_updates(args: argparse.Namespace, client: ModrinthClient) -> int:
    config = load_pack_config(args.config)
    lock_path = Path(args.lock)
    old_lock = Lockfile.load(lock_path) if lock_path.is_file() else None

    new_lock = resolve_pack(config, client)
    diff = diff_lockfiles(old_lock, new_lock)

    print(diff.to_text())

    report = diff.to_dict()
    report["pack"] = {
        "name": config.name,
        "version": config.version,
        "minecraft": config.game.minecraft,
        "loader": config.game.loader,
        "loaderVersion": config.game.loader_version,
    }

    if args.check_mc_versions or args.mc_versions:
        mc_report = check_mc_version_compatibility(
            config,
            client,
            target_versions=args.mc_versions,
        )
        report["mcCompatibility"] = mc_report
        print("\nMinecraft Version Compatibility:")
        if not mc_report["candidates"]:
            print("  No newer release versions discovered.")
        for cand in mc_report["candidates"]:
            status = "READY" if cand["allSupported"] else f"missing {len(cand['missing'])}"
            print(
                f"  - {cand['minecraft']}: {cand['supportedCount']}/{cand['totalCount']} ({status})"
            )

    if args.json_out:
        out_path = Path(args.json_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    if args.markdown_out:
        md_path = Path(args.markdown_out)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(diff.to_markdown(), encoding="utf-8")

    if args.fail_on_updates and diff.has_changes:
        return 2
    return 0


def _cmd_build(args: argparse.Namespace, client: ModrinthClient) -> int:
    config = load_pack_config(args.config)
    lock_path = Path(args.lock)
    old_lock = Lockfile.load(lock_path) if lock_path.is_file() else None

    if args.frozen:
        if old_lock is None:
            print(f"Error: --frozen requested but lockfile not found: {lock_path}", file=sys.stderr)
            return 1
        lockfile = old_lock
    else:
        lockfile = resolve_pack(config, client)
        if not args.no_lock_update:
            lockfile.save(lock_path)

    diff = diff_lockfiles(old_lock, lockfile)

    output_path = Path(args.output) if args.output else Path(config.output_filename)
    built = build_mrpack(
        config,
        lockfile,
        output_path,
        version_override=args.pack_version,
    )

    if args.changelog_out:
        md_path = Path(args.changelog_out)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(diff.to_markdown(), encoding="utf-8")

    size = built.stat().st_size
    print(f"Built {built} ({len(lockfile.files)} files, {size} bytes)")
    if not args.frozen and old_lock is not None:
        print(diff.to_text())
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    result = verify_mrpack(args.archive, lockfile_path=args.lock)
    if args.as_json:
        print(json.dumps(result.to_dict(), indent=2))
    else:
        if result.ok:
            print(
                f"[OK] {args.archive} is valid "
                f"({result.summary.get('fileCount', 0)} files, "
                f"versionId={result.summary.get('versionId')!r})"
            )
        else:
            print(f"[FAIL] {args.archive} failed verification:", file=sys.stderr)
            for err in result.errors:
                print(f"  - {err}", file=sys.stderr)
        for warn in result.warnings:
            print(f"  [WARN] {warn}")

    return 0 if result.ok else 1


def main(argv: Sequence[str] | None = None, *, client: ModrinthClient | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    api_client = client or ModrinthClient()

    try:
        if args.command == "check-updates":
            return _cmd_check_updates(args, api_client)
        if args.command == "build":
            return _cmd_build(args, api_client)
        if args.command == "verify":
            return _cmd_verify(args)
        parser.error(f"Unknown command: {args.command}")
    except (ConfigError, ResolutionError, ModrinthAPIError, OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0
