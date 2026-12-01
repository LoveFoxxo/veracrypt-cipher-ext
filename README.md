# CipherExt

CipherExt 是基于 VeraCrypt／TrueCrypt 源码的实验性衍生工程：保留原生加密卷与算法核心，将唯一图形前端统一为 **Tkinter**，并直接集成三个可独立使用的文件安全工具。

> **成熟度声明**：这是工程验证版本，不是经过独立安全审计的正式产品，不声称与 OpenSSL 具有同等成熟度、认证或审计历史。五份数学材料仅作研究记录，未证明的草稿不参与生产密码算法。

## 当前能力

| 页面 | 实现 | 安全与故障边界 |
| --- | --- | --- |
| 文件保险 | `CEVT1`；AES-256-GCM；4 MiB 分块；密码模式 Argon2id 64 MiB／3 次／4 通道；或 `CEKEY1` 随机 32 字节密钥 | 认证绑定容器头、序号、长度和结束标记；拒绝篡改、截断、尾随数据与输入大小变化；取消或失败时清理部分输出 |
| 压缩归档 | 排序的 USTAR＋XZ；时间戳、属主与权限规范化 | 默认限制 2 GiB、100,000 成员和 200 倍扩展比；拒绝路径穿越、绝对路径、链接、特殊文件和重复成员 |
| 签名指纹 | Ed25519；加密 PKCS#8 私钥；`CEPUBLIC1` 公钥；SHA-256 文件摘要及公钥指纹 | 验签必须使用外部可信公钥；文件名、大小、内容或签名变化均不能通过 |
| 加密卷 | Unix 经 `--text --non-interactive --stdin` 调用原生核心；Windows 调用 `CipherCore.exe --self-test` | 密码只写子进程标准输入；单工作线程；界面队列回主线程；支持超时和取消。Windows 驱动挂载桥未验证，挂载／卸载按钮明确禁用 |

