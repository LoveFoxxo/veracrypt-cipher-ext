#!/usr/bin/env python3
"""Display-requiring end-to-end check through the real Tkinter widgets.

Run manually on a desktop. The script performs real file operations, captures the
actual window with PIL.ImageGrab, and never writes generated passwords to disk.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path

from PIL import ImageGrab

from cipherext import app as ui


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--screenshot-dir", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--native-self-test", type=Path)
    args = parser.parse_args()
    work = args.work_dir.resolve()
    shots = args.screenshot_dir.resolve()
    if work.exists():
        raise SystemExit(f"Refusing to reuse directory: {work}")
    work.mkdir(parents=True)
    shots.mkdir(parents=True, exist_ok=True)
    if args.native_self_test:
        os.environ["CIPHEREXT_SELF_TEST"] = str(args.native_self_test.resolve())

    errors = []
    ui.messagebox.showerror = lambda title, message, **kwargs: errors.append({"title": title, "message": message})
    app = ui.CipherExtApp()
    app.geometry("1120x900+20+20")
    app.update()
    password = secrets.token_urlsafe(24)
    operations = []

    def pump(title: str) -> None:
        deadline = time.monotonic() + 120
        while app.runner.busy:
            app.update()
            if time.monotonic() > deadline:
                raise TimeoutError(title)
            time.sleep(0.01)
        app.update()
        if errors:
            raise AssertionError(errors)
        operations.append({"operation": title, "status": "PASS", "last_result": app.last_result})

    def capture(name: str) -> None:
        app.lift()
        app.focus_force()
        app.update()
        time.sleep(0.25)
        app.update()
        box = (app.winfo_rootx(), app.winfo_rooty(), app.winfo_rootx() + app.winfo_width(), app.winfo_rooty() + app.winfo_height())
        image = ImageGrab.grab(bbox=box)
        image.save(shots / name, format="PNG", optimize=True)

    tabs = [app.notebook.nametowidget(name) for name in app.notebook.tabs()]
    try:
        source = work / "gui-input.txt"
        source.write_bytes(b"CipherExt real Tkinter file operation\n" * 8192)
        encrypted = work / "gui-input.txt.cevt"
        restored = work / "gui-input.restored.txt"
        app.notebook.select(tabs[0])
        tabs[0].source.set(str(source))
        tabs[0].destination.set(str(encrypted))
        tabs[0].password.set(password)
        tabs[0].execute()
        pump("Tkinter encrypt")
        assert not tabs[0].password.get() and encrypted.is_file()
        tabs[0].action.set("解密")
        tabs[0].source.set(str(encrypted))
        tabs[0].destination.set(str(restored))
        tabs[0].password.set(password)
        tabs[0].execute()
        pump("Tkinter decrypt")
        assert digest(source) == digest(restored)
        capture("tkinter-vault-roundtrip.png")

        dataset = work / "dataset"
        (dataset / "nested").mkdir(parents=True)
        (dataset / "alpha.txt").write_text("real archive input\n" * 1000, encoding="utf-8")
        (dataset / "nested" / "beta.bin").write_bytes(secrets.token_bytes(65537))
        archive = work / "dataset.tar.xz"
        unpacked = work / "unpacked"
        app.notebook.select(tabs[1])
        tabs[1].source.set(str(dataset))
        tabs[1].destination.set(str(archive))
        tabs[1].execute()
        pump("Tkinter pack directory")
        tabs[1].action.set("解压")
        tabs[1].source.set(str(archive))
        tabs[1].destination.set(str(unpacked))
        tabs[1].execute()
        pump("Tkinter unpack directory")
        assert digest(dataset / "alpha.txt") == digest(unpacked / dataset.name / "alpha.txt")
        assert digest(dataset / "nested" / "beta.bin") == digest(unpacked / dataset.name / "nested" / "beta.bin")
        capture("tkinter-pack-roundtrip.png")

        private = work / "ed25519-private.pem"
        public = work / "ed25519-public.cepub"
        signature = work / "gui-input.txt.cesig.json"
        app.notebook.select(tabs[2])
        tabs[2].source.set(str(source))
        tabs[2].signature.set(str(signature))
        tabs[2].private.set(str(private))
        tabs[2].public.set(str(public))
        tabs[2].password.set(password)
        tabs[2].generate()
        pump("Tkinter generate Ed25519 key pair")
        tabs[2].password.set(password)
        tabs[2].sign()
        pump("Tkinter sign")
        tabs[2].verify()
        pump("Tkinter verify")
        assert app.last_result["valid"] is True and not tabs[2].password.get()
        capture("tkinter-sign-verified.png")

        app.notebook.select(tabs[3])
        tabs[3].self_test()
        pump("Tkinter native algorithm self-test")
        assert app.last_result["passed"] is True
        capture("tkinter-native-self-test.png")

        report = {
            "schema": "cipherext-tkinter-e2e-v1",
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "status": "PASS",
            "operations": operations,
            "source_sha256": digest(source),
            "restored_sha256": digest(restored),
            "screenshots": [p.name for p in sorted(shots.glob("*.png"))],
            "passwords_recorded": False,
        }
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": "PASS", "operations": len(operations), "report": str(args.report)}, ensure_ascii=False))
        return 0
    finally:
        password = bytes(len(password))
        app.close()


if __name__ == "__main__":
    raise SystemExit(main())
