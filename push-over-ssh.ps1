# 用 SSH 推送到 GitHub（HTTPS 被墙走这条；22 端口或 443 备用口）
# 前提：把 ~/.ssh/id_ed25519_dhplugin.pub 加到 GitHub ▸ Settings ▸ SSH keys
param(
    [Parameter(Mandatory = $true)][string]$Repo,
    [string]$Branch = "main",
    [string]$KeyPath = "$env:USERPROFILE\.ssh\id_ed25519_dhplugin",
    [switch]$Port443
)
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
if (-not (Test-Path ".git")) { throw "当前目录不是 git 仓库：$PSScriptRoot" }
if (-not (Test-Path $KeyPath)) { throw "找不到私钥：$KeyPath" }
$url = if ($Port443) { "ssh://git@ssh.github.com:443/$Repo.git" } else { "git@github.com:$Repo.git" }
if ((git remote 2>$null) -contains "origin") { git remote remove origin | Out-Null }
git remote add origin $url
$env:GIT_SSH_COMMAND = "ssh -i `"$KeyPath`" -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new"
Write-Host "→ SSH 推送到 $Repo ($Branch)"
git push -u origin $Branch
Write-Host "完成：https://github.com/$Repo"
