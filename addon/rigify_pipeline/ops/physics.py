# -*- coding: utf-8 -*-
"""ops/physics.py —— MMD 刚体 / 关节（给已有骨挂物理，不建裙发）。

这次的改动（相对上一版）：
    1. **自动补 MMD 模型根**：mmd_tools 的 `rigid_body_add` / `joint_add` 都要求活动对象
       挂在一个 `mmd_type == 'ROOT'` 的空物体下面，普通 Rigify 骨架没有这个根 →
       以前直接报 `poll() failed`。现在会自动建一个根（已有就复用）。
    2. **size 语义修正**：mmd_tools 的 `size` 是"目标骨长度的倍数"（默认 0.6），
       不是米。上一版按米传，结果全被压成 0.01，形同没设。
    3. **参数补齐**：质量 / 摩擦 / 弹性 / 线阻尼 / 角阻尼 / 碰撞组 / 碰撞屏蔽。
    4. **预设扩充**：身体碰撞体 / 选中骨 / 骨链（自动串关节）/ 头发裙摆链。
    5. 结果里回报每个刚体的名字、骨、形状、尺寸倍数，便于核对。
"""

import bpy

from .base import store

# 身体碰撞体默认骨（MMD 标准骨名 + VRM 命名兜底）
BODY_COLLISION_BONES = [
    "上半身", "上半身2", "下半身", "首", "頭",
    "左腕", "左ひじ", "右手首", "右腕", "右ひじ", "右足", "右ひざ", "右足首",
    "左足", "左ひざ", "左足首", "左手首",
    "Hips", "Spine", "Chest", "UpperChest", "Neck", "Head",
    "UpperArm.L", "LowerArm.L", "Hand.L", "UpperArm.R", "LowerArm.R", "Hand.R",
    "UpperLeg.L", "LowerLeg.L", "Foot.L", "UpperLeg.R", "LowerLeg.R", "Foot.R",
]

TYPE_STATIC, TYPE_DYNAMIC, TYPE_DYNAMIC_BONE = '0', '1', '2'


def _find_arm(name=None):
    if name:
        obj = bpy.data.objects.get(name)
        return obj if obj and obj.type == 'ARMATURE' else None
    obj = bpy.context.view_layer.objects.active
    if obj and obj.type == 'ARMATURE':
        return obj
    if obj and obj.parent and obj.parent.type == 'ARMATURE':
        return obj.parent
    return next((o for o in bpy.context.scene.objects if o.type == 'ARMATURE'), None)


def find_mmd_root(arm):
    """沿父级往上找 mmd_type == 'ROOT' 的空物体。"""
    o = arm
    while o is not None:
        if getattr(o, "mmd_type", None) == 'ROOT':
            return o
        o = o.parent
    return None


def ensure_mmd_root(arm, name=""):
    """没有 MMD 模型根就建一个，并把骨架挂进去（mmd_tools 的算子都要求这个根）。"""
    root = find_mmd_root(arm)
    if root is not None:
        return root, False
    root = bpy.data.objects.new(name or (arm.name + "_MMD"), None)
    root.mmd_type = 'ROOT'
    root.empty_display_type = 'PLAIN_AXES'
    root.empty_display_size = 0.2
    col = arm.users_collection[0] if arm.users_collection else bpy.context.scene.collection
    col.objects.link(root)
    root.matrix_world = arm.matrix_world.copy()
    arm.parent = root
    arm.matrix_parent_inverse = root.matrix_world.inverted()
    return root, True


# ---------------------------------------------------------------- 骨 ↔ 刚体 绑定
def _constraint(owner, name, ctype):
    c = owner.constraints.get(name) or owner.constraints.new(ctype)
    c.name = name
    return c


