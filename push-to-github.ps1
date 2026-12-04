# 推送到 GitHub（令牌需 Contents: RW，classic 令牌需 repo）
param(
    [Parameter(Mandatory = $true)][string]$Repo,
    [string]$Token = "",
    [string]$Branch = "main"
)
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
if (-not (Test-Path ".git")) { throw "当前目录不是 git 仓库" }
$url = "https://github.com/$Repo.git"
if ($Token) { $url = "https://x-access-token:$Token@github.com/$Repo.git" }
if ((git remote 2>$null) -contains "origin") { git remote remove origin | Out-Null }
git remote add origin $url
git push -u origin $Branch
if ($Token) { git remote set-url origin "https://github.com/$Repo.git"; Write-Host "origin 已还原为不含令牌的地址" }
