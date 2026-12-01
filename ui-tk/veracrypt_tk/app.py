"""VeraCrypt Tkinter UI.

Fully decoupled from the native MFC (Windows) and wxWidgets (Linux)
front-ends: every button here goes through BackendSupervisor -> Backend ->
VeraCrypt console CLI. Nothing imports or links C++ UI code.

Threading model: Tk owns the main thread; the supervisor owns one worker
thread. They exchange messages only through `supervisor.events`, drained by
`root.after(...)` — no Tk calls from worker threads, ever.
"""

from __future__ import annotations

import json
import queue
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Optional

from .backend import (Backend, BackendError, ENCRYPTIONS, FILESYSTEMS_UNIX,
                      FILESYSTEMS_WIN, HASHES, MountedVolume)
from .supervisor import BackendSupervisor, Event, SingleInstanceLock, State

CONFIG_PATH = Path.home() / ".veracrypt_tk.json"
POLL_MS = 80
REFRESH_MS = 15_000

STATE_TEXT = {State.DOWN: "后端未就绪", State.WAKING: "正在唤醒后端…",
              State.READY: "就绪", State.BUSY: "执行中…"}


def _load_config() -> dict:
    try:
        return json.loads(CONFIG_PATH.read_text("utf-8"))
    except Exception:
        return {}


def _save_config(cfg: dict) -> None:
    try:
        CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=1),
                               "utf-8")
    except OSError:
        pass


class MountDialog(simpledialog.Dialog):
    def __init__(self, parent, windows: bool):
        self.windows = windows
        self.result: Optional[dict] = None
        super().__init__(parent, "挂载卷")

    def body(self, master):
        self.volume = tk.StringVar()
        self.password = tk.StringVar()
        self.pim = tk.StringVar()
        self.letter = tk.StringVar()
        self.readonly = tk.BooleanVar()
        rows = [("卷文件/设备", None)]
        for r, (label, _) in enumerate(rows):
            tk.Label(master, text=label).grid(row=r, column=0, sticky="e")
            e = ttk.Entry(master, textvariable=self.volume, width=42)
            e.grid(row=r, column=1, sticky="we")
            ttk.Button(master, text="浏览…", command=self._browse).grid(
                row=r, column=2)
        tk.Label(master, text="密码").grid(row=1, column=0, sticky="e")
        ttk.Entry(master, textvariable=self.password, show="*",
                  width=42).grid(row=1, column=1, sticky="we")
        tk.Label(master, text="PIM（可选）").grid(row=2, column=0, sticky="e")
        ttk.Entry(master, textvariable=self.pim, width=12).grid(
            row=2, column=1, sticky="w")
        label = "盘符（如 X）" if self.windows else "插槽号（可选）"
        tk.Label(master, text=label).grid(row=3, column=0, sticky="e")
        ttk.Entry(master, textvariable=self.letter, width=8).grid(
            row=3, column=1, sticky="w")
        ttk.Checkbutton(master, text="只读挂载",
                        variable=self.readonly).grid(row=4, column=1,
                                                     sticky="w")
        return master

    def _browse(self):
        p = filedialog.askopenfilename(parent=self, title="选择卷文件")
        if p:
            self.volume.set(p)

    def validate(self):
        if not self.volume.get().strip():
            messagebox.showwarning("挂载", "请填写卷路径", parent=self)
            return False
        return True

    def apply(self):
        self.result = {
            "volume": self.volume.get().strip(),
            "password": self.password.get(),
            "pim": self.pim.get().strip() or None,
            "letter": self.letter.get().strip() or None,
            "slot": None if self.windows else self.letter.get().strip() or None,
            "readonly": self.readonly.get(),
        }
        self.password.set("")  # drop the reference early


