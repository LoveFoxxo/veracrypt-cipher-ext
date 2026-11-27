# VeraCrypt · 算法扩展与随机数加固分支（Foxxo）

> 基于官方 VeraCrypt 1.27.0 源码的魔改分支。自研方向：**新增 ARIA-256（XTS）算法**、重构 SM4、加强随机数生成与 GF 乘法实现，并把新算法接入卷加密/格式化/测试链路与多语言资源。

## 一、基线与状态

- 上游远端：`https://github.com/veracrypt/VeraCrypt.git`（`origin`）。
- 本地为未提交工作区改动：`git status` 含 27 个已修改跟踪文件 + 未跟踪的 `math/`、`security/`、`src/Crypto/Aria.c`、`src/Crypto/Aria.h`。
- 改动规模：`git diff --stat` 约 27 个跟踪文件，`+479 / -399`。

## 二、自研核心：新增 ARIA-256（`src/Crypto/Aria.c` / `Aria.h`）

- `Aria.h`：ARIA-256 原语接口，块大小 16 字节、最多 16 轮；`aria_context` 保存轮密钥，`aria_kds` 同时持有加密/解密上下文（16 字节对齐）。
- 接口：`aria_set_key`、`aria_encrypt_block` / `aria_decrypt_block`、`aria_encrypt_blocks` / `aria_decrypt_blocks` 批量加解密。
- 接入 **VeraCrypt XTS** 模式，作为可选卷加密算法。

## 三、SM4 与 GF 乘法重构

- `src/Crypto/sm4.cpp`：SM4 实现重构（约 295 行调整），替换旧有实现路径。
- `src/Common/GfMul.c` / `GfMul.h`：GF 乘法实现收敛与精简（删除冗余实现约 81 行）。

## 四、随机数生成加固

- `src/Common/Random.c`、`src/Core/RandomNumberGenerator.cpp`、`src/Crypto/chachaRng.c`：随机数采集、RNG 核心与 ChaCha 随机源衔接加固。

## 五、算法注册与卷链路接入

- `src/Common/Crypto.c` / `Crypto.h`：密码学原语总入口扩展。
- `src/Volume/Cipher.cpp` / `Cipher.h`、`EncryptionAlgorithm.cpp` / `EncryptionAlgorithm.h`：新算法注册、密码对象创建与算法元数据。
- `src/Volume/EncryptionTest.cpp`、`src/Common/Tests.c`：算法自测用例补充。
- `src/Format/Tcformat.c`、`src/Mount/Mount.c`：格式化与挂载流程识别新算法。
- 工程文件：`src/Crypto/Crypto.vcxproj(.filters)`、`src/Driver/Driver.vcxproj(.filters)`、`src/Volume/Volume.make` 纳入新源文件。

## 六、多语言与界面资源

- `src/Common/Language.xml`、`src/Main/LanguageStrings.cpp`、`src/Main/Resources.cpp` / `Resources.h`：新算法名称与界面字符串补全。
- `src/Main/Forms/EncryptionOptionsWizardPage.cpp`、`VolumePropertiesDialog.cpp`：加密选项向导与卷属性对话框适配。

## 七、内置依赖（vendor，非自研）

- `math/`、`security/`：数值与密码学参考依赖目录；`Translations/`、`Tests/`、`contrib/`、`doc/` 沿用上游。

## 八、校验

- `EncryptionTest.cpp` 与 `Tests.c` 覆盖新算法加解密与一致性；构建沿用 `Volume.make` 与 Visual Studio 工程。

## 九、安全说明

- ARIA / SM4 为实验性接入算法，密钥调度与 XTS 实现需在目标平台做独立对齐与侧信道复核。
- 本分支为源码魔改快照，vendor 目录未逐一审计；格式化/挂载涉及磁盘数据，生产环境请先在测试卷验证。
