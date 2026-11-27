# 第三方依赖清单（Vendors）

本仓库主仓**不打包** `math/`、`security/` 下的第三方源码树；它们以 git submodule 形式锁定到下列提交。
主仓只保存 submodule 指针（commit sha），需要源码时按任一方式找回。

## 找回方式

### 方式一：原生 submodule（推荐）

```bash
git clone https://github.com/LoveFoxxo/veracrypt-cipher-ext.git
cd veracrypt-cipher-ext
git submodule update --init --recursive
```

该命令会按 `.gitmodules` 中的 URL 和本仓库锁定的提交（下表 sha）检出对应版本。

### 方式二：兜底脚本（submodule 不可用或指针异常时）

Windows PowerShell：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/fetch-vendors.ps1
```

Linux / macOS：

```bash
bash scripts/fetch-vendors.sh
```

脚本内置与下表一致的 URL、锁定提交和分支，逐个 clone 并 `git checkout <sha>`；已存在的目录会校验并切到锁定提交，可重复执行。

## 锁定清单

| 路径 | 来源 URL | 锁定提交 | 分支 | 备注 |
|---|---|---|---|---|
| `math/bandicoot-code` | https://gitlab.com/bandicoot-lib/bandicoot-code.git | `0017b5a9796e7317bef1e55bbd4550aeed4c8825` | unstable | bandicoot 线性代数依赖 |
| `math/carma` | https://github.com/RUrlus/carma.git | `507bdf7dc68955d22cbfa3789d386c7d5d8d6b23` | stable | C++ 矩阵库 |
| `math/ensmallen` | https://github.com/mlpack/ensmallen.git | `fb3c58303de38bf7d0aaacf31bdbe8d3ce5267ff` | master | 优化库 |
| `math/mlpack` | https://github.com/mlpack/mlpack.git | `c032dba143b76468e7551b8810a0f6bf31fc35bb` | master | 机器学习库 |
| `math/OpenBLAS` | https://github.com/OpenMathLib/OpenBLAS.git | `c93822ca2187f40ad7daa6a3e64c491ff22d9e50` | develop | BLAS 实现 |
| `security/liboqs` | https://github.com/open-quantum-safe/liboqs.git | `3ad27a398f00c7066585aca4c5d2f210991f119b` | main | 后量子密码库 |
| `security/mbedtls` | https://github.com/Mbed-TLS/mbedtls.git | `ae4c2b2532fee699f4b2d24011b87fc275e5f2de` | development | TLS 库 |
| `security/openssl` | https://github.com/openssl/openssl.git | `2c112b259312115ff6a880cf6a3cf47acc7f8b8d` | master | OpenSSL |
| `security/wolfssl` | https://gitee.com/wellstudy0806/wolfssl.git | `b6c5c1e084aff5625eee9ae36f66dd88299404be` | master | ⚠️ Gitee 个人 fork，来源稳定性不可控；若该远端失效，需另行归档源码 |

## 风险说明

- submodule 指针只记录**来源 URL + 锁定提交**。若上游远端被删除、改名或改为私有，`submodule update --init` 与兜底脚本都无法从该 URL 拉取，此时需要从本地备份或镜像重新归档。
- 上表 `security/wolfssl` 指向 Gitee 个人 fork，不属于官方仓库，失效风险高于其余官方/组织远端。
- 编译产物（`build/`、`Release/`、`*.lib/*.a/*.o/*.exe/*.dll` 等）与上游 git 历史不纳入本仓库，见 `.gitignore`。
