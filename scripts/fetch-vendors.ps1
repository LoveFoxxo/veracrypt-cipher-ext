# 兜底拉取第三方依赖（vendor），按锁定提交检出。可重复执行（幂等）。
# 用法：powershell -ExecutionPolicy Bypass -File scripts/fetch-vendors.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot

$vendors = @(
    @{ path = 'math/bandicoot-code'; url = 'https://gitlab.com/bandicoot-lib/bandicoot-code.git'; sha = '0017b5a9796e7317bef1e55bbd4550aeed4c8825'; branch = 'unstable' },
    @{ path = 'math/carma';           url = 'https://github.com/RUrlus/carma.git';                          sha = '507bdf7dc68955d22cbfa3789d386c7d5d8d6b23'; branch = 'stable' },
    @{ path = 'math/ensmallen';       url = 'https://github.com/mlpack/ensmallen.git';                       sha = 'fb3c58303de38bf7d0aaacf31bdbe8d3ce5267ff'; branch = 'master' },
    @{ path = 'math/mlpack';           url = 'https://github.com/mlpack/mlpack.git';                         sha = 'c032dba143b76468e7551b8810a0f6bf31fc35bb'; branch = 'master' },
    @{ path = 'math/OpenBLAS';         url = 'https://github.com/OpenMathLib/OpenBLAS.git';                   sha = 'c93822ca2187f40ad7daa6a3e64c491ff22d9e50'; branch = 'develop' },
    @{ path = 'security/liboqs';       url = 'https://github.com/open-quantum-safe/liboqs.git';              sha = '3ad27a398f00c7066585aca4c5d2f210991f119b'; branch = 'main' },
    @{ path = 'security/mbedtls';      url = 'https://github.com/Mbed-TLS/mbedtls.git';                      sha = 'ae4c2b2532fee699f4b2d24011b87fc275e5f2de'; branch = 'development' },
    @{ path = 'security/openssl';      url = 'https://github.com/openssl/openssl.git';                       sha = '2c112b259312115ff6a880cf6a3cf47acc7f8b8d'; branch = 'master' },
    @{ path = 'security/wolfssl';      url = 'https://gitee.com/wellstudy0806/wolfssl.git';                  sha = 'b6c5c1e084aff5625eee9ae36f66dd88299404be'; branch = 'master' }
)

foreach ($v in $vendors) {
    $target = Join-Path $root $v.path
    Write-Host "==> $($v.path)" -ForegroundColor Cyan
    if (Test-Path (Join-Path $target '.git')) {
        git -C $target fetch --tags --prune origin
        if ($LASTEXITCODE -ne 0) { Write-Warning "fetch 失败: $($v.path)"; continue }
    } else {
        if (Test-Path $target) { Remove-Item $target -Recurse -Force }
        git clone --branch $v.branch $v.url $target
        if ($LASTEXITCODE -ne 0) { Write-Warning "clone 失败: $($v.path) ($($v.url))"; continue }
    }
    git -C $target checkout $v.sha
    if ($LASTEXITCODE -ne 0) { Write-Warning "检出锁定提交失败: $($v.path) $($v.sha)" }
}

Write-Host "`n完成。如某依赖因远端失效无法拉取，见 VENDORS.md 风险说明。" -ForegroundColor Green