class CreateDialog(simpledialog.Dialog):
    def __init__(self, parent, windows: bool):
        self.windows = windows
        self.result: Optional[dict] = None
        super().__init__(parent, "创建新卷")

    def body(self, master):
        self.path = tk.StringVar()
        self.size_mb = tk.StringVar(value="256")
        self.password = tk.StringVar()
        self.enc = tk.StringVar(value="AES")
        self.hash_ = tk.StringVar(value="SHA-512")
        self.fs = tk.StringVar(value="FAT")
        self.quick = tk.BooleanVar(value=False)
        fss = FILESYSTEMS_WIN if self.windows else FILESYSTEMS_UNIX
        spec = [("保存到文件", "entry_path"), ("大小 (MB)", "entry_size"),
                ("密码", "entry_pwd"), ("加密算法", ENCRYPTIONS),
                ("哈希算法", HASHES), ("文件系统", list(fss))]
        for r, (label, kind) in enumerate(spec):
            tk.Label(master, text=label).grid(row=r, column=0, sticky="e")
            if kind == "entry_path":
                ttk.Entry(master, textvariable=self.path, width=40).grid(
                    row=r, column=1, sticky="we")
                ttk.Button(master, text="…", command=self._browse).grid(
                    row=r, column=2)
            elif kind == "entry_size":
                ttk.Entry(master, textvariable=self.size_mb, width=10).grid(
                    row=r, column=1, sticky="w")
            elif kind == "entry_pwd":
                ttk.Entry(master, textvariable=self.password, show="*",
                          width=40).grid(row=r, column=1, sticky="we")
            else:
                var = self.enc if kind is ENCRYPTIONS else (
                    self.hash_ if kind is HASHES else self.fs)
                ttk.Combobox(master, textvariable=var, values=kind,
                             state="readonly", width=22).grid(
                    row=r, column=1, sticky="w")
        ttk.Checkbutton(master, text="快速格式化",
                        variable=self.quick).grid(row=6, column=1, sticky="w")
        return master

    def _browse(self):
        p = filedialog.asksaveasfilename(parent=self, title="卷文件位置")
        if p:
            self.path.set(p)

    def validate(self):
        try:
            size = int(self.size_mb.get())
            assert size >= 1
        except (ValueError, AssertionError):
            messagebox.showwarning("创建卷", "大小必须是正整数 (MB)", parent=self)
            return False
        if not self.path.get().strip() or len(self.password.get()) < 1:
            messagebox.showwarning("创建卷", "请填写路径和密码", parent=self)
            return False
        return True

    def apply(self):
        self.result = {
            "path": self.path.get().strip(),
            "size_bytes": int(self.size_mb.get()) * 1024 * 1024,
            "password": self.password.get(),
            "encryption": self.enc.get(),
            "hash_": self.hash_.get(),
            "filesystem": self.fs.get(),
            "quick": self.quick.get(),
        }
        self.password.set("")