def bind_bone_to_body(arm, body, rigid_type):
    """按刚体类型建立单向驱动：静止→刚体跟骨；物理→骨跟刚体。

    用 CHILD_OF + childof_set_inverse 保住初始相对位置（用 COPY_TRANSFORMS 会把骨
    直接搬到刚体原点上，链一歪就飞）。
    """
    bone_name = str(body.mmd_rigid.bone)
    if not bone_name:
        return None
    pb = arm.pose.bones.get(bone_name)

    if str(rigid_type) == '0':
        c = _constraint(body, "rp_phys_childof", 'CHILD_OF')
        c.target = arm
        c.subtarget = bone_name
        try:
            bpy.context.view_layer.objects.active = body
            with bpy.context.temp_override(object=body, active_object=body):
                bpy.ops.constraint.childof_set_inverse(constraint=c.name, owner='OBJECT')
        except Exception:
            pass
        return "body_follows_bone"

    if pb is None:
        return None
    c = _constraint(pb, "rp_phys_childof", 'CHILD_OF')
    c.target = body
    try:
        bpy.context.view_layer.objects.active = arm
        with bpy.context.temp_override(object=arm, active_object=arm,
                                       pose_bone=pb, active_pose_bone=pb):
            bpy.ops.constraint.childof_set_inverse(constraint=c.name, owner='BONE')
    except Exception:
        pass
    return "bone_follows_body"


def _pose_mode(arm):
    bpy.context.view_layer.objects.active = arm
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    arm.select_set(True)
    bpy.ops.object.mode_set(mode='POSE')


def _picked_bones(arm, preset):
    if preset in ("selected", "chain", "selected_chain"):
        picked = [pb.name for pb in arm.pose.bones if pb.select]
        if not picked:
            return [], "没有选中任何骨（先到姿态模式选骨，或在面板里勾上要加物理的骨）"
        return picked, None
    picked = [n for n in BODY_COLLISION_BONES if n in arm.data.bones]
    seen, uniq = set(), []
    for n in picked:
        if n not in seen:
            seen.add(n)
            uniq.append(n)
    if not uniq:
        return [], "预设骨一个都不存在（骨架既不是 MMD 也不是 VRM 命名）"
    return uniq, None


# ---------------------------------------------------------------- 清理旧刚体
def _belongs_to(obj, root):
    p = obj
    while p is not None:
        if p == root:
            return True
        p = p.parent
    return False


def _drop_orphan_constraints():
    """清掉刚体删掉后残留的约束空物体（否则动画里会报目标丢失）。"""
    killed = 0
    for o in list(bpy.data.objects):
        if o.type != 'EMPTY' or not hasattr(o, "rigid_body_constraint") or o.rigid_body_constraint is None:
            continue
        rbc = o.rigid_body_constraint
        if getattr(rbc, "object1", None) is None and getattr(rbc, "object2", None) is None:
            bpy.data.objects.remove(o, do_unlink=True)
            killed += 1
    return killed


def clear_rigid_bodies(arm, joints_only=False):
    """删掉该骨架（同一个 MMD 根下）的所有刚体与关节。"""
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    root = find_mmd_root(arm)
    if root is None:
        return {"rigid_bodies": 0, "joints": 0, "constraints": 0}
    joints = [o for o in bpy.data.objects
              if getattr(o, "mmd_type", None) == 'JOINT' and _belongs_to(o, root)]
    bodies = [o for o in bpy.data.objects
              if getattr(o, "mmd_type", None) == 'RIGID_BODY' and _belongs_to(o, root)]

    def _remove(objs, op):
        # 只用名字，不缓存对象引用：删完以后旧的 StructRNA 会失效
        names = [o.name for o in objs if o.name in bpy.data.objects]
        if not names:
            return 0
        bpy.ops.object.select_all(action='DESELECT')
        alive = [bpy.data.objects[n] for n in names if n in bpy.data.objects]
        for o in alive:
            o.select_set(True)
        if not alive:
            return 0
        bpy.context.view_layer.objects.active = alive[0]
        try:
            op()
        except Exception:
            pass
        # 兜底：算子没删干净就按名字直接删
        for n in names:
            obj = bpy.data.objects.get(n)
            if obj is not None:
                bpy.data.objects.remove(obj, do_unlink=True)
        return len(names)

    n_j = _remove(joints, bpy.ops.mmd_tools.joint_remove)
    n_b = 0 if joints_only else _remove(bodies, bpy.ops.mmd_tools.rigid_body_remove)
    n_c = _drop_orphan_constraints()
    return {"rigid_bodies": n_b, "joints": n_j, "constraints": n_c}


