import addon_utils
import bpy

for n in ("bl_ext.user_default.mpfb", "bl_ext.blender_org.vrm", "rigify_pipeline"):
    try:
        addon_utils.enable(n, default_set=True, persistent=True)
    except Exception:
        pass

from rigify_pipeline.pipeline import make_vrm_human as mk

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)
mk.make_vrm_human(["--pose", "t", "--gender", "female"])
mesh = max((o for o in bpy.data.objects if o.type == 'MESH'), key=lambda o: len(o.data.vertices))
print("MESH", mesh.name, len(mesh.data.vertices), "verts")

names = [g.name for g in mesh.vertex_groups]
finger_groups = [g for g in mesh.vertex_groups if any(k in g.name.lower() for k in ("index", "middle", "ring", "little", "thumb"))]
print("FINGER_GROUPS", len(finger_groups))
for g in finger_groups[:8]:
    cnt = sum(1 for v in mesh.data.vertices for vv in v.groups if vv.group == g.index and vv.weight > 0.2)
    print(f"  {g.name}: {cnt} 顶点")
tot = sum(1 for v in mesh.data.vertices if any(vv.group in {g.index for g in finger_groups} and vv.weight > 0.2 for vv in v.groups))
print("手部顶点总数(含手指权重)", tot, f"占 {tot/len(mesh.data.vertices)*100:.1f}%")
