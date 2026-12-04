# 把 rigify_pipeline 复制进 Blender 的 addons 目录（Windows）
$ErrorActionPreference = "Stop"
$dest = Join-Path $env:APPDATA "Blender Foundation\Blender\5.2\scripts\addons"
if (-not (Test-Path $dest)) { New-Item -ItemType Directory -Path $dest | Out-Null }
Copy-Item -Recurse -Force (Join-Path $PSScriptRoot "addon\rigify_pipeline") (Join-Path $dest "rigify_pipeline")
Get-ChildItem -Path (Join-Path $dest "rigify_pipeline") -Recurse -Directory -Filter "__pycache__" |
    Remove-Item -Recurse -Force
Write-Host "已安装到 $dest\rigify_pipeline"
Write-Host "打开 Blender > 偏好设置 > 插件 > 搜索「管线」启用（或重启 Blender）"