# ---------------------------------------------------------------- 关节刚度
def tune_joints(arm, stiffness=0.5, taper=0.4, limit_deg=45.0, damping=0.5):
    """给刚建好的关节加角弹簧；越靠链尾越软。返回改了几个。"""
    if stiffness <= 0:
        return 0
    joints = [o for o in bpy.data.objects
              if getattr(o, "mmd_type", None) == 'JOINT'
              and (arm is None or _belongs_to(o, find_mmd_root(arm) or arm))]
    if not joints:
        return 0

    def depth(j):
        """关节挂的子骨离链根有多深（决定软硬）。"""
        name = str(getattr(j.mmd_joint, "name_j", "") or "")
        bone = arm.data.bones.get(name) if arm else None
        d = 0
        while bone is not None and bone.parent is not None:
            d += 1
            bone = bone.parent
        return d

    joints.sort(key=lambda j: (depth(j), j.name))
    n = len(joints)
    limit = max(1.0, float(limit_deg)) * 3.14159265 / 180.0
    done = 0
    for i, j in enumerate(joints):
        factor = 1.0 - max(0.0, min(1.0, taper)) * (i / (n - 1) if n > 1 else 0.0)
        k = max(0.01, stiffness * factor)
        c = getattr(j, "rigid_body_constraint", None)
        if c is not None:
            for axis in ("x", "y", "z"):
                if hasattr(c, f"use_spring_ang_{axis}"):
                    setattr(c, f"use_spring_ang_{axis}", True)
                    setattr(c, f"spring_stiffness_ang_{axis}", k)
                    setattr(c, f"spring_damping_ang_{axis}", damping)
                if hasattr(c, f"use_limit_ang_{axis}"):
                    setattr(c, f"use_limit_ang_{axis}", True)
                    setattr(c, f"limit_ang_{axis}_lower", -limit)
                    setattr(c, f"limit_ang_{axis}_upper", limit)
        try:
            j.mmd_joint.spring_angular = (k, k, k)     # MMD 导出也带上刚度
        except Exception:
            pass
        done += 1
    return done


# ---------------------------------------------------------------- 手感预设
FEELS = {
    "long_hair": dict(label="长直发", mass=0.6, friction=0.4, bounce=0.0,
                      angular_damping=0.6, size=0.5,
                      joint_stiffness=0.6, joint_taper=0.5, joint_limit_deg=35),
    "curly_hair": dict(label="卷发", mass=0.4, friction=0.45, bounce=0.05,
                       angular_damping=0.85, size=0.45,
                       joint_stiffness=1.2, joint_taper=0.6, joint_limit_deg=25),
    "skirt": dict(label="百褶裙", mass=1.2, friction=0.6, bounce=0.0,
                  angular_damping=0.5, size=0.55,
                  joint_stiffness=0.8, joint_taper=0.3, joint_limit_deg=20),
    "cape": dict(label="披风", mass=0.9, friction=0.3, bounce=0.0,
                 angular_damping=0.4, size=0.6,
                 joint_stiffness=0.4, joint_taper=0.2, joint_limit_deg=50),
}

FEEL_ITEMS = [("custom", "自定义", "用手填的数值")] + \
             [(k, v["label"], "") for k, v in FEELS.items()]


def apply_feel(feel, params):
    """把预设里的参数覆盖到 params（不改 feel='custom'）。"""
    if feel in FEELS:
        merged = dict(params)
        for k, v in FEELS[feel].items():
            if k != "label":
                merged[k] = v
        return merged
    return params


