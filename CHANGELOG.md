# Changelog

## [0.2.0]

- Compare two manifests offline with `compare OLD_MANIFEST NEW_MANIFEST [--json]`, without accessing the original directories.
- Reuse verification's deterministic added/missing/changed report and exit codes; reject invalid manifests as errors.
- Test directional comparison, order-independent matching, and unsafe manifest rejection.

## [0.1.0]

- Create a deterministic SHA-256 manifest with relative paths and byte sizes.
- Verify content and report additions, missing files, and changed files as text or JSON.
- Skip symlinks, VCS metadata and the manifest itself; reject invalid and unsafe manifest paths.
