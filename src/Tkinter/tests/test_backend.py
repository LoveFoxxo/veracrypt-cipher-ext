import subprocess
import threading
import unittest
from unittest.mock import patch

from cipherext.backend import NativeBackend
from cipherext.common import CipherExtError


class FakeProcess:
    def __init__(self, args, **kwargs):
        self.args = args
        self.kwargs = kwargs
        self.inputs = []
        self.returncode = 0
        self.stdout_data = b""
        self.stderr_data = b""
        self.terminated = False

    def communicate(self, input=None, timeout=None):
        if input is not None:
            self.inputs.append(bytes(input))
        return self.stdout_data, self.stderr_data

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = -15

    def kill(self):
        self.returncode = -9


class BackendTests(unittest.TestCase):
    @patch("cipherext.backend.Path.is_file", return_value=True)
    @patch("cipherext.backend.subprocess.Popen")
    def test_password_is_stdin_not_argv_and_buffer_is_erased(self, popen, _):
        process = FakeProcess(["core"])
        process.stdout_data = b"mounted"
        popen.return_value = process
        backend = NativeBackend(executable="core")
        backend.mount_supported = True
        self.assertEqual(backend.mount("volume.hc", "/mnt/test", b"never-in-arguments", 7), "mounted")
        arguments = popen.call_args.args[0]
        self.assertNotIn("never-in-arguments", arguments)
        self.assertIn("--stdin", arguments)
        self.assertEqual(process.inputs, [b"never-in-arguments\n"])
        self.assertIs(popen.call_args.kwargs["stdin"], subprocess.PIPE)
        self.assertFalse(popen.call_args.kwargs["shell"])

    @patch("cipherext.backend.platform.system", return_value="Windows")
    @patch("cipherext.backend.Path.is_file", return_value=True)
    @patch("cipherext.backend.subprocess.Popen")
    def test_self_test_requires_machine_success(self, popen, _, __):
        process = FakeProcess(["core"])
        process.stdout_data = b'{"passed":true,"tests":["ARIA"]}'
        popen.return_value = process
        self.assertTrue(NativeBackend().algorithms_self_test()["passed"])
        self.assertEqual(popen.call_args.args[0][1:], ["--self-test"])

    @patch("cipherext.backend.platform.system", return_value="Linux")
    @patch("cipherext.backend.Path.is_file", return_value=True)
    @patch("cipherext.backend.subprocess.Popen")
    def test_unix_self_test_uses_headless_core(self, popen, _, __):
        process = FakeProcess(["core"])
        process.stdout_data = b"All tests passed"
        popen.return_value = process
        result = NativeBackend(executable="core").algorithms_self_test()
        self.assertTrue(result["passed"])
        self.assertEqual(result["output"], "All tests passed")
        self.assertEqual(popen.call_args.args[0][1:], ["--text", "--non-interactive", "--test"])

    @patch("cipherext.backend.platform.system", return_value="Windows")
    @patch("cipherext.backend.Path.is_file", return_value=True)
    @patch("cipherext.backend.subprocess.Popen")
    def test_self_test_rejects_false_and_malformed_json(self, popen, _, __):
        process = FakeProcess(["core"])
        popen.return_value = process
        for output in (b'{"passed":false}', b"not-json", b'{"passed":1}'):
            process.stdout_data = output
            with self.subTest(output=output), self.assertRaises(CipherExtError):
                NativeBackend().algorithms_self_test()

    @patch("cipherext.backend.Path.is_file", return_value=True)
    @patch("cipherext.backend.subprocess.Popen")
    def test_native_cancellation_terminates_process(self, popen, _):
        process = FakeProcess(["core"])
        popen.return_value = process
        cancelled = threading.Event()
        cancelled.set()
        with self.assertRaises(CipherExtError):
            NativeBackend(executable="core")._run(["--test"], cancel=cancelled)
        self.assertTrue(process.terminated)

    def test_windows_mount_is_explicitly_unavailable(self):
        backend = NativeBackend()
        backend.mount_supported = False
        with self.assertRaises(CipherExtError):
            backend.mount("a", "b", b"c")

    def test_missing_native_core_fails_before_launch(self):
        backend = NativeBackend(executable="definitely-not-a-real-core")
        backend.mount_supported = True
        with self.assertRaises(CipherExtError):
            backend.list_volumes()


if __name__ == "__main__":
    unittest.main()
