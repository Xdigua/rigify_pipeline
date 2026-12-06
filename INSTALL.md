# 安装说明

## 环境

- Blender **5.2+**
- Windows / macOS / Linux 均可

## 装插件

### 方式 A：安装包（推荐）

1. 打开 Blender ▸ 编辑 ▸ 偏好设置 ▸ 插件
2. 右上角 ▸ 从磁盘安装 ▸ 选 `addon/dist/rigify_pipeline-1.13.0.zip`
3. 勾选启用，搜索「管线」

### 方式 B：源码

把 `addon/rigify_pipeline/` 整个目录复制到：

```
%APPDATA%\Blender Foundation\Blender\5.2\scripts\addons\
```

重启 Blender 并在偏好设置里勾选启用。

## 首次使用

1. `视图3D ▸ N 侧栏 ▸ 管线`
2. 建模 ▸ 「MPFB 现场生成」→ ★ 生成/导入模型
3. 点「★ 一键流程」

## 常见问题

| 现象 | 处理 |
|---|---|
| 面板没出现 | 确认插件已勾选；侧栏按 `N` |
| 按钮点不动 | 需要先有网格或骨架（`poll` 条件） |
| 改了源码不生效 | 重新运行 `tools/blender_pipeline/install_addon.py`，并删掉 `addons/rigify_pipeline/**/__pycache__` |
