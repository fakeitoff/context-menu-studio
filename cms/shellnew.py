"""新建菜单（ShellNew）管理：列出/禁用/启用注册表 ShellNew 项。"""
from __future__ import annotations

from dataclasses import dataclass

from . import journal, registry


@dataclass
class ShellNewEntry:
    hive: str
    ext: str
    key_path: str
    values: dict
    display: str


def scan_shellnew(reg=registry) -> list[ShellNewEntry]:
    entries = []
    for hive in ("user", "machine"):
        try:
            exts = reg.enum_subkeys(hive, "Software\\Classes")
        except Exception:
            continue
        for ext in exts:
            if not ext.startswith("."):
                continue
            sn_path = f"Software\\Classes\\{ext}\\ShellNew"
            if not reg.key_exists(hive, sn_path):
                continue
            vals = {}
            for name, data, _typ in reg.enum_values(hive, sn_path):
                vals[name] = str(data) if data is not None else ""
            entries.append(ShellNewEntry(hive=hive, ext=ext, key_path=sn_path, values=vals, display=ext))
    entries.sort(key=lambda e: (e.hive, e.ext))
    return entries


def disable_shellnew(entry, jrn, reg=registry):
    if not reg.key_exists(entry.hive, entry.key_path):
        raise ValueError("ShellNew 项已不存在")
    kc = [journal.KeyChange(entry.hive, entry.key_path, True, False)]
    op = jrn.apply(f"禁用新建菜单：{entry.ext}", f"已删除 {entry.hive}:{entry.key_path}", [], kc)
    return op


def enable_shellnew(entry, jrn, reg=registry):
    for op in reversed(jrn.ops):
        for kc in op.key_changes:
            if kc.key == entry.key_path and kc.hive == entry.hive and kc.existed_before and kc.snapshot:
                if reg.key_exists(entry.hive, entry.key_path):
                    raise ValueError("ShellNew 项已存在")
                jrn.undo(op.id)
                return op
    raise ValueError("未找到该 ShellNew 项的禁用记录，无法自动恢复。")
