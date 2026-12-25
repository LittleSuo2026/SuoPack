"""Manifest format, scanning and verification. No network or shell use."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile
from typing import Any


FORMAT = "suopack-manifest"
VERSION = 1
ALGORITHM = "sha256"
EXCLUDED_COMPONENTS = frozenset({".git", ".hg", ".svn", "__pycache__"})
DEFAULT_MANIFEST = "suopack-manifest.json"


class PackError(Exception):
    """An invalid input or a scan that could not safely finish."""


def get_root(root: Path) -> Path:
    root = root.absolute()
    if root.is_symlink():
        raise PackError(f"root must not be a symbolic link: {root}")
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise PackError(f"root is not a directory: {root}")
    return root


def canonical_path(value: Any) -> str:
    """A manifest path is a relative, nonempty POSIX path."""
    if not isinstance(value, str) or not value:
        raise PackError("manifest path must be a nonempty string")
    if any(ord(c) < 32 or ord(c) == 127 or 0xD800 <= ord(c) <= 0xDFFF for c in value):
        raise PackError(f"unsupported control character in path: {value!r}")
    if "\\" in value or ":" in value or any(p in ("", ".", "..") for p in value.split("/")):
        raise PackError(f"unsafe or nonportable manifest path: {value!r}")
    return value


def _stat_identity(s: os.stat_result) -> tuple[int, int, int, int, int]:
    return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)


def _check_containment(path: Path, root: Path) -> None:
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(root) or resolved != path:
        raise PackError(f"path escaped the root or crossed a symbolic link: {path}")


def _hash_file(path: Path, root: Path) -> dict[str, Any]:
    _check_containment(path, root)
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode):
        raise PackError(f"not a regular file: {path}")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    flags |= getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, "rb") as handle:
        started = os.fstat(handle.fileno())
        if not stat.S_ISREG(started.st_mode) or _stat_identity(before) != _stat_identity(started):
            raise PackError(f"file changed while opening it: {path}")
        digest = hashlib.sha256()
        size = 0
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
            size += len(block)
        finished = os.fstat(handle.fileno())
        if _stat_identity(started) != _stat_identity(finished) or size != finished.st_size:
            raise PackError(f"file changed while hashing it: {path}")
    _check_containment(path, root)
    if _stat_identity(path.lstat()) != _stat_identity(finished):
        raise PackError(f"file changed while hashing it: {path}")
    relative = canonical_path(path.relative_to(root).as_posix())
    return {"path": relative, "size": size, "sha256": digest.hexdigest()}


def scan_files(root: Path, manifest_path: Path | None = None) -> list[dict[str, Any]]:
    """Walk ordinary files only; reject unexpected special files."""
    root = get_root(root)
    excluded_manifest = manifest_path.resolve() if manifest_path is not None else None
    files: list[dict[str, Any]] = []

    def walk_error(error: OSError) -> None:
        raise error

    for dirname, dirnames, names in os.walk(root, topdown=True, followlinks=False, onerror=walk_error):
        current = Path(dirname)
        _check_containment(current, root)
        dirnames[:] = sorted(d for d in dirnames if d not in EXCLUDED_COMPONENTS and not (current / d).is_symlink())
        for name in sorted(names):
            if name in EXCLUDED_COMPONENTS:
                continue
            path = current / name
            if path == excluded_manifest:
                continue
            if path.is_symlink():
                continue
            files.append(_hash_file(path, root))
    files.sort(key=lambda item: item["path"])
    return files


def make_manifest(root: Path, manifest_path: Path) -> dict[str, Any]:
    return {
        "format": FORMAT,
        "version": VERSION,
        "algorithm": ALGORITHM,
        "files": scan_files(root, manifest_path),
    }


def write_manifest(path: Path, manifest: dict[str, Any]) -> None:
    """Atomically replace a regular destination; do not write through a symlink."""
    path = path.absolute()
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise PackError(f"manifest output must be a regular file: {path}")
    temp_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=path.parent,
            prefix=".suopack-", suffix=".tmp", delete=False,
        ) as handle:
            temp_name = handle.name
            json.dump(manifest, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(temp_name, path)
        temp_name = None
    finally:
        if temp_name is not None:
            Path(temp_name).unlink(missing_ok=True)


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise PackError(f"duplicate JSON key: {key!r}")
        result[key] = value
    return result


def read_manifest(path: Path) -> dict[str, Any]:
    try:
        if path.is_symlink() or not stat.S_ISREG(path.lstat().st_mode):
            raise PackError(f"manifest must be a regular file: {path}")
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object)
    except (UnicodeError, json.JSONDecodeError) as error:
        raise PackError(f"invalid JSON manifest: {error}") from error

    if not isinstance(data, dict) or set(data) != {"format", "version", "algorithm", "files"}:
        raise PackError("invalid manifest structure")
    if data["format"] != FORMAT or type(data["version"]) is not int or data["version"] != VERSION or data["algorithm"] != ALGORITHM:
        raise PackError("unsupported manifest format, version or hash algorithm")
    if not isinstance(data["files"], list):
        raise PackError("manifest files must be an array")

    seen: set[str] = set()
    for item in data["files"]:
        if not isinstance(item, dict) or set(item) != {"path", "size", "sha256"}:
            raise PackError("invalid manifest file record")
        name = canonical_path(item["path"])
        if name in seen:
            raise PackError(f"duplicate manifest path: {name!r}")
        seen.add(name)
        if type(item["size"]) is not int or item["size"] < 0:
            raise PackError(f"invalid size for manifest path: {name!r}")
        digest = item["sha256"]
        if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise PackError(f"invalid SHA-256 for manifest path: {name!r}")
    return data


def _compare_records(
    old_records: list[dict[str, Any]], new_records: list[dict[str, Any]]
) -> dict[str, Any]:
    """Compare two validated inventories in the same direction on each call."""
    expected = {x["path"]: x for x in old_records}
    actual = {x["path"]: x for x in new_records}
    added = [actual[k] for k in sorted(actual.keys() - expected.keys())]
    missing = [expected[k] for k in sorted(expected.keys() - actual.keys())]
    changed = [
        {"path": k, "expected": expected[k], "actual": actual[k]}
        for k in sorted(expected.keys() & actual.keys())
        if expected[k] != actual[k]
    ]
    unchanged = len(expected.keys() & actual.keys()) - len(changed)
    return {
        "ok": not (added or missing or changed),
        "added": added,
        "missing": missing,
        "changed": changed,
        "unchanged": unchanged,
    }


def verify_files(root: Path, manifest_path: Path) -> dict[str, Any]:
    expected = read_manifest(manifest_path)["files"]
    return _compare_records(expected, scan_files(root, manifest_path))


def compare_manifests(old_path: Path, new_path: Path) -> dict[str, Any]:
    """Compare only the validated manifests; no original files are needed."""
    old_records = read_manifest(old_path)["files"]
    new_records = read_manifest(new_path)["files"]
    return _compare_records(old_records, new_records)
