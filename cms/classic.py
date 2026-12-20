"""经典上下文菜单项（shell\\verb）扫描与启停。

经典上下文菜单位于 HKCU/HKLM\\Software\\Classes\\<类型>\\shell\\<动词>：
  - 文件夹、文件夹背景、所有文件、所有文件系统对象、桌面背景、驱动器、文件夹(通用)
  - 支持一层子菜单（<动词>\\shell\\<子动词>）
  - 禁用方式：在动词键写入空字符串值 LegacyDisable（系统隐藏该菜单项，不删键）
  - 启用方式：删除 LegacyDisable 与 ProgrammaticAccessOnly
"""
from __future__ import annotations

import winreg

from . import journal, registry, shellutil
from .models import ClassicVerbEntry

# (界面标签, Software\Classes 下的相对路径)
CLASSIC_LOCATIONS: list[tuple[str, str]] = [
    ("文件夹", r"Directory\shell"),
    ("文件夹背景", r"Directory\Background\shell"),
    ("所有文件", r"*\shell"),
    ("所有文件系统对象", r"AllFilesystemObjects\shell"),
    ("桌面背景", r"DesktopBackground\shell"),
    ("驱动器", r"Drive\shell"),
    ("文件夹(通用)", r"Folder\shell"),
]

MAX_DEPTH = 2  # 0=一级菜单，1=二级子菜单内部项，2=三级子菜单内部项


def _read_menu_name(hive: str, key_path: str, verb_key: str, reg=registry) -> tuple[str, str]:
    """返回 (展示文字, 原始文字)。优先 MUIVerb，其次默认值，再回退到键名。"""
    raw = ""
    for value_name in ("MUIVerb", ""):
        item = reg.get_value(hive, key_path, value_name)
        if item is None:
            continue
        data = item[0]
        if not isinstance(data, str) or not data.strip():
            continue
        candidate = data.strip()
        if candidate.startswith("@"):
            resolved = shellutil.resolve_mui(candidate)
            if resolved.startswith("@"):
                # 资源解析失败（DLL 不存在等），继续尝试下一个值
                raw = raw or candidate
                continue
            raw = candidate
            return shellutil.clean_menu_text(resolved), raw
        raw = candidate
        return shellutil.clean_menu_text(candidate), raw

    display = verb_key.strip() or verb_key
    return display, raw


def _read_command(hive: str, key_path: str, reg=registry) -> str:
    item = reg.get_value(hive, key_path + r"\command", "")
    if item and isinstance(item[0], str):
        return item[0].strip()
    return ""


def _walk_verb(
    hive: str,
    location_label: str,
    key_path: str,
    verb_key: str,
    prefix: str,
    depth: int,
    out: list[ClassicVerbEntry],
    reg=registry,
    parent_key_path: str = "",
) -> None:
    name, raw = _read_menu_name(hive, key_path, verb_key, reg)
    display = f"{prefix} › {name}" if prefix else name
    sub_shell = key_path + r"\shell"
    children = reg.enum_subkeys(hive, sub_shell) if depth < MAX_DEPTH else []

    out.append(
        ClassicVerbEntry(
            hive=hive,
            location_label=location_label,
            key_path=key_path,
            verb_key=verb_key,
            display_name=display,
            raw_name=raw,
            command=_read_command(hive, key_path, reg),
            legacy_disable=reg.get_value(hive, key_path, "LegacyDisable") is not None,
            programmatic_only=(
                reg.get_value(hive, key_path, "ProgrammaticAccessOnly") is not None
            ),
            extended=reg.get_value(hive, key_path, "Extended") is not None,
            applies_to=_applies_to(hive, key_path, reg),
            has_shield=reg.get_value(hive, key_path, "HasLUAShield") is not None,
            has_subverbs=bool(children),
            depth=depth,
            icon=_read_icon(hive, key_path, reg),
            parent_key_path=parent_key_path,
            position=_read_position(hive, key_path, reg),
            command_flags=_read_command_flags(hive, key_path, reg),
        )
    )

    for child in children:
        _walk_verb(
            hive,
            location_label,
            sub_shell + "\\" + child,
            child,
            display if depth == 0 else prefix + " › " + name,
            depth + 1,
            out,
            reg,
            parent_key_path=key_path,
        )


def _applies_to(hive: str, key_path: str, reg=registry) -> str:
    item = reg.get_value(hive, key_path, "AppliesTo")
    if item and isinstance(item[0], str):
        return item[0].strip()
    return ""


def _read_icon(hive: str, key_path: str, reg=registry) -> str:
    item = reg.get_value(hive, key_path, "Icon")
    if item and isinstance(item[0], str):
        return item[0].strip()
    return ""


def _read_position(hive: str, key_path: str, reg=registry) -> str:
    item = reg.get_value(hive, key_path, "Position")
    if item and isinstance(item[0], str):
        return item[0].strip()
    return ""


def _read_command_flags(hive: str, key_path: str, reg=registry) -> int:
    item = reg.get_value(hive, key_path, "CommandFlags")
    if item and isinstance(item[0], int):
        return item[0]
    return 0


def scan_verbs(reg=registry) -> list[ClassicVerbEntry]:
    """扫描所有经典 shell 动词（只读）。"""
    entries: list[ClassicVerbEntry] = []
    for hive in ("user", "machine"):
        for label, rel in CLASSIC_LOCATIONS:
            shell_root = r"Software\Classes" + "\\" + rel
            for verb_key in reg.enum_subkeys(hive, shell_root):
                _walk_verb(
                    hive,
                    label,
                    shell_root + "\\" + verb_key,
                    verb_key,
                    "",
                    0,
                    entries,
                    reg,
                )
    return entries


def set_verb_enabled(
    entry: ClassicVerbEntry,
    enabled: bool,
    jrn: journal.Journal | None = None,
    reg=registry,
) -> journal.Operation | None:
    """启用/禁用经典上下文菜单项并记录原值。"""
    jrn = jrn or journal.Journal(reg=reg)
    hive, key_path = entry.hive, entry.key_path
    changes: list[journal.ValueChange] = []

    if enabled:
        # 清理所有会让菜单项隐藏的标记，恢复到“正常显示”。
        for value_name in ("LegacyDisable", "ProgrammaticAccessOnly"):
            if reg.get_value(hive, key_path, value_name) is not None:
                changes.append(journal.make_change(hive, key_path, value_name, False, reg=reg))
    else:
        if reg.get_value(hive, key_path, "LegacyDisable") is None:
            if reg.get_value(hive, key_path, "ProgrammaticAccessOnly") is not None:
                # 已因 PAO 隐藏，无需再写 LegacyDisable
                return None
            changes.append(
                journal.make_change(
                    hive, key_path, "LegacyDisable", True, "", winreg.REG_SZ, reg=reg
                )
            )

    if not changes:
        return None

    root_name = "HKEY_CURRENT_USER" if hive == "user" else "HKEY_LOCAL_MACHINE"
    scope_label = registry.SCOPE_LABELS[hive]
    title = ("启用" if enabled else "禁用") + f"经典上下文菜单：{entry.display_name}（{entry.location_label}）"
    detail = f"{root_name}\\{key_path} · 作用域：{scope_label}。重启资源管理器后生效。"
    return jrn.apply(title, detail, changes)
