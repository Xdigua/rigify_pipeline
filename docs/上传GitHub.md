# 上传到 GitHub 的操作与网络排错

> 适用：Windows + 本地代理（Clash / v2rayN 等）环境。2026-12 实测。

## 一、一次性配置

```bash
# 1) 让 git 走本地代理（端口按自己的客户端填）
git config --global http.proxy  http://127.0.0.1:7897
git config --global https.proxy http://127.0.0.1:7897

# 2) 强制 HTTP/1.1（关键：HTTP/2 走代理容易被中断）
git config --global http.version HTTP/1.1

# 3) 大包传输更稳
git config --global http.postBuffer 524288000
git config --global http.lowSpeedLimit 0
git config --global http.lowSpeedTime 999999
```

检查是否生效：

```bash
git ls-remote --heads origin     # 应在 1~2 秒内返回
```

## 二、推送

```bash
cd blender_addon/dist/github-upload
git push origin master:v1.20.0       # 推到指定分支（不覆盖 main）
```

首次推送 11 MB 包实测 **115 秒**（代理带宽决定），之后增量推送几秒。

## 三、常见失败与对应原因

| 报错 | 原因 | 处理 |
|---|---|---|
| `Failed to connect to github.com port 443` | 直连被墙；DNS 可能返回被污染 IP | 配 `http.proxy` |
| `fetch-pack: unexpected disconnect while reading sideband packet` / `early EOF` | 代理在 HTTP/2 多路复用下提前断流 | `git config http.version HTTP/1.1` |
| `! [rejected] master -> main (fetch first)` | 远端分支有自己的提交，与本地无共同祖先 | 换分支名推（`master:v1.20.0`），或 `--force-with-lease` 覆盖 |
| `Unable to create '.git/shallow.lock': File exists` | 上一次拉取被中断留下锁 | 删掉 `.git/shallow.lock`（或 `index.lock`）|
| `remote: Permission to ... denied` | 令牌缺 `repo` 权限或已过期 | 重新生成 token |
| 传输到一半卡住不动 | 代理不稳定 | 换节点/降低并发 `git config pack.threads 1` |

## 四、分支说明

远端历史与本地不是同一条（远端 `main` = 旧上传 `39ee059`）。
两种收尾方式：

```bash
# A. 让 main 指向本次上传（覆盖旧历史）
git push --force-with-lease origin master:main

# B. 保留 main，改用 v1.20.0 作主线
#    GitHub ▸ Settings ▸ Branches ▸ 默认分支改为 v1.20.0
```

## 五、本仓库现状（1.20.0）

```
远端 main     39ee059   旧版上传（1.13 文档整理）
远端 v1.20.0  535d1d3   本版（动作移除 + 手型/贴合/表情/原生物理 + 权重工具）
```
