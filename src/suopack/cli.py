"""Command line entry point."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from . import __version__
from .core import (
    DEFAULT_MANIFEST, PackError, compare_manifests, get_root, make_manifest,
    verify_files, write_manifest,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="suopack", description="Create, verify and compare deterministic SHA-256 file manifests.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    scan = commands.add_parser("scan", aliases=["create"], help="write a manifest")
    scan.add_argument("root", type=Path, help="directory to scan")
    scan.add_argument("-o", "--output", type=Path, help=f"output file (default: ROOT/{DEFAULT_MANIFEST})")
    verify = commands.add_parser("verify", help="compare a directory to a manifest")
    verify.add_argument("root", type=Path, help="directory to scan")
    verify.add_argument("-m", "--manifest", type=Path, help=f"manifest file (default: ROOT/{DEFAULT_MANIFEST})")
    verify.add_argument("--json", action="store_true", help="emit the result as JSON")
    compare = commands.add_parser("compare", help="compare two manifests without scanning a directory")
    compare.add_argument("old_manifest", type=Path, help="baseline manifest file")
    compare.add_argument("new_manifest", type=Path, help="new manifest file")
    compare.add_argument("--json", action="store_true", help="emit the result as JSON")
    return parser


def _show_result(result: dict) -> None:
    for item in result["added"]:
        print(f"ADDED   {item['path']}")
    for item in result["missing"]:
        print(f"MISSING {item['path']}")
    for item in result["changed"]:
        print(f"CHANGED {item['path']}")
    print(
        f"{'OK' if result['ok'] else 'DIFFERENCES'}: "
        f"{result['unchanged']} unchanged, {len(result['added'])} added, "
        f"{len(result['missing'])} missing, {len(result['changed'])} changed."
    )


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "compare":
            result = compare_manifests(args.old_manifest, args.new_manifest)
        else:
            root = get_root(args.root)
            if args.command in ("scan", "create"):
                target = args.output or root / DEFAULT_MANIFEST
                document = make_manifest(root, target)
                write_manifest(target, document)
                print(f"Wrote {len(document['files'])} file records to {target}.")
                return 0
            target = args.manifest or root / DEFAULT_MANIFEST
            result = verify_files(root, target)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            _show_result(result)
        return 0 if result["ok"] else 1
    except (PackError, OSError, RuntimeError, UnicodeError) as error:
        print(f"suopack: {error}", file=sys.stderr)
        return 2
