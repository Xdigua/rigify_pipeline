import bpy
print("SCRIPTS", bpy.utils.script_paths())
for mod in ("mpfb", "mmd_tools", "cats", "vrm"):
    has = hasattr(bpy.ops, mod)
    ops = []
    if has:
        owner = getattr(bpy.ops, mod)
        ops = [n for n in dir(owner) if not n.startswith("_")][:6]
    print("MOD", mod, "has_ops=", has, "sample=", ops)
print("ADDONS_ENABLED", sorted(a for a in bpy.context.preferences.addons.keys()))
