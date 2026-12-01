CipherExt source tree
=====================

CipherExt is an experimental derivative of VeraCrypt, which is based on
TrueCrypt 7.1a. The sole graphical frontend is the Python Tkinter application
in Tkinter/. Native builds are headless; wxBase is used only for existing
non-graphical data and text types on Unix.

Start from the source checkout:

  Windows PowerShell:
    $env:PYTHONPATH = "src\Tkinter"
    python -m cipherext

  Unix:
    PYTHONPATH=src/Tkinter python3 -m cipherext

Windows native algorithm self-test:

  msbuild src\CipherExt.sln /m /p:Configuration=Release /p:Platform=x64
  src\CoreBridge\x64\Release\CipherCore.exe --self-test

Linux build entry point:

  src/Build/build_tkinter_linux.sh

The Linux entry point installs the Tkinter frontend and native core below
src/stage/usr/. Windows volume mounting is deliberately disabled until a
separate driver service bridge has been verified.

See ../README.md for capabilities, test evidence, screenshots, research source
hashes and current limitations. See Crypto/wolfCrypt.md for the optional
wolfCrypt provider.

Important legal notice
----------------------

You may use this source code only if you accept the terms in License.txt.
This software retains VeraCrypt, TrueCrypt and third-party copyright and
license notices. The upstream license places restrictions on derivative-work
names; read License.txt before redistribution.
