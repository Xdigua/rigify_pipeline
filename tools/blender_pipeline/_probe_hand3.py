import addon_utils
import bpy
import math
from mathutils import Vector

for n in ("bl_ext.user_default.mpfb", "bl_ext.blender_org.vrm", "rigify_pipeline"):
    try:
        addon_utils.enable(n, default_set=True, persistent=True)
    except Exception:
        pass

from rigify_pipeline.pipeline import make_vrm_human as mk
from rigify_pipeline.ops import build_rig
from rigify_pipeline.ops.finger_pose import apply_finger_pose

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)
mk.make_vrm_human(["--pose", "t", "--gender", "female"])
arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
mesh = max((o for o in bpy.data.objects if o.type == 'MESH'), key=lambda o: len(o.data.vertices))
build_rig.build(arm.name, tier="standard", fingers=True, force=True)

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
sc.render.resolution_x = 480
sc.render.resolution_y = 480
sc.display.shading.light = 'STUDIO'
sc.display.shading.color_type = 'SINGLE'
sc.display.shading.single_color = (0.85, 0.76, 0.68)
sc.display.shading.show_cavity = True

sc.render.filepath = r"E:\DH_Plugin\tools\blender_pipeline\_hand_before.png"
bpy.ops.render.render(write_still=True)

rep = apply_finger_pose(arm.name, mode="grip")
print("SUMMARY", rep.get("summary"))
sc.render.filepath = r"E:\DH_Plugin\tools\blender_pipeline\_hand_after.png"
bpy.ops.render.render(write_still=True)

# 侧面视角再看一张
cam.location = target + Vector((0.10, -0.45, 0.05))
d = target - cam.location
cam.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()
sc.render.filepath = r"E:\DH_Plugin\tools\blender_pipeline\_hand_side.png"
bpy.ops.render.render(write_still=True)
print("DONE")
