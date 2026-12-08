import addon_utils
import bpy

# 1) 启用 MPFB（扩展）
for name in ("bl_ext.user_default.mpfb", "mpfb"):
    try:
        addon_utils.enable(name, default_set=True, persistent=True)
        print("ENABLED_MPFB", name)
        break
    except Exception as exc:
        print("FAIL_MPFB", name, type(exc).__name__)

# 2) 启用插件
for name in ("rigify_pipeline",):
    try:
        addon_utils.enable(name, default_set=True, persistent=True)
        print("ENABLED_ADDON", name)
    except Exception as exc:
        print("FAIL_ADDON", name, type(exc).__name__, str(exc)[:160])

print("HAS_CREATE_HUMAN", hasattr(bpy.ops.mpfb, "create_human"))

# 3) 跑插件的环境体检
try:
    from rigify_pipeline.ops.env_check import env_check
    rep = env_check()
    print("ENV_SUMMARY", rep["summary"])
    for d in rep["deps"]:
        print("  DEP", d["module"], d["available"])
except Exception as exc:
    print("ENV_FAIL", type(exc).__name__, str(exc)[:200])

# 4) 保存偏好设置，让下次启动也生效
bpy.ops.wm.save_userpref()
print("PREFS_SAVED")
