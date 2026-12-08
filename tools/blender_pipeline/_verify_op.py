import addon_utils
import bpy

for name in ("bl_ext.user_default.mpfb", "bl_ext.blender_org.vrm", "rigify_pipeline"):
    try:
        addon_utils.enable(name, default_set=True, persistent=True)
    except Exception as exc:
        print("ENABLE_FAIL", name, type(exc).__name__, str(exc)[:100])

print("HAS_CREATE_HUMAN", hasattr(bpy.ops.mpfb, "create_human"))

# 直接走算子，验证 store() 那条路径不再 UnboundLocalError
import importlib
import rigify_pipeline.ops.vrm as vrm_mod
importlib.reload(vrm_mod)
cls = vrm_mod.RP_OT_make_vrm_human
print("OP_CLASS", cls.bl_idname)

class FakeSelf:
    def __init__(self):
        self.mode = "model"
        self.source = "mpfb"
        self.gender = "female"
        self.muscle = 0.5
        self.weight = 0.5
        self.height = 0.5
        self.age = 0.5
        self.cupsize = 0.5
        self.race = "universal"
        self.targets = []
        self.asset_path = ""
        self.pose = "a"
        self.bones65 = True
        self.phenotype = ""
        self.msgs = []
    def report(self, kind, msg):
        self.msgs.append((list(kind), msg))
        print("REPORT_MSG", list(kind), str(msg)[:120])

inst = FakeSelf()
try:
    res = cls.execute(inst, bpy.context)
    print("OP_RESULT", res)
except Exception as exc:
    import traceback
    print("OP_FAIL", type(exc).__name__, str(exc)[:200])
    traceback.print_exc()

print("SCENE_JSON_OK", "rp_last_json" in bpy.context.scene)