独立工具源码与完整命令行说明见 [CipherExt Toolkit](https://github.com/LoveFoxxo/cipherext-toolkit)。本仓库 `src/Tkinter/cipherext/` 保存与实际界面共同测试的集成副本。

## 界面与原生核心的边界

- 已删除旧 wxWidgets 图形应用、Win32 图形程序、`Main/Forms`、旧安装向导及对应解决方案项目和构建入口。
- `src/CipherExt.sln` 只构建 `Crypto` 与 `CoreBridge`；`CoreBridge` 不提供窗口、对话框或秘密参数。
- Unix 原生核心始终以 `TC_NO_GUI=1` 和 `wxUSE_GUI=0` 构建。wxBase 仅提供既有文本、字符串和平台数据类型，不构成另一套图形界面。
- Tkinter 直接调用同进程内的文件工具实现；卷操作只经 `NativeBackend` 进入原生进程。路径在界面主线程快照，后台不读取 Tk 变量；操作结束后清空密码输入框。
- 上游算法、卷、驱动和平台辅助源码仍用于溯源或后续核心移植；未列入当前构建目标的旧平台辅助文件不代表存在另一个可用前端。

## 启动

要求 Python 3.11+、Tkinter 和 `cryptography>=43`。

Windows PowerShell：

```powershell
$env:PYTHONPATH = "src\Tkinter"
python -m cipherext
```

Linux／Unix 源码树：

```sh
PYTHONPATH=src/Tkinter python3 -m cipherext
```

可用 `CIPHEREXT_CORE` 指定原生卷核心，用 `CIPHEREXT_SELF_TEST` 指定 Windows 算法自检程序。

## 构建

### Windows／MSVC（已实测）

准备 Visual Studio MSVC x64、Windows SDK、NASM 与 YASM，然后：

```powershell
msbuild src\CipherExt.sln /m /p:Configuration=Release /p:Platform=x64
& src\CoreBridge\x64\Release\CipherCore.exe --self-test
```

本次服务器实测使用 MSVC 14.52.37025、NASM 3.01、YASM 1.3.0，生成 `Crypto.lib` 与 `CipherCore.exe`。自检结果：

```json
{"passed":true,"failure_source_line":0,"suite":"AutoTestAlgorithms","includes":["AES","ARIA","SM4","XTS","PBKDF2"]}
```

修复了 `src/Common/Tests.c` 中 SM4 测试结构错误：SM4 密钥为 16 字节，不能复用 AES 测试的 32 字节密钥字段并错位明文／密文。测试程序同时报告 `failure_source_line` 以便定位。

### Linux（Ubuntu 24.04 CI 已验证）

依赖 GNU Make、C/C++ 编译器、YASM、pkg-config、wxBase 3.2、FUSE、PCSC-lite、Python Tkinter 与 cryptography：

```sh
src/Build/build_tkinter_linux.sh
```

该脚本构建 headless 核心、运行上游算法测试及 Tkinter 后端测试，并把界面和核心装入 `src/stage/usr/`。GitHub Actions 已在 Ubuntu 24.04 上完成这些构建与测试，并通过 Python 编译检查；证据见 [Actions 运行 #6](https://github.com/LoveFoxxo/veracrypt-cipher-ext/actions/runs/46683107691)。后续在线结果仍应以仓库 Actions 页面为准。

## 测试与真实证据

- 工具仓库：13 项单元测试，本机 Python 3.12 与服务器 Python 3.13 均已通过。
- 主仓库：7 项后端测试覆盖密码 stdin、缓冲区清理、Windows 挂载禁用、缺失核心、取消、机器可读自检和 Unix headless 自检。
- 文件实验：19 项操作记录全部符合预期，含空文件、重复数据、5 MiB／8 MiB 跨块文件、密钥文件模式、篡改拒绝、确定性双压缩、逐文件哈希还原、签名、验签及改文件失效。
- Tkinter 实测：8 个真实界面流程通过，包括加密、解密、目录压缩、解压、生成密钥对、签名、验签和原生算法自检；实测耗时约 2.6–2.9 秒。计时只描述当次主机，不是性能基准。
- 原生核心：Windows MSVC 构建成功，本机和服务器执行自检均返回通过。

原始记录：

- [文件实验汇总](docs/experiments/results.json)
- [逐操作 JSONL 日志](docs/experiments/file-operations.jsonl)
- [计时 CSV](docs/experiments/timings.csv)
- [证据文件哈希清单](docs/experiments/manifest.json)
- [Tkinter 实测报告](docs/experiments/tkinter-file-operations.json)
- [可复现实验脚本](https://github.com/LoveFoxxo/cipherext-toolkit/blob/main/experiments/run_experiments.py)
- [真实桌面操作脚本](src/Tkinter/tests/gui_file_operations.py)

以下图片均来自实际 Tkinter 窗口与真实文件操作，不是示意图；密码未写入报告或截图。

| 加解密往返与解密哈希 | 目录解压与归档哈希 |
| --- | --- |
| ![真实加解密操作](docs/screenshots/tkinter-vault-roundtrip.png) | ![真实压缩解压操作](docs/screenshots/tkinter-pack-roundtrip.png) |

| 外部公钥验签通过 | 原生算法自检通过 |
| --- | --- |
| ![真实验签操作](docs/screenshots/tkinter-sign-verified.png) | ![原生算法自检](docs/screenshots/tkinter-native-self-test.png) |

## 研究材料

五份原始 PDF／DOCX、固定 SHA-256 和研究边界见 [研究材料索引](docs/research/README.md)。文稿中有关安全归约、安全位数和新原语的表述没有被本项目当作已证明结论。

## 限制与许可

- Windows 当前只承诺文件工具和原生算法自检，不承诺卷挂载；不要对真实磁盘执行未经验证的格式化或挂载。
- Unix 卷挂载、跨版本容器互操作、侧信道与形式化安全仍需独立验证；Linux CI 通过不等于挂载功能已实测。
- 文件工具尚未提供与 OpenSSL 的对等基准、审计或认证结论。
- 本工程保留 VeraCrypt／TrueCrypt 及第三方归属；使用源码前必须阅读 [License.txt](src/License.txt)。衍生产品不得违反上游许可证中的命名限制。
