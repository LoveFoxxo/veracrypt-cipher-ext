# CipherExt 算法扩展与当前改造

## 基线

本工程源自 VeraCrypt 1.27.0 源码及更早的算法扩展工作。原始基线提交为 `8ea5e659886df7927372ff882efda0c6213faa1e`。VeraCrypt 本身基于 TrueCrypt 7.1a；完整归属和许可条件见 `src/License.txt`。

## 原生算法与卷核心

- `src/Crypto/Aria.c`、`Aria.h`：ARIA-256 块密码接口及 XTS 接入。
- `src/Crypto/sm4.cpp`：SM4 实现。
- `src/Common/Crypto.c`、`Crypto.h` 与 `src/Volume/`：算法注册、卷加密和测试链路。
- `src/Common/GfMul.c`、`GfMul.h`：GF 乘法实现。
- `src/Common/Random.c`、`src/Core/RandomNumberGenerator.cpp`、`src/Crypto/chachaRng.c`：上游／既有随机数路径；当前改造未据此声称新的安全等级。
- `src/Common/Tests.c`：AES、ARIA、SM4、XTS、PBKDF2 自检；SM4 测试改用正确的 16 字节密钥结构，并报告失败源码行。
- `src/CoreBridge/Main.cpp`：Windows 无窗口自检桥，只接受 `--self-test` 并输出机器可读 JSON。

## 唯一图形前端

`src/Tkinter/cipherext/` 是唯一图形应用。旧 wxWidgets 图形应用、Win32 图形程序、安装向导和相应工程入口已删除。Unix 核心以 `TC_NO_GUI=1`、`wxUSE_GUI=0` 构建；wxBase 仅保留既有非图形数据类型支持。

Tkinter 四个页面直接覆盖：

1. AES-256-GCM＋Argon2id 文件认证加解密与随机密钥文件。
2. 确定性 USTAR＋XZ 压缩、有界安全解压和 SHA-256 文件指纹。
3. Ed25519 密钥对、加密私钥、文件签名、外部公钥验签与公钥指纹。
4. 原生算法自检及 Unix headless 卷核心适配。

后台采用单工作线程和事件队列；路径在主线程快照；密码不进入原生进程命令行；支持取消、超时和失败输出清理。Windows 驱动挂载桥未经验证，因此界面禁用挂载和卸载。

## 验证状态

- Windows MSVC 14.52.37025 实际构建 `Crypto.lib`、`CipherCore.exe` 成功。
- 本机及服务器执行 `CipherCore.exe --self-test` 均通过。
- 三个文件工具 13 项测试通过；Tkinter 后端 7 项测试通过。
- 19 项真实文件实验与 8 个真实 Tkinter 操作均符合预期。
- 原始 JSON／JSONL／CSV 和实拍 PNG 见 `docs/experiments/`、`docs/screenshots/`。

Linux 构建入口和 CI 已更新，但本地没有完成 Linux 原生构建；不得据此声称所有 Unix 平台均已验证。

## 独立工具

独立命令行工具及其实验脚本位于：
https://github.com/LoveFoxxo/cipherext-toolkit

## 研究边界

五份数学材料及哈希保存在 `docs/research/`。它们是未证明的研究草稿，不是当前 AES、Argon2id、Ed25519、USTAR 或 XZ 实现的安全依据。本分支仍需独立密码审计、侧信道评估、互操作测试和真实磁盘卷测试，不应被描述为与 OpenSSL 具有同等成熟度。
