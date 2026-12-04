# -*- coding: utf-8 -*-
"""ops/base.py —— 所有 Operator 共用的执行与回报封装。

约定（三层工具链的"契约"）：
    * 每个 Operator 只调用 pipeline 里的**纯函数**，自身不含业务逻辑；
    * 结果统一序列化成 JSON，写到 Scene.rp_last_json，并在控制台打印一行
      `RP_RESULT {json}`，MCP 侧只需抓这一行即可拿到结构化结果；
    * 失败不抛异常吞掉流程，而是 report + 返回 CANCELLED。
"""

import json
import traceback

import bpy


def store(result):
    """把结果挂到场景上，面板与 MCP 都能读。"""
    try:
        bpy.context.scene["rp_last_json"] = json.dumps(result, ensure_ascii=False)
    except Exception:
        pass
    print("RP_RESULT " + json.dumps(result, ensure_ascii=False))
    return result


def execute(op, fn, label=None, **kwargs):
    """统一执行壳：op=Operator 实例，fn=纯函数。"""
    label = label or op.bl_label
    try:
        result = fn(**kwargs)
    except Exception as exc:
        result = {"ok": False, "error": f"{type(exc).__name__}: {exc}",
                  "traceback": traceback.format_exc()[-1200:]}
        op.report({'ERROR'}, f"{label} 失败：{type(exc).__name__}: {exc}")
        store(result)
        return {'CANCELLED'}

    # 工具箱里不少函数返回字符串（路径）或 None；统一包一层，保证 AI 侧永远是对象
    if not isinstance(result, dict):
        result = {"ok": result is not None,
                  "value": result if isinstance(result, (str, int, float, bool)) else str(result)}
    store(result)
    ok = True if not isinstance(result, dict) else bool(result.get("ok", True))
    if ok:
        op.report({'INFO'}, f"{label} 完成")
        return {'FINISHED'}
    op.report({'WARNING'}, f"{label} 有未通过项，详见控制台 RP_RESULT")
    return {'FINISHED'}


class RP_BaseOperator:
    """混入类：给所有算子提供统一的 invoke/execute 习惯。"""

    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return True
