#!/usr/bin/env bash
# 兜底拉取第三方依赖（vendor），按锁定提交检出。可重复执行（幂等）。
# 用法：bash scripts/fetch-vendors.sh
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# path|url|sha|branch
vendors=(
  "math/bandicoot-code|https://gitlab.com/bandicoot-lib/bandicoot-code.git|0017b5a9796e7317bef1e55bbd4550aeed4c8825|unstable"
  "math/carma|https://github.com/RUrlus/carma.git|507bdf7dc68955d22cbfa3789d386c7d5d8d6b23|stable"
  "math/ensmallen|https://github.com/mlpack/ensmallen.git|fb3c58303de38bf7d0aaacf31bdbe8d3ce5267ff|master"
  "math/mlpack|https://github.com/mlpack/mlpack.git|c032dba143b76468e7551b8810a0f6bf31fc35bb|master"
  "math/OpenBLAS|https://github.com/OpenMathLib/OpenBLAS.git|c93822ca2187f40ad7daa6a3e64c491ff22d9e50|develop"
  "security/liboqs|https://github.com/open-quantum-safe/liboqs.git|3ad27a398f00c7066585aca4c5d2f210991f119b|main"
  "security/mbedtls|https://github.com/Mbed-TLS/mbedtls.git|ae4c2b2532fee699f4b2d24011b87fc275e5f2de|development"
  "security/openssl|https://github.com/openssl/openssl.git|2c112b259312115ff6a880cf6a3cf47acc7f8b8d|master"
  "security/wolfssl|https://gitee.com/wellstudy0806/wolfssl.git|b6c5c1e084aff5625eee9ae36f66dd88299404be|master"
)

for entry in "${vendors[@]}"; do
  IFS='|' read -r path url sha branch <<<"$entry"
  target="$root/$path"
  echo "==> $path"
  if [ -d "$target/.git" ]; then
    git -C "$target" fetch --tags --prune origin || { echo "  fetch 失败: $path"; continue; }
  else
    [ -e "$target" ] && rm -rf "$target"
    git clone --branch "$branch" "$url" "$target" || { echo "  clone 失败: $path ($url)"; continue; }
  fi
  git -C "$target" checkout "$sha" || echo "  检出锁定提交失败: $path $sha"
done

echo
echo "完成。如某依赖因远端失效无法拉取，见 VENDORS.md 风险说明。"
