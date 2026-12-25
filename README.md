# SuoPack

Current version: 0.1.0

A small, local CLI for building deterministic SHA-256 manifests of a directory
and checking whether an artifact handoff, backup, or asset folder still
matches its original inventory. No server, AI API, or runtime dependencies.

Hash tools are already mature; SuoPack is deliberately narrower. Its output is
a stable, portable JSON inventory with relative paths, sizes, and hashes, plus
an actionable verification report separating additions, missing files, and
changed contents.

## Quick start

Python 3.11+.

```sh
python -m pip install .
suopack --version
suopack scan artifacts
suopack verify artifacts
```

The default manifest is `artifacts/suopack-manifest.json`. An explicit
destination is relative to the current directory, and can be kept outside the
scanned tree:

```sh
suopack scan artifacts -o handoff.json
suopack verify artifacts -m handoff.json --json
```

`create` is an alias of `scan`. The scan replaces the specified regular
manifest file atomically. Keep a trusted copy of the original manifest; a
manifest created by an untrusted party is not an authenticity guarantee.

To run without installing:

```sh
PYTHONPATH=src python -m suopack --help
PYTHONPATH=src python -m unittest discover -s tests -v
```

## Scope and behavior

- Each ordinary file has a case-sensitive, slash-separated relative path,
  byte size, and lower-case SHA-256 hash.
- Records are sorted by path; timestamps, absolute paths, and platform-specific
  metadata are deliberately omitted. The same tree and exclusions yield the
  same JSON bytes.
- The chosen manifest itself and VCS/cache entries named `.git`, `.hg`,
  `.svn`, or `__pycache__` are excluded. Symbolic links are not followed or
  represented. A symbolic-link root or manifest is rejected.
- Unreadable files, special files, changes detected during hashing, and
  malformed manifests produce explicit errors. Relative path traversal,
  absolute paths, backslashes, drive-letter syntax, duplicate JSON keys, and
  duplicate manifest file paths are rejected.
- Run on a stable directory with no concurrent writers; this is an inventory
  and integrity helper, not a hardened OS sandbox, archival format, backup
  scheduler, or cryptographic signature system.

### Exit status

| Code | Meaning |
| --- | --- |
| 0 | Scan completed or verification matched |
| 1 | Verification found at least one difference |
| 2 | Invalid arguments, invalid manifest, or filesystem/scan error |

Verification reports both changes and additions; an unchanged count includes
only matching records. JSON report output is suitable for scripts and CI.

MIT licensed.
