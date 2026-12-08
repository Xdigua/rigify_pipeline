import addon_utils
import bpy

for name in ("bl_ext.blender_org.vrm",):
    try:
        addon_utils.enable(name, default_set=True, persistent=True)
        print("ENABLED", name)
    except Exception as exc:
        print("FAIL", name, type(exc).__name__, str(exc)[:120])

bpy.ops.wm.save_userpref()
print("PREFS_SAVED")

# 真跑一遍完整流程
try:
    from rigify_pipeline.pipeline import make_vrm_human as mk
    rep = mk.make_vrm_human(["--pose", "a", "--gender", "female"])
    print("REPORT_OK", rep.get("ok"))
    print("REPORT_STEPS", rep.get("steps"))
    print("REPORT_BONES", rep.get("bone_count"), "vrm_rig=", rep.get("vrm_rig"))
    print("REPORT_ERROR", rep.get("error"))
    print("REPORT_HINT", rep.get("hint"))
except Exception as exc:
    import traceback
    print("RUN_FAIL", type(exc).__name__, str(exc)[:200])
    traceback.print_exc()

from rigify_pipeline.ops.env_check import env_check
print("ENV", env_check()["summary"])
