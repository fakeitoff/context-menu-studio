"""注册表读写封装：统一 64 位视图，提供便于日志记录的原值读取/写入接口。"""
from __future__ import annotations

import winreg
from typing import Any

# "classes" 仅用于读取（HKCR 是合并视图），写入只使用 user / machine。
HIVES = {
    "user": winreg.HKEY_CURRENT_USER,
    "machine": winreg.HKEY_LOCAL_MACHINE,
    "classes": winreg.HKEY_CLASSES_ROOT,
}
SCOPE_LABELS = {"user": "当前用户", "machine": "所有用户"}
WOW64 = winreg.KEY_WOW64_64KEY

# Windows 官方用于屏蔽 shell 扩展 / Win11 打包上下文菜单项的列表。
BLOCKED_KEY = r"Software\Microsoft\Windows\CurrentVersion\Shell Extensions\Blocked"

REG_TYPE_NAMES = {
    winreg.REG_SZ: "REG_SZ",
    winreg.REG_EXPAND_SZ: "REG_EXPAND_SZ",
    winreg.REG_DWORD: "REG_DWORD",
    winreg.REG_BINARY: "REG_BINARY",
    winreg.REG_MULTI_SZ: "REG_MULTI_SZ",
    winreg.REG_QWORD: "REG_QWORD",
}


def enum_subkeys(hive: str, path: str) -> list[str]:
    """枚举子键名；键不存在或无权限时返回空列表。"""
    result: list[str] = []
    try:
        with winreg.OpenKey(HIVES[hive], path, 0, winreg.KEY_READ | WOW64) as key:
            index = 0
            while True:
                try:
                    result.append(winreg.EnumKey(key, index))
                    index += 1
                except OSError:
                    break
    except OSError:
        return []
    return result


def get_value(hive: str, path: str, name: str = "") -> tuple[Any, int] | None:
    """读取值，返回 (data, type)；不存在时返回 None。name 为空串表示默认值。"""
    try:
        with winreg.OpenKey(HIVES[hive], path, 0, winreg.KEY_READ | WOW64) as key:
            data, reg_type = winreg.QueryValueEx(key, name)
            return data, reg_type
    except OSError:
        return None


def has_value(hive: str, path: str, name: str) -> bool:
    return get_value(hive, path, name) is not None


def enum_values(hive: str, path: str) -> list[tuple[str, Any, int]]:
    """枚举一个键下的全部值：(name, data, type)。"""
    result: list[tuple[str, Any, int]] = []
    try:
        with winreg.OpenKey(HIVES[hive], path, 0, winreg.KEY_READ | WOW64) as key:
            index = 0
            while True:
                try:
                    name, data, reg_type = winreg.EnumValue(key, index)
                    result.append((name, data, reg_type))
                    index += 1
                except OSError:
                    break
    except OSError:
        return []
    return result


def key_exists(hive: str, path: str) -> bool:
    try:
        with winreg.OpenKey(HIVES[hive], path, 0, winreg.KEY_READ | WOW64):
            return True
    except OSError:
        return False


def set_value(hive: str, path: str, name: str, data: Any, reg_type: int = winreg.REG_SZ) -> None:
    """写入/新建值；父键不存在时自动创建。权限不足会抛出 PermissionError。"""
    if hive not in ("user", "machine"):
        raise ValueError("只允许写入 HKCU 或 HKLM")
    with winreg.CreateKeyEx(HIVES[hive], path, 0, winreg.KEY_SET_VALUE | WOW64) as key:
        winreg.SetValueEx(key, name, 0, reg_type, data)


def delete_value(hive: str, path: str, name: str) -> None:
    """删除值；值或键不存在时静默忽略。"""
    if hive not in ("user", "machine"):
        raise ValueError("只允许写入 HKCU 或 HKLM")
    try:
        with winreg.OpenKey(HIVES[hive], path, 0, winreg.KEY_SET_VALUE | WOW64) as key:
            winreg.DeleteValue(key, name)
    except FileNotFoundError:
        pass


def set_value_state(
    hive: str,
    path: str,
    name: str,
    exists: bool,
    data: Any = None,
    reg_type: int | None = None,
) -> None:
    """按“存在/不存在”设置一个值，供撤销日志复用。"""
    if exists:
        set_value(hive, path, name, data if data is not None else "", reg_type or winreg.REG_SZ)
    else:
        delete_value(hive, path, name)


# ---------- 键树快照 / 删除 / 恢复（仅用于本工具创建的自定义项与作用域副本） ----------
def export_key_tree(hive: str, path: str) -> dict[str, Any] | None:
    """导出整个键树为可 JSON 序列化的快照：{"values": [[name,type,data]...], "subkeys": {...}}。"""
    if not key_exists(hive, path):
        return None
    values = [
        [name, reg_type, data] for name, data, reg_type in enum_values(hive, path)
    ]
    subkeys: dict[str, Any] = {}
    for sub in enum_subkeys(hive, path):
        tree = export_key_tree(hive, path + "\\" + sub)
        if tree is not None:
            subkeys[sub] = tree
    return {"values": values, "subkeys": subkeys}


def delete_key_tree(hive: str, path: str) -> None:
    """递归删除一个键树；不存在的键静默忽略。只应用于本工具创建/已快照备份的自定义键。"""
    if hive not in ("user", "machine"):
        raise ValueError("只允许操作 HKCU 或 HKLM")
    if not key_exists(hive, path):
        return
    for sub in enum_subkeys(hive, path):
        delete_key_tree(hive, path + "\\" + sub)
    parent, _, name = path.rpartition("\\")
    if not name:
        raise ValueError("拒绝删除根键")
    try:
        with winreg.OpenKey(HIVES[hive], parent, 0, winreg.KEY_WRITE | WOW64) as parent_key:
            winreg.DeleteKey(parent_key, name)
    except FileNotFoundError:
        pass


def restore_key_tree(hive: str, path: str, snapshot: dict[str, Any] | None) -> None:
    """按 export_key_tree 的快照恢复键树（自动重建键、值与子键）。"""
    if not snapshot:
        return
    if hive not in ("user", "machine"):
        raise ValueError("只允许操作 HKCU 或 HKLM")
    with winreg.CreateKeyEx(
        HIVES[hive], path, 0, winreg.KEY_SET_VALUE | winreg.KEY_CREATE_SUB_KEY | WOW64
    ) as key:
        for name, reg_type, data in snapshot.get("values", []):
            winreg.SetValueEx(key, name, 0, reg_type, data)
    for sub, tree in snapshot.get("subkeys", {}).items():
        restore_key_tree(hive, path + "\\" + sub, tree)
