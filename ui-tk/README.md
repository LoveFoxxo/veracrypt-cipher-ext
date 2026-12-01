# ui-tk — VeraCrypt 的 Python Tkinter 界面

> **本目录与 `src/Mount/Mount.c` 的 `/list` 改动位于临时测试分支
> `test/tkinter-ui-list`，仅供编译验证与试用，不要 merge 进 `main`。**
> 验证通过后另行整理合并；放弃时直接删除该分支即可，不影响主线。

## 本分支改动清单（共 2 处）

1. **新增 `ui-tk/` 目录**：纯 Python（仅标准库）的 Tkinter 界面 +
   后端适配层 + 22 项单元测试。不触碰任何 C++ 核心代码。
2. **`src/Mount/Mount.c`**：新增 `/list` 命令行开关（1 个新函数 +
   枚举/分发表/case 各 1 行），其余逻辑零改动。

## 编译验证步骤（Windows）

1. 按 VeraCrypt 官方要求准备 MSVC + NASM，打开 `src/VeraCrypt.sln`。
2. 正常编译 `VeraCrypt` 项目（Release，Win32/x64 均可）即可——
   本次只改了 `Mount.c`，无新增文件、无工程文件改动、无新依赖。
3. 验证 `/list`：

   ```bat
   :: 挂载若干卷后执行
   "VeraCrypt.exe" /q /list
   :: 期望输出（UTF-8，TAB 分隔），无卷时无输出、退出码 0：
   :: X:	C:\path\to\vol.hc	X:	1073741824	5
   echo %ERRORLEVEL%
   ```

   * 输出列：`盘符:` TAB `卷路径` TAB `盘符:` TAB `字节数` TAB `算法ID`
   * 退出码：0 = 成功（含无卷）；2 = 驱动查询失败
   * 从 cmd 直接运行会自动附加父控制台；被管道/脚本调用时直接写
     标准输出，两种场景都已处理。
   * `/list` 须单独使用（同 `/help`，打印后立即退出）。

4. 运行界面与测试：

   ```bat
   cd ui-tk
   python -m veracrypt_tk                 :: 启动 Tkinter 界面
   python -m unittest discover -s tests   :: 22 项测试，无需真实 VeraCrypt
   ```

   首次使用在“设置…”里指定刚编译的 `VeraCrypt.exe` 路径
   （存于 `~/.veracrypt_tk.json`）。用旧版官方二进制时列表功能
   自动回退到会话状态文件，其余功能不受影响。

## 回退方法

删除分支即可：`git branch -D test/tkinter-ui-list`（本地）、
`git push origin --delete test/tkinter-ui-list`（远程）。
`main` 分支自始至终未被本任务修改。

在保持 VeraCrypt 核心功能（加密引擎 / 驱动 / 卷格式，含本分支的
ARIA-256 XTS 与 SM4）不变的前提下，用纯 Python Tkinter 替换原生的
MFC（Windows）与 wxWidgets（Linux/macOS）界面。

## 架构（解耦边界）

```
┌────────────────────────────┐   Tk 主线程
│ app.py  (Tkinter 界面)      │
│  按钮 → 只投递“作业”，从不    │
│  直接调用 C++ / 平台代码       │
└──────────┬─────────────────┘
           │ queue.Queue（唯一的深耦合点：事件/状态/结果）
┌──────────┴─────────────────┐   单一后台工作线程（操作串行化）
│ supervisor.py 唤醒与监督     │
│  健康探测·指数退避重试·TTL 缓存│
│  单实例锁·异常收容·状态机      │
└──────────┬─────────────────┘
┌──────────┴─────────────────┐
│ backend.py  平台适配层        │
│  纯函数构造命令 + 可注入 Runner │
└──────────┬─────────────────┘
           │ 子进程（唯一跨语言接口）
┌──────────┴─────────────────┐
│ VeraCrypt.exe /q /v /l /d  │ Windows（MFC 界面不再被界面层触发）
│ veracrypt -t --stdin …     │ Linux/Unix（wx 界面不再被触发）
└────────────────────────────┘
```

### C++ 侧深度耦合点（已知最难拆的部分）

以下按钮/入口与平台 UI 代码深度耦合，本层通过“只走控制台命令”将其
整体旁路，后续可在 C++ 里安全删除：

* `src/Mount/Mount.c` 主对话框（Win32 消息循环内直接调用挂载逻辑）
* `src/Format/Tcformat.c` 格式化向导（与卷创建逻辑纠缠）
* `src/Main/Forms/*`、`src/Main/GraphicUserInterface.cpp`（wx 表单
  与 CoreBase 双向回调）

解耦原则：UI → `veracrypt_tk.Backend` → 控制台 CLI → `Core`。
C++ 核心（`src/Core`、`src/Volume`、`src/Crypto`、驱动）零改动。

## 唤醒机制的鲁棒性设计

1. **健康探测 + TTL 缓存**：任何操作前先确认后端活着（`--version` /
   `/q`），30 s 内复用结果；任一操作失败立即把后端标记为“可疑”，
   下次操作前强制重新唤醒。
2. **指数退避 + 抖动重试**：探测失败按 0.4s·2ⁿ 退避，最多 4 次，
   每次失败都向界面发日志事件。
3. **操作串行化**：单一守护工作线程 + 作业队列，挂载/创建这类互斥
   操作绝不并发。
4. **硬超时**：探测/列表/卸载 30 s；挂载/创建 24 h 上限，子进程
   超时被强制终止，绝不悬挂 UI。
5. **单实例锁**：跨平台字节锁（Windows `msvcrt` / POSIX `fcntl`），
   防止两个界面实例争抢驱动；锁机制自身失效时降级放行而非崩溃。
6. **异常收容**：工作线程内任何异常（含非预期的）都被捕获并转成
   界面事件，线程不会静默死亡。
7. **密码卫生**：Unix 走 `--stdin`，密码不出现在命令行；对话框
   在拿到密码后立即释放引用。

## 运行与测试

```bash
python -m veracrypt_tk            # 启动界面（在 ui-tk 目录下）
python -m unittest discover -s tests   # 19 项测试，无需真实 VeraCrypt
```

设置（后端路径等）保存在 `~/.veracrypt_tk.json`。

## 已知限制

* ~~Windows CLI 没有列卷命令~~ → 本分支已实现：重新编译 `VeraCrypt.exe`
  后，`VeraCrypt.exe /q /list` 以 UTF-8、TAB 分隔输出
  `盘符:\t卷路径\t盘符:\t字节数\t算法ID`，退出码 0 成功 / 2 查询失败。
  适配层优先用 `/list`，检测到旧版二进制（非零退出）时自动回退到
  会话状态文件 `%TEMP%\veracrypt_tk_mounts.json`（旧版会弹一次
  命令行错误提示框，属 VeraCrypt 原有 AbortProcess 行为）。
* Windows 的 `/p` 只能把密码放在命令行（VeraCrypt 自身限制），已用
  `/s` 静默模式并将该行为显式标注在 `backend.py`。
* Windows 卷创建需调用 `VeraCrypt Format.exe`，默认与主程序同目录。
* C++ 改动（`src/Mount/Mount.c`）需用 MSVC 重新编译 `VeraCrypt.sln`
  后生效；本环境无 MSVC，未做编译验证。
