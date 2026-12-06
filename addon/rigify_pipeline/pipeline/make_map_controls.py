"""make_map_controls.py —— 部位主控 + 左右相互映射（脚本入口，薄封装）。

唯一实现是插件里的 `rigify_pipeline.ops.mapctrl.add_controls`，这里只负责
**补上窗口上下文**再调用：从 MCP 出来的代码没有 window/screen，
`bpy.ops.object.mode_set` 会报「上下文缺失活动物体」，必须在同一个
`temp_override` 里完成"切模式 + 建骨"。

用法（Blender 里）：
    ns = {"__name__": "mc"}
    exec(compile(open(SCRIPT, encoding="utf-8").read(), SCRIPT, "exec"), ns)
    ns["run"]("VRM_Rig", size=1.4, mirror=True, mirror_location=True)
"""

from __future__ import annotations

import bpy


def _override(arm):
    screen = bpy.context.screen
    area = next((a for a in screen.areas if a.type == 'VIEW_3D'), None) if screen else None
    region = next((r for r in area.regions if r.type == 'WINDOW'), None) if area else None
    ctx = dict(active_object=arm, object=arm, selected_objects=[arm],
               selected_editable_objects=[arm])
    if screen and area and region:
        ctx.update(window=bpy.context.window, screen=screen, area=area, region=region)
    return ctx


def run(armature="VRM_Rig", size=1.4, mirror=True, mirror_location=True, perpendicular=True,
        groups="lite", gap=0.06, prune=True):
    arm = bpy.data.objects.get(armature) or bpy.context.view_layer.objects.active
    if arm is None or arm.type != 'ARMATURE':
        arm = next((o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}

    from rigify_pipeline.ops import mapctrl as mc
    # 不要在外面再套 override：add_controls 内部自己套一层才是验证可用的写法
    rep = mc.add_controls(arm.name, size, mirror, mirror_location, perpendicular=perpendicular,
                          groups=groups, gap=gap, prune=prune)
    # 让控制杆好选：前置 + 自定义形状 + 放大
    try:
        arm.show_in_front = True
        mc._prettify_controls(arm)
    except Exception:
        pass
    return rep


if __name__ == "__main__":
    print("MAPCTRL", run())
