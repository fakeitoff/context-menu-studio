"""调整经典上下文菜单项的作用范围：复制到新位置（HKCU），可选隐藏原位置。

设计原则（与整体安全策略一致）：
  - 不直接删除 / 移动原注册表项；新位置只在用户级 HKCU 创建键树；
  - 原位置默认以 LegacyDisable 隐藏（可取消勾选），撤销时自动清理；
  - 若原项在系统级 HKLM，隐藏需要管理员权限；新副本始终写到 HKCU，优先于系统项生效；
  - “文件夹背景 / 桌面背景”与普通位置之间的命令占位符 %V ↔ %1 可自动调整。
"""
from __future__ import annotations

import copy

import winreg

from . import custom, journal, registry
from .models import ClassicVerbEntry

CLASSES_ROOT = custom.CLASSES_ROOT


def _convert_command(text: str, source_bg: bool, target_bg: bool) -> str:
    if source_bg == target_bg:
        return text
    if source_bg and not target_bg:
        return text.replace("%V", "%1")
    return text.replace("%1", "%V")


def convert_command(text: str, source_bg: bool, target_bg: bool) -> str:
    return _convert_command(text, source_bg, target_bg)


def preview_converted_command(
    command: str, source_label: str, target_rel: str, adjust: bool = True
) -> str:
    """给对话框展示：按源位置标签与目标相对路径预览占位符调整后的命令。"""
    if not adjust or not command:
        return command
    source_bg = source_label in ("文件夹背景", "桌面背景")
    target_bg = target_rel in ("Directory\\Background\\shell", "DesktopBackground\\shell")
    return _convert_command(command, source_bg, target_bg)


def _convert_tree_commands(tree: dict, source_bg: bool, target_bg: bool) -> None:
    """只修改 command 子键（及其内部）的字符串值中的占位符，避免误改 Icon / 名称。"""
    subkeys = tree.setdefault("subkeys", {})
    for sub_name, sub_tree in subkeys.items():
        if sub_name.lower() == "command":
            for value in sub_tree.get("values", []):
                if isinstance(value[2], str):
                    value[2] = _convert_command(value[2], source_bg, target_bg)
        _convert_tree_commands(sub_tree, source_bg, target_bg)


def _flatten_tree(
    changes: list[journal.ValueChange],
    hive: str,
    key_path: str,
    tree: dict,
    reg,
) -> None:
    for name, reg_type, data in tree.get("values", []):
        changes.append(
            journal.make_change(hive, key_path, name, True, data, reg_type, reg=reg)
        )
    for sub_name, sub_tree in tree.get("subkeys", {}).items():
        _flatten_tree(changes, hive, key_path + "\\" + sub_name, sub_tree, reg)


def copy_verb_to_scope(
    entry: ClassicVerbEntry,
    target_label: str,
    jrn: journal.Journal,
    ext: str = "",
    hide_original: bool = True,
    adjust_placeholders: bool = True,
    reg=registry,
) -> journal.Operation:
    """把经典菜单项复制到目标作用范围（HKCU），可选隐藏原位置。"""
    if entry.depth > 0:
        raise ValueError("子菜单项不支持直接调整作用范围")
    if entry.is_custom:
        raise ValueError("自定义菜单项请使用「编辑」修改作用范围")
    label, rel = custom.resolve_scope(target_label, ext)
    new_key_path = f"{CLASSES_ROOT}\\{rel}\\{entry.verb_key}"
    if new_key_path == entry.key_path:
        raise ValueError("目标位置与当前位置相同")

    snapshot = reg.export_key_tree(entry.hive, entry.key_path)
    if snapshot is None:
        raise ValueError("源注册表项已不存在")
    if reg.key_exists("user", new_key_path):
        raise ValueError(f"目标位置已存在同名注册表项：HKCU\\{new_key_path}")

    clone = copy.deepcopy(snapshot)
    # 新位置应默认“启用”，不复制原位置的隐藏标记
    clone["values"] = [
        v for v in clone.get("values", []) if str(v[0]).lower() not in ("legacydisable", "programmaticaccessonly")
    ]
    source_bg = entry.location_label in ("文件夹背景", "桌面背景")
    target_bg = rel in ("Directory\\Background\\shell", "DesktopBackground\\shell")
    if adjust_placeholders and source_bg != target_bg:
        _convert_tree_commands(clone, source_bg, target_bg)

    changes: list[journal.ValueChange] = []
    _flatten_tree(changes, "user", new_key_path, clone, reg)

    key_changes = [journal.KeyChange("user", new_key_path, False, True)]
    extra_notes: list[str] = []
    if hide_original:
        current = reg.get_value(entry.hive, entry.key_path, "LegacyDisable")
        if current is None:
            changes.append(
                journal.make_change(
                    entry.hive,
                    entry.key_path,
                    "LegacyDisable",
                    True,
                    "",
                    winreg.REG_SZ,
                    reg=reg,
                )
            )
            extra_notes.append("原位置写入 LegacyDisable 隐藏")
            if entry.hive == "machine":
                extra_notes.append("原项位于系统级 HKLM，隐藏需要管理员权限")
        else:
            extra_notes.append("原位置原本已禁用")
    else:
        extra_notes.append("保留原位置（新旧位置同时生效）")
    if adjust_placeholders and source_bg != target_bg:
        extra_notes.append("命令占位符已自动调整（%V ↔ %1）")

    title = f"调整作用范围：{entry.display_name}"
    detail = (
        f"{entry.location_label} → {label} · 新位置：HKCU\\{new_key_path} · "
        + "；".join(extra_notes)
    )
    op = jrn.apply(title, detail, changes, key_changes)
    assert op is not None
    return op
