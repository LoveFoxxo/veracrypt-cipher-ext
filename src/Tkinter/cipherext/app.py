from __future__ import annotations

import json
import queue
import threading
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .backend import NativeBackend
from .common import CipherExtError, sha256_file
from .pack import pack, unpack
from .sign import keygen, sign_file, verify_file
from .vault import decrypt_file, encrypt_file, KdfPolicy

BG = "#101820"
PANEL = "#18242e"
ACCENT = "#48d6b5"
TEXT = "#edf5f3"
MUTED = "#a8b9bc"


def human(value) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True)


class Runner:
    def __init__(self, app):
        self.app = app
        self.events = queue.Queue()
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="cipherext-operation")
        self.cancel_event = threading.Event()
        self.busy = False

    def submit(self, title, function, success=None, secret=False):
        if self.busy:
            messagebox.showinfo("任务正在运行", "请等待当前任务完成，或先取消任务。", parent=self.app)
            return
        self.busy = True
        self.cancel_event.clear()
        self.app.set_busy(True, title)
        self.app.record(f"开始：{title}\n")

        def work():
            try:
                result = function(self.cancel_event, self.progress)
                self.events.put(("done", title, result, success))
            except BaseException as error:
                self.events.put(("error", title, error, None))

        self.pool.submit(work)

    def progress(self, done, total):
        self.events.put(("progress", done, total, None))

    def poll(self):
        try:
            while True:
                kind, first, second, callback = self.events.get_nowait()
                if kind == "progress":
                    self.app.progress["value"] = 100 * first / second if second else 0
                    self.app.status["text"] = f"已处理 {first:,} / {second:,} 字节"
                elif kind == "done":
                    self.busy = False
                    self.app.set_busy(False, "就绪")
                    self.app.record(f"完成：{first}\n{human(second)}\n")
                    if callback:
                        callback(second)
                else:
                    self.busy = False
                    self.app.set_busy(False, "失败")
                    self.app.record(f"失败：{first}\n{type(second).__name__}: {second}\n")
                    messagebox.showerror("操作失败", str(second), parent=self.app)
        except queue.Empty:
            pass
        self.app.after(100, self.poll)

    def close(self):
        self.cancel_event.set()
        self.pool.shutdown(wait=False, cancel_futures=True)


class BaseTab(ttk.Frame):
    def __init__(self, notebook, app):
        super().__init__(notebook, padding=22, style="Panel.TFrame")
        self.app = app

    def row(self, parent, number, label, variable, browse=None, secret=False, width=72):
        ttk.Label(parent, text=label).grid(row=number, column=0, sticky="w", pady=7, padx=(0, 12))
        entry = ttk.Entry(parent, textvariable=variable, show="•" if secret else "", width=width)
        entry.grid(row=number, column=1, sticky="ew", pady=7)
        if browse:
            ttk.Button(parent, text="浏览…", command=browse).grid(row=number, column=2, padx=(10, 0))
        return entry

    def choose_file(self, variable, save=False, directory=False):
        if directory:
            value = filedialog.askdirectory(parent=self.app)
        elif save:
            value = filedialog.asksaveasfilename(parent=self.app, confirmoverwrite=False)
        else:
            value = filedialog.askopenfilename(parent=self.app)
        if value:
            variable.set(value)

    def result(self, value):
        self.app.last_result = value


