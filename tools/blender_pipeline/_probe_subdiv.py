import addon_utils
import bpy
import bmesh
from mathutils import Vector

for n in ("bl_ext.user_default.mpfb", "bl_ext.blender_org.vrm", "rigify_pipeline"):
    try:
        addon_utils.enable(n, default_set=True, persistent=True)
    except Exception:
        pass

from rigify_pipeline.pipeline import make_vrm_human as mk
from rigify_pipeline.ops import build_rig
from rigify_pipeline.ops.finger_pose import apply_finger_pose, smooth_hand_weights

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)
mk.make_vrm_human(["--pose", "t", "--gender", "female"])
arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
mesh = max((o for o in bpy.data.objects if o.type == 'MESH'), key=lambda o: len(o.data.vertices))
build_rig.build(arm.name, tier="standard", fingers=True, force=True)

for md in mesh.modifiers:
    if md.type == 'ARMATURE':
        md.use_deform_preserve_volume = True

# ---- 手指区域细分 1 次（增加关节环线） ----
finger_idx = {g.index for g in mesh.vertex_groups
              if any(k in g.name.lower() for k in ("index", "middle", "ring", "little", "thumb"))}
verts = [v.index for v in mesh.data.vertices
         if any(g.group in finger_idx and g.weight > 0.2 for g in v.groups)]
print("FINGER_VERTS", len(verts), "TOTAL", len(mesh.data.vertices))

bm = bmesh.new()
bm.from_mesh(mesh.data)
bm.verts.ensure_lookup_table()
faces = [f for f in bm.faces if all(v.index in set(verts) for v in f.verts)]
print("FINGER_FACES", len(faces))
if faces:
    bmesh.ops.subdivide_edges(bm, edges=list({e for f in faces for e in f.edges}),
                              cuts=1, use_grid_fill=True)
bm.to_mesh(mesh.data)
bm.free()
print("AFTER_SUBDIV", len(mesh.data.vertices))

sm = smooth_hand_weights(mesh.name, arm.name)
print("SMOOTH", sm.get("ok"), sm.get("summary") or sm.get("error"))

hand = arm.pose.bones["Hand.L"]
target = arm.matrix_world @ hand.head
cam_data = bpy.data.cameras.new("Cam")
cam = bpy.data.objects.new("Cam", cam_data)
bpy.context.scene.collection.objects.link(cam)
bpy.context.scene.camera = cam
cam.location = target + Vector((0.36, -0.42, 0.30))
d = target - cam.location
cam.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()
cam_data.lens = 50

sc = bpy.context.scene
sc.render.engine = 'BLENDER_WORKBENCH'
sc.render.resolution_x = sc.render.resolution_y = 480
sc.display.shading.light = 'STUDIO'
sc.display.shading.color_type = 'SINGLE'
sc.display.shading.single_color = (0.85, 0.76, 0.68)
sc.display.shading.show_cavity = True

rep = apply_finger_pose(arm.name, mode="grip")
print("SUMMARY", rep.get("summary"))
sc.render.filepath = r"E:\DH_Plugin\tools\blender_pipeline\_hand_subdiv.png"
bpy.ops.render.render(write_still=True)
print("DONE")
