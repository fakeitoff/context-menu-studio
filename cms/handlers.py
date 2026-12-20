"""经典 Shell 扩展处理器（shellex）扫描与屏蔽。

注册位置：HKCU/HKLM\\Software\\Classes\\<类型>\\shellex\\<HandlerType>\\<名称>，默认值为 CLSID。
屏蔽方式与 Win11 新式上下文菜单相同：写入 Shell Extensions\\Blocked 的 "{CLSID}" 值。
"""
from __future__ import annotations

import os
import re
from functools import lru_cache

import winreg

from . import journal, registry, shellutil
from .models import HandlerEntry

# (界面标签, Software\Classes 下的基类名)
HANDLER_BASES: list[tuple[str, str]] = [
    ("文件夹", "Directory"),
    ("文件夹背景", r"Directory\Background"),
    ("所有文件", "*"),
    ("所有文件系统对象", "AllFilesystemObjects"),
    ("桌面背景", "DesktopBackground"),
    ("驱动器", "Drive"),
    ("文件夹(通用)", "Folder"),
]

HANDLER_TYPES: dict[str, str] = {
    "ContextMenuHandlers": "上下文菜单扩展",
    "PropertySheetHandlers": "属性页扩展",
    "DragDropHandlers": "拖放扩展",
    "ColumnHandlers": "列扩展",
}

GUID_RE = re.compile(r"^\{?[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\}?$")


def normalize_clsid(raw: str) -> str | None:
    if not raw or not isinstance(raw, str) or not GUID_RE.match(raw.strip()):
        return None
    return "{" + raw.strip().strip("{}").upper() + "}"


@lru_cache(maxsize=1024)
def resolve_clsid(clsid: str) -> tuple[str, str]:
    """从 HKCR\\CLSID 解析 (友好名称, 组件路径)。"""
    name = ""
    component = ""
    item = registry.get_value("classes", f"CLSID\\{clsid}", "")
    if item and isinstance(item[0], str) and item[0].strip():
        name = item[0].strip()
        if name.startswith("@"):
            resolved = shellutil.resolve_mui(name)
            if not resolved.startswith("@"):
                name = resolved
        name = shellutil.clean_menu_text(name)
    for server in ("InprocServer32", "LocalServer32"):
        val = registry.get_value("classes", f"CLSID\\{clsid}\\{server}", "")
        if val and isinstance(val[0], str) and val[0].strip():
            component = os.path.expandvars(val[0].strip().strip('"'))
            break
    return name, component


def _extract_clsid(hive: str, key_path: str, key_name: str, reg=registry) -> str | None:
    """处理器键的 CLSID：默认值优先；否则键名本身是 GUID；再否则扫描其它值。"""
    item = reg.get_value(hive, key_path, "")
    if item and isinstance(item[0], str):
        clsid = normalize_clsid(item[0])
        if clsid:
            return clsid
    clsid = normalize_clsid(key_name)
    if clsid:
        return clsid
    for _, data, _ in reg.enum_values(hive, key_path):
        if isinstance(data, str):
            clsid = normalize_clsid(data)
            if clsid:
                return clsid
    return None


def scan_handlers(reg=registry) -> list[HandlerEntry]:
    """扫描所有经典 shellex 上下文菜单/属性页/拖放处理器（只读）。"""
    entries: list[HandlerEntry] = []
    for hive in ("user", "machine"):
        for base_label, base_class in HANDLER_BASES:
            shellex_root = r"Software\Classes" + "\\" + base_class + r"\shellex"
            for handler_type in reg.enum_subkeys(hive, shellex_root):
                type_label = HANDLER_TYPES.get(handler_type)
                if type_label is None:
                    continue
                type_path = shellex_root + "\\" + handler_type
                for raw_key_name in reg.enum_subkeys(hive, type_path):
                    key_path = type_path + "\\" + raw_key_name
                    clsid = _extract_clsid(hive, key_path, raw_key_name, reg)
                    if not clsid:
                        continue
                    cls_name, component = resolve_clsid(clsid)
                    display_name = raw_key_name.strip() or raw_key_name
                    if normalize_clsid(raw_key_name):
                        # 以 GUID 命名的键：用 CLSID 友好名替代裸 GUID
                        display_name = cls_name or "未注册名称的扩展"
                    entries.append(
                        HandlerEntry(
                            hive=hive,
                            base_label=base_label,
                            base_class=base_class,
                            handler_type=handler_type,
                            handler_type_label=type_label,
                            handler_name=display_name,
                            raw_key_name=raw_key_name,
                            key_path=key_path,
                            clsid=clsid,
                            clsid_name=cls_name,
                            component=component,
                        )
                    )

    for entry in entries:
        entry.blocked_user = (
            reg.get_value("user", registry.BLOCKED_KEY, entry.clsid) is not None
        )
        entry.blocked_machine = (
            reg.get_value("machine", registry.BLOCKED_KEY, entry.clsid) is not None
        )
    return entries