class VaultTab(BaseTab):
    def __init__(self, notebook, app):
        super().__init__(notebook, app)
        self.action = tk.StringVar(value="加密")
        self.source = tk.StringVar()
        self.destination = tk.StringVar()
        self.password = tk.StringVar()
        self.keyfile = tk.StringVar()
        self.kind = tk.StringVar(value="密码")
        ttk.Label(self, text="流式认证加解密", style="Heading.TLabel").grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 14))
        ttk.Label(self, text="AES-256-GCM · Argon2id（64 MiB / 3 次 / 4 通道） · 4 MiB 分块", style="Muted.TLabel").grid(row=1, column=0, columnspan=3, sticky="w")
        form = ttk.Frame(self, style="Panel.TFrame")
        form.grid(row=2, column=0, columnspan=3, sticky="ew", pady=12)
        form.columnconfigure(1, weight=1)
        self.row(form, 0, "输入文件", self.source, lambda: self.choose_file(self.source))
        self.row(form, 1, "新输出路径", self.destination, lambda: self.choose_file(self.destination, save=True))
        self.row(form, 2, "密码（操作后清空）", self.password, secret=True)
        self.row(form, 3, "或 32 字节密钥文件", self.keyfile, lambda: self.choose_file(self.keyfile))
        options = ttk.Frame(self, style="Panel.TFrame")
        options.grid(row=3, column=0, sticky="w")
        ttk.Combobox(options, textvariable=self.action, values=("加密", "解密"), state="readonly", width=8).pack(side="left")
        ttk.Button(options, text="生成随机密钥文件", command=self.generate_key).pack(side="left", padx=10)
        ttk.Button(self, text="执行认证加解密", style="Accent.TButton", command=self.execute).grid(row=4, column=0, sticky="w", pady=12)
        ttk.Label(self, text="格式 CEVT1；每个分块独立认证。任何篡改、错误凭据、截断或尾随数据都会失败并清除部分输出。", style="Muted.TLabel", wraplength=900).grid(row=5, column=0, columnspan=3, sticky="w")

    def generate_key(self):
        from .vault import create_keyfile
        value = filedialog.asksaveasfilename(parent=self.app, defaultextension=".cekey", confirmoverwrite=False)
        if value:
            self.app.runner.submit("生成随机密钥", lambda cancel, progress: create_keyfile(value))

    def execute(self):
        password = self.password.get().encode("utf-8")
        self.password.set("")
        key = self.keyfile.get().strip() or None
        source = self.source.get().strip()
        destination = self.destination.get().strip()
        action = self.action.get()
        try:
            if not source or not destination:
                raise CipherExtError("请选择输入文件和不存在的输出路径")
            if not key and not password:
                raise CipherExtError("请输入密码或选择密钥文件")
            if action == "加密":
                function = lambda cancel, progress: encrypt_file(source, destination, password=password, key_path=key, cancel=cancel, progress=progress)
            else:
                function = lambda cancel, progress: decrypt_file(source, destination, password=password, key_path=key, cancel=cancel, progress=progress)
            self.app.runner.submit(f"{action}文件", function, self.result)
        except CipherExtError as error:
            messagebox.showerror("输入不完整", str(error), parent=self.app)


