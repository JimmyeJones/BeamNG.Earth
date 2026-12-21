"""tools/build_native.py installs the module from where cargo put it: CARGO_TARGET_DIR when set (a short one on Windows,
where the crate's own target path is too long), else the crate's target folder. With it set, the build compiled into
D:\\ct\\rail and then failed copying native/earthfast/target/release/earthfast.dll (2026-12-20)."""
import importlib.util
import os
import sys
import unittest
from unittest import mock

TOOLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools")
spec = importlib.util.spec_from_file_location("build_native", os.path.join(TOOLS, "build_native.py"))
bn = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bn)


class TargetDirTest(unittest.TestCase):
    def test_default_is_the_crate_target(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CARGO_TARGET_DIR", None)
            self.assertEqual(bn.target_dir(), os.path.join(bn.CRATE, "target"))

    def test_cargo_target_dir_absolute(self):
        d = os.path.abspath(os.path.join(os.sep, "ct", "rail"))
        with mock.patch.dict(os.environ, {"CARGO_TARGET_DIR": d}):
            self.assertEqual(bn.target_dir(), d)

    def test_cargo_target_dir_relative_to_the_crate(self):
        with mock.patch.dict(os.environ, {"CARGO_TARGET_DIR": "build-out"}):
            self.assertEqual(bn.target_dir(), os.path.join(bn.CRATE, "build-out"))

    def test_the_release_install_reads_it(self):
        d = os.path.abspath(os.path.join(os.sep, "ct", "rail"))
        got = []
        with mock.patch.dict(os.environ, {"CARGO_TARGET_DIR": d}), \
                mock.patch.object(bn.subprocess, "run"), mock.patch.object(bn, "install", lambda s, t: got.append(s)), \
                mock.patch.object(bn.sys, "argv", ["build_native.py"]), mock.patch.object(bn.os.path, "exists",
                                                                                         lambda p: False), \
                mock.patch.object(bn.shutil, "which", lambda n: "x"), mock.patch.object(bn, "_zig_on_path"):
            bn.main()
        self.assertTrue(got and got[0].startswith(d), got)


if __name__ == "__main__":
    unittest.main()