def set_handler_enabled(
    entry: HandlerEntry,
    enabled: bool,
    write_scope: str,
    jrn: journal.Journal | None = None,
    reg=registry,
) -> journal.Operation | None:
    """启用/屏蔽一个 Shell 扩展处理器并写入撤销日志。"""
    jrn = jrn or journal.Journal(reg=reg)
    changes: list[journal.ValueChange] = []
    clsid = entry.clsid

    if not enabled:
        if reg.get_value(write_scope, registry.BLOCKED_KEY, clsid) is None:
            changes.append(
                journal.make_change(
                    write_scope,
                    registry.BLOCKED_KEY,
                    clsid,
                    True,
                    "",
                    winreg.REG_SZ,
                    reg=reg,
                )
            )
    else:
        for scope in ("user", "machine"):
            if reg.get_value(scope, registry.BLOCKED_KEY, clsid) is not None:
                changes.append(
                    journal.make_change(scope, registry.BLOCKED_KEY, clsid, False, reg=reg)
                )

    if not changes:
        return None

    scope_note = f"作用域：{registry.SCOPE_LABELS[write_scope]}" if not enabled else "取消屏蔽"
    title = ("启用" if enabled else "屏蔽") + f"Shell 扩展：{entry.handler_name}（{entry.handler_type_label}）"
    detail = (
        f"CLSID {clsid} · 位置 {entry.base_label} · {scope_note}。"
        "屏蔽以 CLSID 为单位，会同时影响该扩展的所有注册位置；重启资源管理器后生效。"
    )
    return jrn.apply(title, detail, changes)


def copy_handler_to_scope(
    entry: HandlerEntry,
    target_scope: str,
    jrn: journal.Journal,
    hide_original: bool = False,
    reg=registry,
) -> journal.Operation | None:
    """将 Shell 扩展处理器注册复制到目标作用域（实验性功能）。

    target_scope: "user"（复制到 HKCU）或 "machine"（复制到 HKLM，需管理员）
    hide_original: 在原位置写入 Blocked 隐藏原项（需对应权限）
    """
    # 构建目标键路径（去掉 hive 前缀 Software\Classes\，加上目标 hive）
    rel_path = entry.key_path  # 例如 Software\Classes\Directory\shellex\ContextMenuHandlers\XXX
    if reg.key_exists(target_scope, rel_path):
        raise ValueError(f"目标位置已存在同名注册表项：{'HKCU' if target_scope == 'user' else 'HKLM'}\\{rel_path}")

    key_changes = []
    changes = []
    new_key_path = rel_path

    # 快照原键并创建到目标作用域
    snapshot = reg.export_key_tree(entry.hive, rel_path)
    if snapshot is None:
        raise ValueError(f"无法读取原键树：{entry.hive}:{rel_path}")
    key_changes.append(journal.KeyChange(target_scope, new_key_path, False, True))

    # 遍历原键树，在目标作用域写入所有值
    _copy_tree_values(entry.hive, rel_path, target_scope, new_key_path, snapshot, changes, reg)

    # 可选：在原位置写入 Blocked（隐藏原项）
    if hide_original:
        blocked_key = rf"Software\Microsoft\Windows\CurrentVersion\Shell Extensions\Blocked"
        cur = reg.get_value(entry.hive, blocked_key, entry.clsid)
        if cur is None:
            changes.append(journal.make_change(entry.hive, blocked_key, entry.clsid, True, "", winreg.REG_SZ, reg=reg))

    title = f"迁移 Shell 扩展：{entry.handler_name}"
    scope_label = "当前用户" if target_scope == "user" else "所有用户"
    detail = (
        f"来源：{'HKCU' if entry.hive == 'user' else 'HKLM'}\\{rel_path}\n"
        f"目标：{'HKCU' if target_scope == 'user' else 'HKLM'}\\{new_key_path}"
        + ("\n原位置已写入 Blocked" if hide_original else "")
    )
    op = jrn.apply(title, detail, changes, key_changes)
    return op


def _copy_tree_values(
    src_hive: str, src_path: str,
    dst_hive: str, dst_path: str,
    snapshot: dict,
    changes: list,
    reg=registry,
) -> None:
    """递归复制键树值到目标作用域。"""
    for name, typ, data in snapshot.get("values", []):
        changes.append(journal.make_change(dst_hive, dst_path, name, True, data, typ, reg=reg))
    for sub_name, sub_tree in snapshot.get("subkeys", {}).items():
        sub_dst = dst_path + "\\" + sub_name
        _copy_tree_values(src_hive, src_path + "\\" + sub_name, dst_hive, sub_dst, sub_tree, changes, reg)
