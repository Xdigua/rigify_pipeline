# 用 SSH 推送到 GitHub（本机 443 到 github.com 被墙，SSH 22/443 可通）
#
# 前提：已把 ~/.ssh/id_ed25519_dhplugin.pub 加到
#       GitHub ▸ Settings ▸ SSH and GPG keys ▸ New SSH key
#
# 用法：
#   .\push-over-ssh.ps1 -Repo "Xdigua/rigify_pipeline"
#   .\push-over-ssh.ps1 -Repo "Xdigua/rigify_pipeline" -Port443   # 22 端口不稳时用

param(
    [Parameter(Mandatory = $true)][string]$Repo,
    [string]$Branch = "main",
    [string]$KeyPath = "$env:USERPROFILE\.ssh\id_ed25519_dhplugin",
    [switch]$Port443
)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

if (-not (Test-Path ".git")) { throw "当前目录不是 git 仓库：$PSScriptRoot" }
if (-not (Test-Path $KeyPath)) { throw "找不到私钥：$KeyPath（先运行 ssh-keygen 生成）" }

$host_ = if ($Port443) { "ssh.github.com" } else { "github.com" }
$url = "git@${host_}:$Repo.git"
if ($Port443) { $url = "ssh://git@ssh.github.com:443/$Repo.git" }

if ((git remote 2>$null) -contains "origin") { git remote remove origin | Out-Null }
git remote add origin $url

Write-Host "→ 用 SSH 推送到 $Repo ($Branch)"
$env:GIT_SSH_COMMAND = "ssh -i `"$KeyPath`" -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new"
git push -u origin $Branch

Write-Host "完成：https://github.com/$Repo"
