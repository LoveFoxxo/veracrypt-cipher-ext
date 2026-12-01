"""VeraCrypt backend adapter.

Decoupling seam
---------------
The Tkinter UI never talks to Win32/MFC (src/Mount, src/Format) or wxWidgets
(src/Main/Forms) code. It only talks to this adapter; the adapter talks to the
VeraCrypt *console* surface:

  * Windows : VeraCrypt.exe (/q /v /l /p /d /e /f /s ...) and
              "VeraCrypt Format.exe" (/create ...)
  * Unix    : veracrypt --text (-t) with --stdin so the password never
              appears on the command line.

All operations are pure functions that build a CommandSpec; a Runner executes
it. Tests inject a fake runner, so this module needs no real VeraCrypt.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Callable, List, Optional, Sequence

# Encryption/hash offered by this cipher-ext branch (ARIA-256 XTS + SM4).
ENCRYPTIONS = [
    "AES", "Serpent", "Twofish", "Camellia", "Kuznyechik", "SM4", "ARIA",
    "AES(Twofish)", "AES(Twofish(Serpent))", "Serpent(AES)",
    "Serpent(Twofish(AES))", "Twofish(Serpent)",
]
HASHES = ["SHA-512", "SHA-256", "Whirlpool", "BLAKE2s", "SM3", "Streebog"]
FILESYSTEMS_WIN = ["FAT", "exFAT", "NTFS", "ReFS", "None"]
FILESYSTEMS_UNIX = ["FAT", "exFAT", "NTFS", "ext2", "ext3", "ext4", "none"]

DEFAULT_TIMEOUT = 30          # probe / list / dismount
LONG_TIMEOUT = 24 * 3600      # mount with wrong-password retries, format


class BackendKind(Enum):
    WINDOWS = "windows"   # VeraCrypt.exe CLI
    TEXT = "text"         # veracrypt --text


@dataclass
class CommandSpec:
    argv: List[str]
    stdin_text: Optional[str] = None      # secret material goes here, not argv
    timeout: int = DEFAULT_TIMEOUT


@dataclass
class CommandResult:
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0


class BackendError(Exception):
    """Raised for any backend failure; message is safe to show the user."""

    def __init__(self, message: str, result: Optional[CommandResult] = None):
        super().__init__(message)
        self.result = result


@dataclass
class MountedVolume:
    slot: str          # slot number (unix) or drive letter (windows)
    path: str          # container / device path
    mount_point: str
    readonly: bool = False
    size_bytes: int = 0


Runner = Callable[[Sequence[str], Optional[str], int], CommandResult]


def default_runner(argv: Sequence[str], stdin_text: Optional[str],
                   timeout: int) -> CommandResult:
    """Real subprocess runner. Never lets a child outlive `timeout`."""
    try:
        proc = subprocess.run(
            list(argv),
            input=stdin_text,
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise BackendError(f"命令超时（{timeout}s）：{Path(argv[0]).name}") from exc
    except OSError as exc:
        raise BackendError(f"无法启动后端：{argv[0]}：{exc}") from exc
    return CommandResult(proc.returncode, proc.stdout or "", proc.stderr or "")


def _which(names: Sequence[str], extra_dirs: Sequence[Path] = ()) -> Optional[Path]:
    for d in extra_dirs:
        for n in names:
            p = d / n
            if p.is_file():
                return p
    for n in names:
        hit = shutil.which(n)
        if hit:
            return Path(hit)
    return None


def locate_binary(kind: BackendKind, explicit: Optional[str] = None) -> Path:
    if explicit:
        p = Path(explicit)
        if p.is_file():
            return p
        raise BackendError(f"找不到指定的后端程序：{explicit}")
    if kind is BackendKind.WINDOWS:
        dirs = []
        for env in ("ProgramFiles", "ProgramFiles(x86)"):
            if os.environ.get(env):
                dirs.append(Path(os.environ[env]) / "VeraCrypt")
        hit = _which(["VeraCrypt.exe"], dirs)
    else:
        hit = _which(["veracrypt"])
    if not hit:
        raise BackendError(
            "未找到 VeraCrypt 可执行文件，请在设置中指定其路径。")
    return hit


_LIST_RE = re.compile(r"^\s*(?P<slot>\d+)\s*[:：]\s+(?P<path>\S+)\s+(?P<mp>.+?)\s*$")


class Backend:
    """Stateless command builder + executor. One instance per process."""

    def __init__(self, kind: Optional[BackendKind] = None,
                 binary: Optional[str] = None,
                 runner: Runner = default_runner):
        self.kind = kind or (
            BackendKind.WINDOWS if sys.platform.startswith("win")
            else BackendKind.TEXT)
        self._explicit = binary
        self._binary: Optional[Path] = None
        self.runner = runner
        # Windows CLI cannot list mounts; remember what we mounted.
        self._state_file = (Path(tempfile.gettempdir())
                            / "veracrypt_tk_mounts.json")

    # -- lifecycle ---------------------------------------------------------

    @property
    def binary(self) -> Path:
        if self._binary is None:
            self._binary = locate_binary(self.kind, self._explicit)
        return self._binary

    def probe(self) -> str:
        """Health check used by the supervisor's wake-up path."""
        spec = CommandSpec([str(self.binary), "--version"] if self.kind
                           is BackendKind.TEXT
                           else [str(self.binary), "/q"])
        # VeraCrypt.exe /q alone just quits; rc==0 means the exe runs.
        res = self.runner(spec.argv, None, DEFAULT_TIMEOUT)
        if not res.ok and self.kind is BackendKind.TEXT:
            raise BackendError("后端自检失败：" +
                               (res.stderr.strip() or f"rc={res.returncode}"))
        return (res.stdout or res.stderr).strip() or "ok"

    # -- command builders (pure) ------------------------------------------

    def build_list(self) -> CommandSpec:
        if self.kind is BackendKind.WINDOWS:
            # /list is provided by this branch's Mount.c; older binaries
            # exit non-zero and list_volumes() falls back to the state file.
            return CommandSpec([str(self.binary), "/q", "/list"])
        return CommandSpec([str(self.binary), "-t", "--list",
                            "--non-interactive"])

    def build_mount(self, volume: str, password: str, *,
                    slot: Optional[str] = None, letter: Optional[str] = None,
                    pim: Optional[str] = None, readonly: bool = False,
                    keyfiles: Sequence[str] = (),
                    protect_hidden: bool = False) -> CommandSpec:
        if self.kind is BackendKind.WINDOWS:
            argv = [str(self.binary), "/q", "/s", "/v", volume]
            argv += ["/l", (letter or "A").upper().rstrip(":")]
            argv += ["/p", password]  # Win CLI has no stdin mode; keep /s
            if pim:
                argv += ["/pim", pim]
            for kf in keyfiles:
                argv += ["/k", kf]
            if readonly:
                argv += ["/m", "ro"]
            return CommandSpec(argv, None, LONG_TIMEOUT)
        argv = [str(self.binary), "-t", "--non-interactive", "--stdin",
                "--volume", volume]
        if slot:
            argv += ["--slot", str(slot)]
        if pim:
            argv += ["--pim", str(pim)]
        for kf in keyfiles:
            argv += ["--keyfile", kf]
        if readonly:
            argv += ["--mount-options", "readonly"]
        if protect_hidden:
            argv += ["--protect-hidden", "no"]
        return CommandSpec(argv, password + "\n", LONG_TIMEOUT)

    def build_dismount(self, target: Optional[str] = None,
                       force: bool = False) -> CommandSpec:
        """target: slot number / mount point (unix) or letter (windows);
        None means dismount all."""
        if self.kind is BackendKind.WINDOWS:
            argv = [str(self.binary), "/q", "/s", "/d"]
            if target:
                argv.append(target.upper().rstrip(":"))
            if force:
                argv.append("/f")
            return CommandSpec(argv)
        argv = [str(self.binary), "-t", "--non-interactive", "--dismount"]
        if target:
            argv.append(str(target))
        if force:
            argv.append("--force")
        return CommandSpec(argv)

    def build_create(self, path: str, size_bytes: int, password: str, *,
                     encryption: str = "AES", hash_: str = "SHA-512",
                     filesystem: str = "FAT", pim: Optional[str] = None,
                     quick: bool = False) -> CommandSpec:
        if self.kind is BackendKind.WINDOWS:
            fmt = self.binary.with_name("VeraCrypt Format.exe")
            argv = [str(fmt), "/create", path, "/size", str(size_bytes),
                    "/password", password, "/encryption", encryption,
                    "/hash", hash_, "/filesystem", filesystem, "/silent"]
            if pim:
                argv += ["/pim", pim]
            if quick:
                argv.append("/quick")
            return CommandSpec(argv, None, LONG_TIMEOUT)
        argv = [str(self.binary), "-t", "--non-interactive", "--stdin",
                "--create", path, "--size", str(size_bytes),
                "--encryption", encryption, "--hash", hash_,
                "--filesystem", filesystem.lower(),
                "--random-source", _dev_random()]
        if pim:
            argv += ["--pim", str(pim)]
        if quick:
            argv.append("--quick")
        return CommandSpec(argv, password + "\n", LONG_TIMEOUT)

    # -- executors ----------------------------------------------------------

    def _run(self, spec: CommandSpec, what: str) -> CommandResult:
        res = self.runner(spec.argv, spec.stdin_text, spec.timeout)
        if not res.ok:
            detail = (res.stderr or res.stdout).strip().splitlines()
            msg = detail[-1] if detail else f"退出码 {res.returncode}"
            raise BackendError(f"{what}失败：{msg}", res)
        return res

    def list_volumes(self) -> List[MountedVolume]:
        spec = self.build_list()
        if self.kind is BackendKind.WINDOWS:
            try:
                res = self.runner(spec.argv, None, spec.timeout)
                if res.ok:
                    return self._parse_windows_list(res.stdout)
            except BackendError:
                pass  # fall through to the state file
            return self._list_windows_fallback()
        res = self._run(spec, "列出卷")
        vols = []
        for line in res.stdout.splitlines():
            m = _LIST_RE.match(line)
            if m:
                vols.append(MountedVolume(m.group("slot"), m.group("path"),
                                          m.group("mp")))
        return vols

    @staticmethod
    def _parse_windows_list(text: str) -> List[MountedVolume]:
        """Parse /list output: <letter>:<TAB><path><TAB><letter>:<TAB>
        <size bytes><TAB><ea id>. Tolerates spaces inside paths and
        skips blank/error lines."""
        vols = []
        for line in text.splitlines():
            parts = line.rstrip("\r\n").split("\t")
            if len(parts) < 2 or not re.match(r"^[A-Za-z]:$", parts[0].strip()):
                continue
            letter = parts[0].strip()[0].upper()
            size = int(parts[3]) if len(parts) >= 4 and parts[3].isdigit() else 0
            vols.append(MountedVolume(letter, parts[1], letter,
                                      size_bytes=size))
        return vols

    def _list_windows_fallback(self) -> List[MountedVolume]:
        import json
        try:
            data = json.loads(self._state_file.read_text("utf-8"))
            return [MountedVolume(**v) for v in data if
                    (Path(f"{v['mount_point']}:\\").exists())]
        except Exception:
            return []

    def _remember_windows_mount(self, vol: MountedVolume) -> None:
        if self.kind is not BackendKind.WINDOWS:
            return
        import json
        vols = [v for v in self._list_windows_fallback()
                if v.mount_point != vol.mount_point]
        vols.append(vol)
        try:
            self._state_file.write_text(
                json.dumps([v.__dict__ for v in vols]), "utf-8")
        except OSError:
            pass

    def _forget_windows_mount(self, letter: str) -> None:
        if self.kind is not BackendKind.WINDOWS:
            return
        import json
        vols = [v for v in self._list_windows_fallback()
                if v.mount_point != letter.upper().rstrip(":")]
        try:
            self._state_file.write_text(
                json.dumps([v.__dict__ for v in vols]), "utf-8")
        except OSError:
            pass

    def mount(self, *args, **kwargs) -> None:
        spec = self.build_mount(*args, **kwargs)
        self._run(spec, "挂载")
        if self.kind is BackendKind.WINDOWS:
            self._remember_windows_mount(MountedVolume(
                slot=kwargs.get("letter") or "",
                path=args[0] if args else kwargs.get("volume", ""),
                mount_point=(kwargs.get("letter") or "").upper().rstrip(":")))

    def dismount(self, target: Optional[str] = None,
                 force: bool = False) -> None:
        self._run(self.build_dismount(target, force), "卸载")
        if self.kind is BackendKind.WINDOWS and target:
            self._forget_windows_mount(target)

    def create(self, *args, **kwargs) -> None:
        self._run(self.build_create(*args, **kwargs), "创建卷")


def _dev_random() -> str:
    # --random-source requires a real file on some builds; /dev/urandom is
    # accepted and avoids the interactive RNG prompt in text mode.
    return "/dev/urandom"
