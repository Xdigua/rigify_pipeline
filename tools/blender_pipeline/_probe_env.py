import bpy
from rigify_pipeline.ops.env_check import env_check, _registered_ops

for mod in ("mpfb", "mmd_tools", "vrm", "cats"):
    ops = _registered_ops(mod)
    print("SCAN", mod, "count=", len(ops), ops[:3])

rep = env_check()
print("SUMMARY", rep["summary"])
for d in rep["deps"]:
    print("  DEP", d["module"], "available=", d["available"], "ops=", d.get("ops_found"))
print("HINT", rep.get("hint"))