def add_rigid_bodies(armature_name=None, preset="body_collision", rigid_type=TYPE_STATIC,
                     shape='CAPSULE', size=0.6, mass=1.0, friction=0.5, bounce=0.0,
                     linear_damping=0.04, angular_damping=0.1, group=0,
                     add_joints=False, joint_type="", collection="", clear_existing=True,
                     bind_bones=True, anchor_root=True,
                     joint_stiffness=0.5, joint_taper=0.4, joint_limit_deg=45.0):
    """给骨挂刚体。size 是**骨长倍数**（不是米）。"""
    arm = _find_arm(armature_name)
    if arm is None:
        return {"ok": False, "error": "没找到骨架"}

    picked, err = _picked_bones(arm, preset)
    if err:
        return {"ok": False, "error": err}

    root, created_root = ensure_mmd_root(arm)
    cleared = {"rigid_bodies": 0, "joints": 0, "constraints": 0}
    if clear_existing:
        cleared = clear_rigid_bodies(arm)
    before = {o.name for o in bpy.data.objects if getattr(o, "mmd_type", None) == 'RIGID_BODY'}

    _pose_mode(arm)
    bpy.ops.pose.select_all(action='DESELECT')
    for n in picked:
        arm.pose.bones[n].select = True
    size3 = (size, size, size)
    try:
        bpy.ops.mmd_tools.rigid_body_add(
            rigid_type=str(rigid_type), rigid_shape=shape, size=size3,
            mass=mass, friction=friction, bounce=bounce,
            linear_damping=linear_damping, angular_damping=angular_damping,
            collision_group_number=group)
    except Exception as exc:
        bpy.ops.object.mode_set(mode='OBJECT')
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    bpy.ops.object.mode_set(mode='OBJECT')

    bodies = [o for o in bpy.data.objects
              if getattr(o, "mmd_type", None) == 'RIGID_BODY' and o.name not in before]
    # 兜底：某些版本按骨名匹配更可靠
    if not bodies:
        bodies = [o for o in bpy.data.objects
                  if getattr(o, "mmd_type", None) == 'RIGID_BODY'
                  and str(o.mmd_rigid.bone) in picked]
    for o in bodies:
        rb = o.mmd_rigid
        rb.type = str(rigid_type)
        rb.shape = shape
        rb.size = size3
        rb.collision_group_number = group

    # 骨链：根节改静止体（锚定），其余动态；同组之间不互撞，避免胶囊重叠弹飞
    if preset in ("chain", "selected_chain"):
        picked_set = set(picked)
        for o in bodies:
            bone_name = str(o.mmd_rigid.bone)
            pb = arm.pose.bones.get(bone_name)
            is_root = (pb is None) or (pb.parent is None) or (pb.parent.name not in picked_set)
            if anchor_root and is_root:
                o.mmd_rigid.type = TYPE_STATIC
            mask = list(o.mmd_rigid.collision_group_mask)
            if 0 <= group < len(mask):
                mask[group] = True                  # mask = 不与之碰撞的组
            o.mmd_rigid.collision_group_mask = mask

    bound, bind_errors = 0, []
    if bind_bones:
        for o in bodies:
            try:
                if bind_bone_to_body(arm, o, o.mmd_rigid.type):
                    bound += 1
            except Exception as exc:
                bind_errors.append(f"{o.name}: {type(exc).__name__}")

    joints, joint_errors = 0, []
    want_joints = add_joints or preset in ("chain", "selected_chain")
    if want_joints:
        by_bone = {str(o.mmd_rigid.bone): o for o in bodies}
        for n in picked:
            pb = arm.pose.bones.get(n)
            if pb is None or pb.parent is None:
                continue
            parent = pb.parent.name
            if parent not in by_bone or n not in by_bone:
                continue
            bpy.ops.object.select_all(action='DESELECT')
            by_bone[parent].select_set(True)
            by_bone[n].select_set(True)
            bpy.context.view_layer.objects.active = by_bone[parent]
            try:
                bpy.ops.mmd_tools.joint_add()
                joints += 1
            except Exception as exc:
                joint_errors.append(f"{parent}→{n}: {type(exc).__name__}")
    if joints and joint_stiffness > 0:
        tune_joints(arm, joint_stiffness, joint_taper, joint_limit_deg)

    if joint_type:
        for o in bpy.data.objects:
            if getattr(o, "mmd_type", None) == 'JOINT' and hasattr(o.mmd_joint, "type"):
                try:
                    o.mmd_joint.type = joint_type
                except Exception:
                    pass

    if collection:
        col = bpy.data.collections.get(collection)
        if col is not None:
            for o in bodies:
                if o.name not in col.objects:
                    col.objects.link(o)

    return {"ok": True, "armature": arm.name, "root": root.name,
            "root_created": created_root, "preset": preset,
            "rigid_bodies": len(bodies), "joints": joints,
            "type": str(rigid_type), "shape": shape, "size_multiplier": size,
            "mass": mass, "friction": friction, "bounce": bounce,
            "collision_group": group,
            "bones": picked[:16], "bone_total": len(picked),
            "detail": [{"name": o.name, "bone": str(o.mmd_rigid.bone),
                        "shape": o.mmd_rigid.shape} for o in bodies[:16]],
            "joint_errors": joint_errors[:5], "cleared": cleared,
            "bound": bound, "bind_errors": bind_errors[:5],
            "anchored": sum(1 for o in bodies if str(o.mmd_rigid.type) == TYPE_STATIC),
            "self_collision_off": preset in ("chain", "selected_chain"),
            "joint_stiffness": joint_stiffness, "joint_taper": joint_taper,
            "joint_limit_deg": joint_limit_deg}


