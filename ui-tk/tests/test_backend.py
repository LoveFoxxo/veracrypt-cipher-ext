"""Backend adapter tests — no real VeraCrypt binary required."""

import unittest
from pathlib import Path

from veracrypt_tk.backend import (Backend, BackendError, BackendKind,
                                  CommandResult)


def fake_runner_factory(script):
    """script: list of (predicate_substr|None, CommandResult) consumed in
    order; records every call."""
    calls = []

    def runner(argv, stdin_text, timeout):
        calls.append((list(argv), stdin_text))
        for expect, res in script:
            if expect is None or any(expect in a for a in argv):
                return res
        return CommandResult(1, "", "unexpected argv")
    runner.calls = calls
    return runner


def make_backend(kind, runner):
    b = Backend(kind=kind, binary=None, runner=runner)
    b._binary = Path("C:/bin/veracrypt.exe" if kind is BackendKind.WINDOWS
                     else "/usr/bin/veracrypt")  # bypass locate()
    return b


class TextModeCommands(unittest.TestCase):
    def setUp(self):
        self.backend = make_backend(BackendKind.TEXT, fake_runner_factory(
            [(None, CommandResult(0, "", ""))]))

    def test_password_via_stdin_not_argv(self):
        spec = self.backend.build_mount("/data/v.hc", "s3cret")
        joined = " ".join(spec.argv)
        self.assertIn("--stdin", spec.argv)
        self.assertIn("--non-interactive", spec.argv)
        self.assertNotIn("s3cret", joined)
        self.assertEqual(spec.stdin_text, "s3cret\n")

    def test_mount_options(self):
        spec = self.backend.build_mount("/data/v.hc", "pw", slot="3",
                                        pim="1234", readonly=True,
                                        keyfiles=["/k1", "/k2"],
                                        protect_hidden=True)
        self.assertIn("--slot", spec.argv)
        self.assertIn("--pim", spec.argv)
        self.assertEqual(spec.argv.count("--keyfile"), 2)
        self.assertIn("readonly", spec.argv)
        self.assertIn("--protect-hidden", spec.argv)

    def test_create_sm4_sm3(self):
        spec = self.backend.build_create("/data/new.hc", 1048576, "pw",
                                         encryption="SM4", hash_="SM3",
                                         filesystem="ext4", quick=True)
        self.assertIn("--create", spec.argv)
        self.assertIn("SM4", spec.argv)
        self.assertIn("SM3", spec.argv)
        self.assertIn("--quick", spec.argv)

    def test_dismount_all_force(self):
        spec = self.backend.build_dismount(None, force=True)
        self.assertIn("--dismount", spec.argv)
        self.assertIn("--force", spec.argv)


class ListParsing(unittest.TestCase):
    OUT = "1: /data/a.hc /media/veracrypt1\n2: /dev/sdb /mnt/vc 2\n"

    def test_parse(self):
        runner = fake_runner_factory(
            [("--list", CommandResult(0, self.OUT, ""))])
        b = make_backend(BackendKind.TEXT, runner)
        vols = b.list_volumes()
        self.assertEqual(len(vols), 2)
        self.assertEqual(vols[0].slot, "1")
        self.assertEqual(vols[0].path, "/data/a.hc")
        self.assertEqual(vols[1].mount_point, "/mnt/vc 2")

    def test_error_raises_backend_error(self):
        runner = fake_runner_factory(
            [("--list", CommandResult(1, "", "device busy"))])
        b = make_backend(BackendKind.TEXT, runner)
        with self.assertRaises(BackendError) as ctx:
            b.list_volumes()
        self.assertIn("device busy", str(ctx.exception))


class WindowsCommands(unittest.TestCase):
    def setUp(self):
        self.backend = make_backend(BackendKind.WINDOWS, fake_runner_factory(
            [(None, CommandResult(0, "", ""))]))

    def test_mount_uses_exe_flags(self):
        spec = self.backend.build_mount("C:\\v.hc", "pw", letter="X",
                                        readonly=True)
        self.assertIn("/q", spec.argv)
        self.assertIn("/v", spec.argv)
        self.assertIn("/l", spec.argv)
        self.assertIn("X", spec.argv)
        self.assertIn("ro", spec.argv)

    def test_dismount_letter(self):
        spec = self.backend.build_dismount("x", force=True)
        self.assertIn("/d", spec.argv)
        self.assertIn("X", spec.argv)
        self.assertIn("/f", spec.argv)

    def test_list_uses_list_switch(self):
        spec = self.backend.build_list()
        self.assertIn("/list", spec.argv)
        self.assertIn("/q", spec.argv)

    def test_list_parses_tab_output_with_spaces(self):
        out = ("X:\tC:\\My Files\\a.hc\tX:\t1073741824\t5\r\n"
               "Z:\tD:\\b.hc\tZ:\t2048\t1\r\n")
        runner = fake_runner_factory(
            [("/list", CommandResult(0, out, ""))])
        b = make_backend(BackendKind.WINDOWS, runner)
        vols = b.list_volumes()
        self.assertEqual(len(vols), 2)
        self.assertEqual(vols[0].slot, "X")
        self.assertEqual(vols[0].path, "C:\\My Files\\a.hc")
        self.assertEqual(vols[0].size_bytes, 1073741824)
        self.assertEqual(vols[1].slot, "Z")

    def test_list_falls_back_on_old_binary(self):
        runner = fake_runner_factory(
            [("/list", CommandResult(1, "", "COMMAND_LINE_ERROR"))])
        b = make_backend(BackendKind.WINDOWS, runner)
        self.assertEqual(b.list_volumes(), [])  # state file absent -> []

    def test_list_skips_garbage_lines(self):
        self.assertEqual(self.backend._parse_windows_list(
            "\r\nERROR: something\r\nnot a volume line\r\n"), [])


if __name__ == "__main__":
    unittest.main()