class App:
    def __init__(self, root: tk.Tk, supervisor: BackendSupervisor,
                 lock: SingleInstanceLock):
        self.root = root
        self.sup = supervisor
        self.lock = lock
        self.windows = supervisor.backend.kind.value == "windows"
        self.volumes: list[MountedVolume] = []
        self._jobs: dict[str, str] = {}   # job_id -> human description

        root.title("VeraCrypt — Tkinter UI")
        root.minsize(640, 420)
        self._build_widgets()
        root.protocol("WM_DELETE_WINDOW", self._on_close)

        self.sup.start()
        self._log("正在唤醒后端…")
        self.root.after(POLL_MS, self._pump_events)
        self.root.after(1500, self._auto_refresh)

    # -- widgets ------------------------------------------------------------

    def _build_widgets(self):
        bar = ttk.Frame(self.root)
        bar.pack(side="top", fill="x", padx=6, pady=4)
        for text, cmd in [("挂载…", self._mount), ("卸载", self._dismount),
                          ("全部卸载", self._dismount_all),
                          ("创建新卷…", self._create),
                          ("刷新", self._refresh),
                          ("设置…", self._settings)]:
            ttk.Button(bar, text=text, command=cmd).pack(side="left", padx=2)

        cols = ("slot", "path", "mount")
        self.tree = ttk.Treeview(self.root, columns=cols, show="headings",
                                 height=10)
        for c, t, w in [("slot", "插槽/盘符", 90), ("path", "卷路径", 300),
                        ("mount", "挂载点", 220)]:
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w")
        self.tree.pack(side="top", fill="both", expand=True, padx=6)

        self.logw = tk.Text(self.root, height=7, state="disabled", wrap="word")
        self.logw.pack(side="top", fill="x", padx=6, pady=(4, 2))

        self.status = ttk.Label(self.root, text="启动中…", anchor="w")
        self.status.pack(side="bottom", fill="x")

    # -- event pump (the deep-coupling point) --------------------------------

    def _pump_events(self):
        try:
            while True:
                ev: Event = self.sup.events.get_nowait()
                self._handle_event(ev)
        except queue.Empty:
            pass
        if self.root.winfo_exists():
            self.root.after(POLL_MS, self._pump_events)

    def _handle_event(self, ev: Event):
        if ev.kind == "state":
            self.status.config(
                text=f"状态：{STATE_TEXT.get(ev.state, ev.state)}")
            if ev.state is State.READY:
                self._refresh()
        elif ev.kind == "log":
            self._log(str(ev.payload))
        elif ev.kind == "result":
            desc = self._jobs.pop(ev.job_id, ev.job_id or "")
            if isinstance(ev.payload, BackendError):
                self._log(f"[失败] {desc}：{ev.payload}")
                messagebox.showerror("操作失败", f"{desc}\n{ev.payload}")
            else:
                if desc:
                    self._log(f"[完成] {desc}")
                if isinstance(ev.payload, list):  # list_volumes result
                    self._update_tree(ev.payload)
                else:
                    self._refresh()

    def _update_tree(self, vols):
        self.volumes = vols
        self.tree.delete(*self.tree.get_children())
        for v in vols:
            self.tree.insert("", "end", values=(v.slot, v.path,
                                                v.mount_point))

    # -- actions ---------------------------------------------------------------

    def _submit(self, desc: str, op):
        jid = self.sup.submit(op, desc, _wake_first=True)
        self._jobs[jid] = desc

    def _refresh(self):
        self._submit("刷新卷列表", lambda b: b.list_volumes())

    def _auto_refresh(self):
        if self.sup.state is State.READY:
            self._refresh()
        if self.root.winfo_exists():
            self.root.after(REFRESH_MS, self._auto_refresh)

    def _mount(self):
        dlg = MountDialog(self.root, self.windows)
        if not dlg.result:
            return
        r = dlg.result
        self._submit(f"挂载 {r['volume']}",
                     lambda b: b.mount(r["volume"], r.pop("password"), **{
                         k: v for k, v in r.items() if k != "volume"}))

    def _selected_slot(self) -> Optional[str]:
        sel = self.tree.selection()
        if not sel:
            return None
        return str(self.tree.item(sel[0], "values")[0])

    def _dismount(self):
        slot = self._selected_slot()
        if slot is None:
            messagebox.showinfo("卸载", "请先选中一个卷")
            return
        self._submit(f"卸载 {slot}", lambda b: b.dismount(slot))

    def _dismount_all(self):
        if messagebox.askyesno("全部卸载", "确定卸载所有卷？"):
            self._submit("全部卸载", lambda b: b.dismount(None, force=True))

    def _create(self):
        dlg = CreateDialog(self.root, self.windows)
        if not dlg.result:
            return
        r = dlg.result
        self._submit(f"创建卷 {r['path']}",
                     lambda b: b.create(**r))

    def _settings(self):
        cfg = _load_config()
        cur = cfg.get("backend_path") or str(self.sup.backend._explicit or "")
        p = simpledialog.askstring("设置", "VeraCrypt 可执行文件路径：",
                                   initialvalue=cur, parent=self.root)
        if p is not None:
            cfg["backend_path"] = p.strip() or None
            _save_config(cfg)
            self.sup.backend._explicit = cfg["backend_path"]
            self.sup.backend._binary = None   # force re-locate + re-wake
            self.sup._suspect = True
            self._log("后端路径已更新，将重新自检。")
            self._refresh()

    # -- misc -------------------------------------------------------------------

    def _log(self, msg: str):
        self.logw.config(state="normal")
        self.logw.insert("end", msg + "\n")
        self.logw.see("end")
        self.logw.config(state="disabled")

    def _on_close(self):
        if messagebox.askyesno("退出", "退出前是否卸载所有卷？",
                               default="no"):
            try:
                self.sup.backend.dismount(None, force=True)
            except Exception:
                pass
        self.sup.stop()
        self.lock.release()
        self.root.destroy()


def main(argv: Optional[list] = None) -> int:
    cfg = _load_config()
    lock = SingleInstanceLock()
    root = tk.Tk()
    if not lock.acquire():
        messagebox.showerror("VeraCrypt", "已有另一个界面实例在运行。")
        root.destroy()
        return 2
    backend = Backend(binary=cfg.get("backend_path"))  # locate() is lazy
    sup = BackendSupervisor(backend)
    App(root, sup, lock)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