class PackTab(BaseTab):
    def __init__(self, notebook, app):
        super().__init__(notebook, app)
        self.action = tk.StringVar(value="压缩")
        self.source = tk.StringVar()
        self.destination = tk.StringVar()
        self.limit = tk.StringVar(value="2")
        ttk.Label(self, text="确定性压缩与安全解压", style="Heading.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 14))
        ttk.Label(self, text="TAR（USTAR）+ LZMA / XZ · 排序、时间戳与属主归零", style="Muted.TLabel").grid(row=1, column=0, sticky="w")
        form = ttk.Frame(self, style="Panel.TFrame")
        form.grid(row=2, column=0, sticky="ew", pady=12)
        form.columnconfigure(1, weight=1)
        self.row(form, 0, "文件、目录或归档", self.source, lambda: self.choose_file(self.source))
        self.row(form, 1, "新归档或解压目录", self.destination, lambda: self.choose_file(self.destination, save=self.action.get() == "压缩", directory=self.action.get() == "解压"))
        self.row(form, 2, "最大解压总量（GiB）", self.limit, width=15)
        options = ttk.Frame(self, style="Panel.TFrame")
        options.grid(row=3, column=0, sticky="w")
        ttk.Combobox(options, textvariable=self.action, values=("压缩", "解压"), state="readonly", width=8).pack(side="left")
        ttk.Button(options, text="选择压缩目录", command=lambda: self.choose_file(self.source, directory=True)).pack(side="left", padx=(12, 0))
        ttk.Button(options, text="计算文件 SHA-256", command=self.fingerprint).pack(side="left", padx=12)
        ttk.Button(self, text="执行归档操作", style="Accent.TButton", command=self.execute).grid(row=4, column=0, sticky="w", pady=12)
        ttk.Label(self, text="默认上限 100,000 个成员、2 GiB 和 200 倍扩展比；拒绝绝对路径、..、链接、特殊文件和重复成员。", style="Muted.TLabel", wraplength=900).grid(row=5, column=0, sticky="w")

    def fingerprint(self):
        source = self.source.get().strip()
        if not source:
            messagebox.showinfo("选择文件", "请先选择要计算的文件。", parent=self.app)
            return
        self.app.runner.submit("SHA-256 指纹", lambda cancel, progress: {"file": source, "sha256": sha256_file(source, progress)})

    def execute(self):
        try:
            limit = int(float(self.limit.get()) * 1024 ** 3)
            if limit < 1:
                raise ValueError
        except ValueError:
            messagebox.showerror("上限无效", "解压上限必须是正数。", parent=self.app)
            return
        source = self.source.get().strip()
        destination = self.destination.get().strip()
        action = self.action.get()
        if not source or not destination:
            messagebox.showerror("输入不完整", "请选择输入路径和新输出路径。", parent=self.app)
            return
        function = (lambda cancel, progress: pack(source, destination, cancel=cancel, progress=progress)) if action == "压缩" else (lambda cancel, progress: unpack(source, destination, max_bytes=limit, cancel=cancel, progress=progress))
        self.app.runner.submit(action, function, self.result)


class SignTab(BaseTab):
    def __init__(self, notebook, app):
        super().__init__(notebook, app)
        self.private = tk.StringVar()
        self.public = tk.StringVar()
        self.password = tk.StringVar()
        self.source = tk.StringVar()
        self.signature = tk.StringVar()
        ttk.Label(self, text="Ed25519 签名与可信公钥指纹", style="Heading.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 14))
        form = ttk.Frame(self, style="Panel.TFrame")
        form.grid(row=1, column=0, sticky="ew")
        form.columnconfigure(1, weight=1)
        self.row(form, 0, "待签名／待验签文件", self.source, lambda: self.choose_file(self.source))
        self.row(form, 1, "签名 JSON（新路径或已有）", self.signature, lambda: self.choose_file(self.signature))
        self.row(form, 2, "加密私钥 PEM", self.private, lambda: self.choose_file(self.private))
        self.row(form, 3, "可信公钥 CEPUBLIC1", self.public, lambda: self.choose_file(self.public))
        self.row(form, 4, "私钥密码（操作后清空）", self.password, secret=True)
        actions = ttk.Frame(self, style="Panel.TFrame")
        actions.grid(row=2, column=0, sticky="w", pady=18)
        ttk.Button(actions, text="生成密钥对", command=self.generate).pack(side="left")
        ttk.Button(actions, text="签名留指纹", style="Accent.TButton", command=self.sign).pack(side="left", padx=10)
        ttk.Button(actions, text="验证签名", command=self.verify).pack(side="left")
        ttk.Label(self, text="验签必须由外部可信公钥确认身份；不能信任签名文件自带的公钥。文件内容、文件名或大小变化均会失败。", style="Muted.TLabel", wraplength=900).grid(row=3, column=0, sticky="w")

    def generate(self):
        first = self.password.get().encode("utf-8")
        self.password.set("")
        private = self.private.get().strip()
        public = self.public.get().strip()
        if not first or not private or not public:
            messagebox.showerror("输入不完整", "请填写新私钥、新公钥路径和非空密码。", parent=self.app)
            return
        self.app.runner.submit("生成 Ed25519 密钥对", lambda cancel, progress: keygen(private, public, first), self.result)

    def sign(self):
        secret = self.password.get().encode("utf-8")
        self.password.set("")
        source = self.source.get().strip()
        signature = self.signature.get().strip()
        private = self.private.get().strip()
        if not source or not signature or not private or not secret:
            messagebox.showerror("输入不完整", "请选择文件、新签名路径、私钥并输入密码。", parent=self.app)
            return
        self.app.runner.submit("Ed25519 签名", lambda cancel, progress: sign_file(source, signature, private, secret), self.result)

    def verify(self):
        source = self.source.get().strip()
        signature = self.signature.get().strip()
        public = self.public.get().strip()
        if not source or not signature or not public:
            messagebox.showerror("输入不完整", "请选择文件、签名和外部可信公钥。", parent=self.app)
            return
        self.app.runner.submit("验证签名和公钥", lambda cancel, progress: verify_file(source, signature, public), self.result)


class VolumeTab(BaseTab):
    def __init__(self, notebook, app):
        super().__init__(notebook, app)
        self.backend = app.backend
        self.volume = tk.StringVar()
        self.mount_point = tk.StringVar()
        self.password = tk.StringVar()
        self.pim = tk.StringVar(value="0")
        ttk.Label(self, text="加密卷原生核心", style="Heading.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 14))
        capability = "Unix：通过 --text --non-interactive --stdin 调用原生卷核心" if self.backend.mount_supported else "Windows：当前启用原生密码算法自检；驱动挂载桥尚未验证，因此不会伪装可用"
        ttk.Label(self, text=capability, style="Muted.TLabel", wraplength=900).grid(row=1, column=0, sticky="w")
        form = ttk.Frame(self, style="Panel.TFrame")
        form.grid(row=2, column=0, sticky="ew", pady=12)
        form.columnconfigure(1, weight=1)
        self.row(form, 0, "卷文件／设备", self.volume, lambda: self.choose_file(self.volume))
        self.row(form, 1, "挂载目录", self.mount_point, lambda: self.choose_file(self.mount_point, directory=True))
        self.row(form, 2, "卷密码（只写标准输入）", self.password, secret=True)
        self.row(form, 3, "PIM（0 为默认）", self.pim, width=15)
        actions = ttk.Frame(self, style="Panel.TFrame")
        actions.grid(row=3, column=0, sticky="w", pady=8)
        ttk.Button(actions, text="原生算法自检", style="Accent.TButton", command=self.self_test).pack(side="left")
        ttk.Button(actions, text="刷新卷列表", command=self.list_volumes).pack(side="left", padx=10)
        self.mount_button = ttk.Button(actions, text="只读挂载", command=self.mount)
        self.mount_button.pack(side="left")
        self.dismount_button = ttk.Button(actions, text="卸载", command=self.dismount)
        self.dismount_button.pack(side="left", padx=10)
        if not self.backend.mount_supported:
            self.mount_button.state(["disabled"])
            self.dismount_button.state(["disabled"])
        self.output = tk.Text(self, height=13, wrap="word", bg="#0d151b", fg=TEXT, insertbackground=TEXT, relief="flat", padx=12, pady=12)
        self.output.grid(row=4, column=0, sticky="nsew", pady=10)
        self.rowconfigure(4, weight=1)
        self.columnconfigure(0, weight=1)

    def show(self, result):
        self.result(result)
        self.output.delete("1.0", "end")
        self.output.insert("1.0", result if isinstance(result, str) else human(result))

    def self_test(self):
        self.app.runner.submit("ARIA / SM4 / AES / XTS 原生自检", lambda cancel, progress: self.backend.algorithms_self_test(cancel=cancel), self.show)

    def list_volumes(self):
        self.app.runner.submit("列出加密卷", lambda cancel, progress: self.backend.list_volumes(cancel=cancel), self.show)

    def mount(self):
        secret = self.password.get().encode("utf-8")
        self.password.set("")
        volume = self.volume.get().strip()
        mount_point = self.mount_point.get().strip()
        try:
            pim = int(self.pim.get())
            if pim < 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("PIM 无效", "PIM 必须是非负整数。", parent=self.app)
            return
        self.app.runner.submit("只读挂载加密卷", lambda cancel, progress: self.backend.mount(volume, mount_point, secret, pim, True, cancel=cancel), self.show)

    def dismount(self):
        volume = self.volume.get().strip()
        self.app.runner.submit("卸载加密卷", lambda cancel, progress: self.backend.dismount(volume, cancel=cancel), self.show)


class CipherExtApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("CipherExt · 文件与加密卷工作台")
        self.geometry("1120x900")
        self.minsize(940, 760)
        self.configure(bg=BG)
        self.backend = NativeBackend()
        self.last_result = None
        self.style = ttk.Style(self)
        self.style.theme_use("clam")
        self.style.configure("TFrame", background=BG)
        self.style.configure("Panel.TFrame", background=PANEL)
        self.style.configure("TLabel", background=PANEL, foreground=TEXT, font=("Microsoft YaHei UI", 10))
        self.style.configure("Heading.TLabel", background=PANEL, foreground=TEXT, font=("Microsoft YaHei UI", 17, "bold"))
        self.style.configure("Muted.TLabel", background=PANEL, foreground=MUTED, font=("Microsoft YaHei UI", 9))
        self.style.configure("TButton", padding=(14, 8), font=("Microsoft YaHei UI", 10))
        self.style.configure("Accent.TButton", background=ACCENT, foreground="#09201c", font=("Microsoft YaHei UI", 10, "bold"))
        self.style.map("Accent.TButton", background=[("active", "#72ead0")])
        self.style.configure("TNotebook", background=BG, borderwidth=0)
        self.style.configure("TNotebook.Tab", padding=(20, 11), font=("Microsoft YaHei UI", 10))
        self.style.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor=PANEL)
        header = ttk.Frame(self)
        header.pack(fill="x", padx=24, pady=(20, 10))
        ttk.Label(header, text="CIPHEREXT", style="HeaderBrand.TLabel").pack(side="left")
        self.style.configure("HeaderBrand.TLabel", background=BG, foreground=ACCENT, font=("Segoe UI", 20, "bold"))
        ttk.Label(header, text="  本地操作 · 原子输出 · 无明文密码参数", style="HeaderMuted.TLabel").pack(side="left", pady=(7, 0))
        self.style.configure("HeaderMuted.TLabel", background=BG, foreground=MUTED, font=("Microsoft YaHei UI", 10))
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=24)
        self.notebook.add(VaultTab(self.notebook, self), text="  文件保险  ")
        self.notebook.add(PackTab(self.notebook, self), text="  压缩归档  ")
        self.notebook.add(SignTab(self.notebook, self), text="  签名指纹  ")
        self.notebook.add(VolumeTab(self.notebook, self), text="  加密卷  ")
        bottom = ttk.Frame(self)
        bottom.pack(fill="x", padx=24, pady=(12, 8))
        self.status = ttk.Label(bottom, text="就绪", style="Status.TLabel")
        self.status.pack(side="left")
        self.style.configure("Status.TLabel", background=BG, foreground=TEXT)
        self.cancel_button = ttk.Button(bottom, text="取消任务", command=self.cancel, state="disabled")
        self.cancel_button.pack(side="right")
        self.progress = ttk.Progressbar(self, mode="determinate", maximum=100)
        self.progress.pack(fill="x", padx=24, pady=(0, 8))
        self.record_box = tk.Text(self, height=7, bg="#0b1217", fg=MUTED, relief="flat", padx=12, pady=9, wrap="word", state="disabled")
        self.record_box.pack(fill="x", padx=24, pady=(0, 20))
        self.runner = Runner(self)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.runner.poll()

    def set_busy(self, busy, text):
        self.status["text"] = text
        self.cancel_button["state"] = "normal" if busy else "disabled"
        if not busy:
            self.progress["value"] = 0

    def cancel(self):
        self.runner.cancel_event.set()
        self.status["text"] = "正在取消；将删除部分输出…"

    def record(self, text):
        self.record_box["state"] = "normal"
        self.record_box.insert("end", text)
        self.record_box.see("end")
        lines = int(self.record_box.index("end-1c").split(".")[0])
        if lines > 250:
            self.record_box.delete("1.0", f"{lines - 250}.0")
        self.record_box["state"] = "disabled"

    def close(self):
        self.runner.close()
        self.destroy()


def main():
    app = CipherExtApp()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
