from __future__ import annotations

import json
import os
import platform
import subprocess
import time
from pathlib import Path

from .common import CipherExtError


class NativeBackend:
    """The sole native-core adapter used by the Tk UI.

    Passwords use only the native CLI's --stdin protocol. They never appear in
    argv, environment variables, operation records, or native-core arguments.
    Every process is bounded by a timeout and can be cancelled by the UI.
    """

    def __init__(self, executable: str | None = None, self_test: str | None = None, timeout: int = 120):
        root = Path(__file__).resolve().parents[2]
        self.executable = Path(executable or os.environ.get("CIPHEREXT_CORE", root / "Main" / "cipherext-core"))
        self.self_test = Path(self_test or os.environ.get("CIPHEREXT_SELF_TEST", root / "CoreBridge" / "x64" / "Release" / "CipherCore.exe"))
        self.timeout = timeout
        self.mount_supported = os.name != "nt"

    def _run(
        self,
        arguments: list[str],
        *,
        secret: bytes | None = None,
        timeout: int | None = None,
        executable: Path | None = None,
        cancel=None,
    ) -> subprocess.CompletedProcess:
        program = executable or self.executable
        if not program.is_file():
            raise CipherExtError(f"Native core not found: {program}")
        if any("\x00" in argument for argument in arguments):
            raise CipherExtError("Native core argument contains a NUL byte")

        startup = None
        creationflags = 0
        if os.name == "nt":
            startup = subprocess.STARTUPINFO()
            startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            creationflags = subprocess.CREATE_NO_WINDOW

        # A mutable copy lets us erase the stdin secret immediately after use.
        secret_buffer = bytearray(secret) if secret is not None else None
        process = None
        try:
            process = subprocess.Popen(
                [str(program), *arguments],
                stdin=subprocess.PIPE if secret_buffer is not None else subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
                startupinfo=startup,
                creationflags=creationflags,
            )
            deadline = time.monotonic() + (timeout or self.timeout)
            pending_input = secret_buffer
            while True:
                if cancel is not None and cancel.is_set():
                    process.terminate()
                    try:
                        process.communicate(timeout=2)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.communicate()
                    raise CipherExtError("Native core operation cancelled")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    process.kill()
                    process.communicate()
                    raise CipherExtError("Native core operation timed out")
                try:
                    current_input = pending_input
                    pending_input = None
                    stdout, stderr = process.communicate(
                        input=current_input,
                        timeout=min(remaining, 0.2) if cancel is not None else remaining,
                    )
                    break
                except subprocess.TimeoutExpired:
                    continue
            return subprocess.CompletedProcess(process.args, process.returncode, stdout, stderr)
        finally:
            if process is not None and process.poll() is None:
                process.kill()
                process.communicate()
            if secret_buffer is not None:
                for index in range(len(secret_buffer)):
                    secret_buffer[index] = 0

    @staticmethod
    def _decode(result: subprocess.CompletedProcess) -> str:
        text = (result.stdout + result.stderr).decode("utf-8", "replace").strip()
        if result.returncode:
            raise CipherExtError(f"Native core exited with {result.returncode}: {text[-3000:]}")
        return text

    def algorithms_self_test(self, cancel=None) -> dict:
        if platform.system() != "Windows":
            text = self._decode(self._run(["--text", "--non-interactive", "--test"], timeout=90, cancel=cancel))
            return {"passed": True, "suite": "native core --text --test", "output": text}
        result = self._run(["--self-test"], executable=self.self_test, timeout=90, cancel=cancel)
        text = self._decode(result)
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as error:
            raise CipherExtError("Native self-test returned malformed status") from error
        if not isinstance(parsed, dict) or parsed.get("passed") is not True:
            raise CipherExtError("Native algorithm self-test failed")
        return parsed

    def list_volumes(self, cancel=None) -> str:
        if not self.mount_supported:
            return "Windows 卷挂载需要单独的驱动服务桥；当前版本仅启用原生算法自检。"
        return self._decode(self._run(["--text", "--non-interactive", "--list"], cancel=cancel))

    def mount(self, volume: str, mount_point: str, password: bytes, pim: int = 0, read_only: bool = True, cancel=None) -> str:
        if not self.mount_supported:
            raise CipherExtError("This platform does not yet expose the native mount service")
        if not volume or not mount_point or not password or pim < 0:
            raise CipherExtError("Volume, mount point and password are required; PIM must be non-negative")
        args = ["--text", "--non-interactive", "--stdin", "--pim", str(pim)]
        if read_only:
            args += ["--mount-options", "readonly"]
        args += [volume, mount_point]
        return self._decode(self._run(args, secret=password + b"\n", cancel=cancel))

    def dismount(self, volume: str, cancel=None) -> str:
        if not self.mount_supported:
            raise CipherExtError("This platform does not yet expose the native mount service")
        if not volume:
            raise CipherExtError("Volume path is required")
        return self._decode(self._run(["--text", "--non-interactive", "-d", volume], cancel=cancel))

    def capabilities(self) -> dict:
        return {
            "platform": platform.system(),
            "mount": self.mount_supported,
            "core_path": str(self.executable),
            "core_present": self.executable.is_file(),
            "self_test_path": str(self.self_test),
            "self_test_present": self.self_test.is_file(),
        }
