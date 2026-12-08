import addon_utils
import bpy
import sys

print("BLENDER", bpy.app.version_string)

# 列出扩展仓库里能看到的
try:
    import bpy_extras
except Exception:
    pass

mods = [m for m in addon_utils.modules() if "mpfb" in m.__name__.lower()]
print("MODULES_WITH_MPFB", [m.__name__ for m in mods])

ok = False
for name in ("bl_ext.user_default.mpfb", "mpfb"):
    try:
        addon_utils.enable(name, default_set=True)
        ok = True
        print("ENABLED", name)
        break
    except Exception as exc:
        print("FAIL", name, type(exc).__name__, str(exc)[:200])

print("HAS_OPS_MPFB", hasattr(bpy.ops, "mpfb"))
print("HAS_CREATE_HUMAN", hasattr(getattr(bpy.ops, "mpfb", object()), "create_human"))
print("DONE")
