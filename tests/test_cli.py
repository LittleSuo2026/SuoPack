from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import shutil
import sys
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]
MANIFEST = "suopack-manifest.json"


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        self.root = self.directory / "artifact"
        self.root.mkdir()
        (self.root / "nested").mkdir()
        (self.root / "nested" / "a.txt").write_bytes(b"hello")
        (self.root / "z.bin").write_bytes(bytes([0, 255]))
        self.env = dict(os.environ, PYTHONPATH=str(PROJECT / "src"))

    def cli(self, *args: object) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "suopack", *map(str, args)],
            cwd=self.directory, env=self.env, capture_output=True, text=True,
            timeout=10,
        )

    def scan(self, *args: object) -> subprocess.CompletedProcess[str]:
        result = self.cli("scan", self.root, *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def test_scan_order_hash_and_repeatability(self):
        self.scan()
        manifest = self.root / MANIFEST
        baseline = manifest.read_bytes()
        obj = json.loads(baseline)
        self.assertEqual(obj["format"], "suopack-manifest")
        self.assertEqual([r["path"] for r in obj["files"]], ["nested/a.txt", "z.bin"])
        self.assertEqual(obj["files"][0]["size"], 5)
        self.assertEqual(obj["files"][0]["sha256"], hashlib.sha256(b"hello").hexdigest())
        self.scan()
        self.assertEqual(baseline, manifest.read_bytes())

    def test_identical_copies_produce_same_manifest(self):
        out = self.directory / "x.json"
        self.scan("-o", out)
        self.root.rename(self.directory / "other")
        out2 = self.directory / "y.json"
        result = self.cli("scan", self.directory / "other", "-o", out2)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(out.read_bytes(), out2.read_bytes())

    def test_verify_matches_default_manifest(self):
        self.scan()
        result = self.cli("verify", self.root, "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {
            "ok": True, "added": [], "missing": [], "changed": [], "unchanged": 2,
        })

    def test_verify_classifies_added_missing_changed(self):
        self.scan()
        (self.root / "nested" / "a.txt").write_bytes(b"world")  # same size; changed hash
        (self.root / "z.bin").unlink()
        (self.root / "extra.txt").write_bytes(b"new")
        result = self.cli("verify", self.root, "--json")
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertFalse(report["ok"])
        self.assertEqual(report["added"][0]["path"], "extra.txt")
        self.assertEqual(report["missing"][0]["path"], "z.bin")
        self.assertEqual(report["changed"][0]["path"], "nested/a.txt")
        self.assertEqual(report["changed"][0]["expected"]["size"], report["changed"][0]["actual"]["size"])
        self.assertEqual(report["unchanged"], 0)

    def test_custom_manifest_and_relative_path(self):
        out = self.directory / "handoff.json"
        result = self.cli("create", self.root, "-o", out.name)
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.cli("verify", self.root, "-m", out.name)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("2 unchanged", result.stdout)

    def test_vcs_and_cache_components_excluded(self):
        for name in (".git", ".hg", ".svn", "__pycache__"):
            path = self.root / "nested" / name
            path.mkdir()
            (path / "ignored").write_bytes(b"ignored")
        self.scan()
        obj = json.loads((self.root / MANIFEST).read_text())
        self.assertEqual([r["path"] for r in obj["files"]], ["nested/a.txt", "z.bin"])

    def test_symbolic_links_never_followed(self):
        outsider = self.directory / "outside"
        outsider.mkdir()
        (outsider / "secret").write_bytes(b"not part of root")
        try:
            (self.root / "link.txt").symlink_to(outsider / "secret")
            (self.root / "linkdir").symlink_to(outsider, target_is_directory=True)
        except OSError:
            self.skipTest("symlink not supported")
        self.scan()
        self.assertEqual([r["path"] for r in json.loads((self.root / MANIFEST).read_text())["files"]], ["nested/a.txt", "z.bin"])
        result = self.cli("scan", self.root / "linkdir")
        self.assertEqual(result.returncode, 2, result.stdout)
        result = self.cli("scan", self.root, "-o", self.root / "link.txt")
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertEqual((outsider / "secret").read_bytes(), b"not part of root")

    def test_symlink_replacement_reported_missing(self):
        self.scan()
        path = self.root / "z.bin"
        path.unlink()
        try:
            path.symlink_to(self.directory / "no-such-file")
        except OSError:
            self.skipTest("symlink not supported")
        result = self.cli("verify", self.root, "--json")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(json.loads(result.stdout)["missing"][0]["path"], "z.bin")

    def test_manifest_escape_and_invalid_records_rejected(self):
        self.scan()
        manifest = self.root / MANIFEST
        baseline = json.loads(manifest.read_text())
        for invalid in ("../private", "/absolute", "C:/private", "a/../b", "a\\b", "a//b", "."):
            with self.subTest(path=invalid):
                obj = json.loads(json.dumps(baseline))
                obj["files"][0]["path"] = invalid
                manifest.write_text(json.dumps(obj))
                result = self.cli("verify", self.root, "--json")
                self.assertEqual(result.returncode, 2)
                self.assertIn("path", result.stderr)
        for invalid in (True, -1, "5"):
            obj = json.loads(json.dumps(baseline))
            obj["files"][0]["size"] = invalid
            manifest.write_text(json.dumps(obj))
            self.assertEqual(self.cli("verify", self.root).returncode, 2)

    def test_duplicate_json_and_manifest_paths_rejected(self):
        manifest = self.root / MANIFEST
        manifest.write_text('{"format":"suopack-manifest","format":"suopack-manifest","version":1,"algorithm":"sha256","files":[]}')
        self.assertEqual(self.cli("verify", self.root).returncode, 2)
        self.scan()
        obj = json.loads(manifest.read_text())
        obj["files"].append(obj["files"][0])
        manifest.write_text(json.dumps(obj))
        result = self.cli("verify", self.root)
        self.assertEqual(result.returncode, 2)
        self.assertIn("duplicate manifest path", result.stderr)

    def test_special_file_error_not_a_hang(self):
        if not hasattr(os, "mkfifo"):
            self.skipTest("FIFO not supported")
        os.mkfifo(self.root / "pipe")
        result = self.cli("scan", self.root)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertFalse((self.root / MANIFEST).exists())

    def test_empty_tree_and_missing_manifest(self):
        (self.root / "nested" / "a.txt").unlink()
        (self.root / "z.bin").unlink()
        self.assertEqual(self.cli("verify", self.root).returncode, 2)
        self.scan()
        self.assertEqual(self.cli("verify", self.root).returncode, 0)

    def test_compare_offline_classifies_changes_and_direction(self):
        old = self.directory / "old.json"
        new = self.directory / "new.json"
        self.scan("-o", old)
        (self.root / "nested" / "a.txt").write_bytes(b"world")
        (self.root / "z.bin").unlink()
        (self.root / "extra").write_bytes(b"new")
        self.scan("-o", new)
        shutil.rmtree(self.root)  # original directory no longer available
        result = self.cli("compare", old, new, "--json")
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertFalse(report["ok"])
        self.assertEqual([r["path"] for r in report["added"]], ["extra"])
        self.assertEqual([r["path"] for r in report["missing"]], ["z.bin"])
        self.assertEqual([r["path"] for r in report["changed"]], ["nested/a.txt"])
        self.assertEqual(report["unchanged"], 0)
        reversed_result = self.cli("compare", new, old, "--json")
        self.assertEqual(reversed_result.returncode, 1)
        reverse = json.loads(reversed_result.stdout)
        self.assertEqual(reverse["added"], report["missing"])
        self.assertEqual(reverse["missing"], report["added"])
        self.assertEqual(reverse["changed"][0]["expected"], report["changed"][0]["actual"])
        text_result = self.cli("compare", old, new)
        self.assertEqual(text_result.returncode, 1)
        self.assertIn("ADDED   extra", text_result.stdout)
        self.assertIn("MISSING z.bin", text_result.stdout)
        self.assertIn("CHANGED nested/a.txt", text_result.stdout)

    def test_compare_same_data_independent_order(self):
        old = self.directory / "old.json"
        new = self.directory / "new.json"
        self.scan("-o", old)
        obj = json.loads(old.read_text())
        obj["files"].reverse()
        new.write_text(json.dumps(obj))
        result = self.cli("compare", old, new, "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {
            "ok": True, "added": [], "missing": [], "changed": [], "unchanged": 2,
        })

    def test_compare_invalid_manifest_is_error_not_difference(self):
        old = self.directory / "old.json"
        bad = self.directory / "bad.json"
        self.scan("-o", old)
        obj = json.loads(old.read_text())
        obj["files"][0]["path"] = "../escape"
        bad.write_text(json.dumps(obj))
        for pair in ((old, bad), (bad, old)):
            result = self.cli("compare", *pair, "--json")
            self.assertEqual(result.returncode, 2)
            self.assertIn("path", result.stderr)
            self.assertEqual(result.stdout, "")

    def test_version_and_help(self):
        self.assertEqual(self.cli("--version").stdout.strip(), "suopack 0.2.0")
        self.assertEqual(self.cli("--help").returncode, 0)

if __name__ == "__main__":
    unittest.main()
