# SuoPack

> **This project has been merged into [SuoCheck](https://github.com/LittleSuo2026/SuoCheck) as of SuoCheck v0.2.0.** Use `suocheck manifest scan`, `verify`, and `compare`; the `suopack` compatibility command and existing manifest files still work. Historical releases and the original dogfooding evidence remain available here. This repository is no longer independently maintained.

Current version: 0.2.0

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

For a release-to-release diff, compare two manifests without the original
directories or their file contents:

```sh
suopack compare old-handoff.json new-handoff.json
suopack compare old-handoff.json new-handoff.json --json
```

The first manifest is the baseline. Added files exist only in the new
manifest; missing files exist only in the baseline. Changed files share a
path but have different size or SHA-256. Record order does not affect
comparison. This comparison audits the recorded inventories, not the current
contents of any directories.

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
| 0 | Scan completed, verification matched, or manifests matched |
| 1 | Verification or comparison found at least one difference |
| 2 | Invalid arguments, invalid manifest, or filesystem/scan error |

Verification and comparison report additions, missing files, and changes; an unchanged count includes
only matching records. JSON report output is suitable for scripts and CI.

MIT licensed.

## Keep the project in sync

This repository also contains an explicit `suocheck.json` rule set for
[SuoCheck](https://github.com/LittleSuo2026/SuoCheck). It checks that the
package, CLI, README and latest changelog version agree, and raises a
review item when a CLI change does not touch the related documentation.

From a SuoCheck checkout, run:

```sh
python -m suocheck --root /path/to/suopack --strict
```

The checker is optional for using SuoPack and does not run arbitrary code
or require an AI API.