class RP_OT_add_physics(bpy.types.Operator):
    bl_idname = "rp.add_physics_mmd"
    bl_label = "加刚体（MMD 物理）"
    bl_description = ("给骨挂 MMD 刚体：自动补 MMD 模型根；"
                      "预设=身体碰撞体 / 只给选中骨 / 骨链（自动串关节）；"
                      "尺寸按骨长倍数，可设质量·摩擦·弹性·阻尼·碰撞组")
    bl_options = {'REGISTER', 'UNDO'}

    preset: bpy.props.EnumProperty(
        name="预设",
        items=[("body_collision", "身体碰撞体", "躯干+四肢的被动碰撞体，布料头发撞它"),
               ("selected", "只给选中的骨", "姿态模式里选好的骨"),
               ("chain", "选中骨 + 自动关节", "到姿态模式选一条骨链（头发/裙摆/尾巴）")],
        default="body_collision")
    rigid_type: bpy.props.EnumProperty(
        name="刚体类型",
        items=[(TYPE_STATIC, "静止（碰撞用）", "位置由骨决定，不参与物理"),
               (TYPE_DYNAMIC, "物理（受重力）", "骨跟着刚体走"),
               (TYPE_DYNAMIC_BONE, "物理+骨", "骨与刚体混合驱动")],
        default=TYPE_STATIC)
    shape: bpy.props.EnumProperty(
        name="形状", items=[("CAPSULE", "胶囊", ""), ("BOX", "方块", ""), ("SPHERE", "球", "")],
        default="CAPSULE")
    size: bpy.props.FloatProperty(name="尺寸（骨长倍数）", default=0.6, min=0.05, max=5.0,
                                 description="0.6 = 骨头长度的 60%")
    mass: bpy.props.FloatProperty(name="质量", default=1.0, min=0.001, max=100.0)
    friction: bpy.props.FloatProperty(name="摩擦", default=0.5, min=0.0, max=1.0)
    bounce: bpy.props.FloatProperty(name="弹性", default=0.0, min=0.0, max=1.0)
    linear_damping: bpy.props.FloatProperty(name="线阻尼", default=0.04, min=0.0, max=1.0)
    angular_damping: bpy.props.FloatProperty(name="角阻尼", default=0.1, min=0.0, max=1.0)
    group: bpy.props.IntProperty(name="碰撞组", default=0, min=0, max=15)
    add_joints: bpy.props.BoolProperty(name="补关节", default=False,
                                       description="按父骨→子骨成对建关节，让骨链能摆动")
    armature_name: bpy.props.StringProperty(name="骨架名", default="")
    collection: bpy.props.StringProperty(name="放进集合", default="")
    feel: bpy.props.EnumProperty(name="手感预设", items=FEEL_ITEMS, default="custom",
                                 description="选一个就覆盖下面的质量/阻尼/刚度等数值")
    joint_stiffness: bpy.props.FloatProperty(name="关节刚度", default=0.5, min=0.0, max=10.0,
                                            description="角弹簧刚度；0=不设，头发/裙摆 0.3~2")
    joint_taper: bpy.props.FloatProperty(name="逐节软化", default=0.4, min=0.0, max=1.0,
                                        description="越靠链尾越软的比例")
    joint_limit_deg: bpy.props.FloatProperty(name="每节摆角(°)", default=45.0, min=1.0, max=180.0)
    anchor_root: bpy.props.BoolProperty(name="锚定骨链根节", default=True,
                                        description="把每节链的第一节设成静止体，避免整条链掉下去")
    bind_bones: bpy.props.BoolProperty(name="联动骨骼", default=True,
                                       description="静止体跟骨走 / 物理体带动骨（不加则播时间轴看不到效果）")
    clear_existing: bpy.props.BoolProperty(name="先清空已有刚体/关节", default=True,
                                          description="同一骨架上再点一次时，先删掉旧的刚体与关节，避免叠加")

    def execute(self, context):
        params = apply_feel(self.feel, dict(
            size=self.size, mass=self.mass, friction=self.friction, bounce=self.bounce,
            linear_damping=self.linear_damping, angular_damping=self.angular_damping,
            joint_stiffness=self.joint_stiffness, joint_taper=self.joint_taper,
            joint_limit_deg=self.joint_limit_deg))
        rep = add_rigid_bodies(
            self.armature_name or None, self.preset, self.rigid_type, self.shape,
            params["size"], params["mass"], params["friction"], params["bounce"],
            params["linear_damping"], params["angular_damping"], self.group,
            self.add_joints, "", self.collection, self.clear_existing, self.bind_bones,
            self.anchor_root, params["joint_stiffness"], params["joint_taper"],
            params["joint_limit_deg"])
        rep["feel"] = self.feel
        if not rep.get("ok"):
            store(rep)
            self.report({'ERROR'}, rep.get("error", "加刚体失败"))
            return {'CANCELLED'}
        store(rep)
        extra = "（已自动建 MMD 模型根）" if rep.get("root_created") else ""
        self.report({'INFO'}, f"刚体 {rep['rigid_bodies']} 个，关节 {rep['joints']} 个{extra}")
        return {'FINISHED'}


