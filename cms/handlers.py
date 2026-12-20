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