CLASSES = (RP_OT_add_physics,)


# ---------------------------------------------------------------- 场景属性（面板用）
_PRESETS = [("body_collision", "身体碰撞体", "躯干+四肢的被动碰撞体"),
            ("selected", "选中骨", "姿态模式选好的骨"),
            ("chain", "选中骨链+关节", "头发/裙摆/尾巴这种骨链")]


def register_props():
    S = bpy.types.Scene
    S.rp_physics_preset = bpy.props.EnumProperty(name="预设", items=_PRESETS, default="body_collision")
    S.rp_physics_type = bpy.props.EnumProperty(
        name="类型",
        items=[(TYPE_STATIC, "静止", "碰撞用，不动"),
               (TYPE_DYNAMIC, "物理", "受重力"),
               (TYPE_DYNAMIC_BONE, "物理+骨", "混合驱动")],
        default=TYPE_STATIC)
    S.rp_physics_shape = bpy.props.EnumProperty(
        name="形状", items=[("CAPSULE", "胶囊", ""), ("BOX", "方块", ""), ("SPHERE", "球", "")],
        default="CAPSULE")
    S.rp_physics_size = bpy.props.FloatProperty(name="尺寸", default=0.6, min=0.05, max=5.0,
                                               description="骨长的倍数，0.6 = 60%")
    S.rp_physics_mass = bpy.props.FloatProperty(name="质量", default=1.0, min=0.001, max=100.0)
    S.rp_physics_friction = bpy.props.FloatProperty(name="摩擦", default=0.5, min=0.0, max=1.0)
    S.rp_physics_bounce = bpy.props.FloatProperty(name="弹性", default=0.0, min=0.0, max=1.0)
    S.rp_physics_group = bpy.props.IntProperty(name="碰撞组", default=0, min=0, max=15)
    S.rp_physics_joints = bpy.props.BoolProperty(name="补关节", default=True,
                                                description="父骨→子骨自动建关节")
    S.rp_physics_feel = bpy.props.EnumProperty(name="手感", items=FEEL_ITEMS, default="custom")
    S.rp_physics_stiffness = bpy.props.FloatProperty(name="关节刚度", default=0.5, min=0.0, max=10.0)
    S.rp_physics_taper = bpy.props.FloatProperty(name="逐节软化", default=0.4, min=0.0, max=1.0)
    S.rp_physics_limit = bpy.props.FloatProperty(name="每节摆角", default=45.0, min=1.0, max=180.0)
    S.rp_physics_anchor = bpy.props.BoolProperty(name="锚定根节", default=True,
                                                description="骨链第一节设静止体，防止整链掉落")
    S.rp_physics_bind = bpy.props.BoolProperty(name="联动骨骼", default=True,
                                               description="静止体跟骨 / 物理体带动骨")
    S.rp_physics_clear = bpy.props.BoolProperty(name="先清空", default=True,
                                                description="再点一次时先删掉旧的刚体与关节")


def unregister_props():
    for n in ("preset", "type", "shape", "size", "mass", "friction", "bounce", "group",
              "joints", "clear", "bind", "anchor", "stiffness", "taper", "limit", "feel"):
        if hasattr(bpy.types.Scene, "rp_physics_" + n):
            delattr(bpy.types.Scene, "rp_physics_" + n)
