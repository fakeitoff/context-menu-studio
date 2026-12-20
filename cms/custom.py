"""自定义经典上下文菜单项：创建、编辑、删除（全部经统一撤销日志，可逆）。

注册表位置（用户级 HKCU）：
  HKCU\\Software\\Classes\\<作用范围>\\shell\\CMS_<8位十六进制>
      (默认) / MUIVerb = 菜单名称
      Icon / Extended / HasLUAShield（按需）
      command\\(默认) = 执行命令
所有项键名以 CMS_ 开头，工具据此识别“自定义项”；删除时保留完整键树快照，撤销可完整恢复。
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass

import winreg

from . import journal, registry
from .models import CUSTOM_VERB_RE, ClassicVerbEntry

CLASSES_ROOT = r"Software\Classes"
EXT_SCOPE_LABEL = "指定扩展名（如 .pdf）"

# (界面标签, Software\Classes 下的相对路径)
SCOPES: list[tuple[str, str]] = [
    ("所有文件", r"*\shell"),
    ("文件夹", r"Directory\shell"),
    ("文件夹背景", r"Directory\Background\shell"),
    ("桌面背景", r"DesktopBackground\shell"),
    ("驱动器", r"Drive\shell"),
    ("所有文件系统对象", r"AllFilesystemObjects\shell"),
    ("文件夹（通用）", r"Folder\shell"),
]
SCOPE_MAP = dict(SCOPES)
EXT_RE = re.compile(r"^\.[A-Za-z0-9][A-Za-z0-9._+-]*$")

TEMPLATES: list[dict] = [
    {
        "label": "（不使用模板，手动填写）",
        "name": "",
        "scope": "",
        "ext": "",
        "command": "",
        "icon": "",
        "extended": False,
        "shield": False,
    },
    {
        "label": "在此处打开管理员命令提示符",
        "name": "在此处打开管理员命令提示符",
        "scope": "文件夹背景",
        "ext": "",
        "command": "powershell.exe -NoProfile -WindowStyle Hidden -Command "
        "\"Start-Process cmd.exe -Verb RunAs -WorkingDirectory '%V'\"",
        "icon": r"%SystemRoot%\System32\cmd.exe,0",
        "extended": False,
        "shield": False,
    },
    {
        "label": "在此处打开管理员 PowerShell",
        "name": "在此处打开管理员 PowerShell",
        "scope": "文件夹背景",
        "ext": "",
        "command": "powershell.exe -NoProfile -WindowStyle Hidden -Command "
        "\"Start-Process powershell.exe -Verb RunAs -WorkingDirectory '%V'\"",
        "icon": r"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe,0",
        "extended": False,
        "shield": False,
    },
    {
        "label": "在此处打开 Windows Terminal",
        "name": "在此处打开 Windows Terminal",
        "scope": "文件夹背景",
        "ext": "",
        "command": 'wt.exe -d "%V"',
        "icon": "wt.exe,0",
        "extended": False,
        "shield": False,
    },
    {
        "label": "复制完整路径（文件 / 文件夹）",
        "name": "复制完整路径",
        "scope": "所有文件系统对象",
        "ext": "",
        "command": "powershell.exe -NoProfile -WindowStyle Hidden -Command "
        "\"Set-Clipboard -Value '%1'\"",
        "icon": r"%SystemRoot%\System32\shell32.dll,25",
        "extended": False,
        "shield": False,
    },
    {
        "label": "用记事本打开（文件）",
        "name": "用记事本打开",
        "scope": "所有文件",
        "ext": "",
        "command": 'notepad.exe "%1"',
        "icon": "notepad.exe,0",
        "extended": False,
        "shield": False,
    },
    {
        "label": "用指定程序打开（文件，需自行改路径）",
        "name": "用指定程序打开",
        "scope": "所有文件",
        "ext": "",
        "command": '"C:\\Path\\To\\Program.exe" "%1"',
        "icon": "",
        "extended": False,
        "shield": False,
    },
]


@dataclass
class CustomItem:
    verb_key: str  # CMS_ 开头
    base_rel: str  # 例如 Directory\Background\shell
    name: str
    command: str
    icon: str = ""
    extended: bool = False
    shield: bool = False

    @property
    def key_path(self) -> str:
        return f"{CLASSES_ROOT}\\{self.base_rel}\\{self.verb_key}"

    @property
    def scope_label(self) -> str:
        return describe_scope(self.base_rel)


def normalize_ext(ext: str) -> str:
    text = (ext or "").strip().lower()
    if not text:
        raise ValueError("请填写扩展名，例如 .pdf 或 .txt")
    if not text.startswith("."):
        text = "." + text
    if not EXT_RE.match(text):
        raise ValueError("扩展名格式不正确：应以字母/数字开头，例如 .pdf、.tar.gz")
    return text


def resolve_scope(label: str, ext: str = "") -> tuple[str, str]:
    """根据界面标签与（可选）扩展名返回 (显示标签, 相对路径)。"""
    if label == EXT_SCOPE_LABEL:
        ext_norm = normalize_ext(ext)
        return f"扩展名 {ext_norm}", f"SystemFileAssociations\\{ext_norm}\\shell"
    rel = SCOPE_MAP.get(label)
    if rel is None:
        raise ValueError(f"未知作用范围：{label}")
    return label, rel


def describe_scope(base_rel: str) -> str:
    for label, rel in SCOPES:
        if rel == base_rel:
            return label
    prefix = "SystemFileAssociations\\"
    if base_rel.startswith(prefix) and base_rel.endswith("\\shell"):
        ext = base_rel[len(prefix) : -len("\\shell")]
        if ext:
            return f"扩展名 {ext}"
    return base_rel


def generate_verb_key(base_rel: str, reg=registry) -> str:
    base = f"{CLASSES_ROOT}\\{base_rel}"
    for _ in range(64):
        key = "CMS_" + uuid.uuid4().hex[:8]
        if not reg.key_exists("user", f"{base}\\{key}"):
            return key
    raise RuntimeError("无法生成唯一自定义项键名")


def validate_item(base_rel: str, name: str, command: str, icon: str = "") -> list[str]:
    errors: list[str] = []
    if not (base_rel or "").strip():
        errors.append("作用范围不能为空")
    clean_name = (name or "").strip()
    if not clean_name:
        errors.append("菜单名称不能为空")
    elif any(ch in clean_name for ch in "\r\n"):
        errors.append("菜单名称不能包含换行符")
    if not (command or "").strip():
        errors.append("执行命令不能为空")
    elif any(ch in command for ch in "\r\n"):
        errors.append("执行命令不能包含换行符（一行写完）")
    if icon and any(ch in icon for ch in "\r\n"):
        errors.append("图标路径格式不正确")
    return errors


def item_from_entry(entry: ClassicVerbEntry) -> CustomItem | None:
    """把扫描到的经典项还原为 CustomItem（仅限本工具创建的自定义项）。"""
    if not entry.is_custom or entry.depth > 0:
        return None
    prefix = CLASSES_ROOT + "\\"
    if not entry.key_path.startswith(prefix):
        return None
    suffix = "\\" + entry.verb_key
    if not entry.key_path.endswith(suffix):
        return None
    base_rel = entry.key_path[len(prefix) : -len(suffix)]
    name = entry.raw_name if entry.raw_name and not entry.raw_name.startswith("@") else entry.display_name
    return CustomItem(
        verb_key=entry.verb_key,
        base_rel=base_rel,
        name=name,
        command=entry.command,
        icon=entry.icon,
        extended=entry.extended,
        shield=entry.has_shield,
    )


def _desired_values(item: CustomItem) -> dict[str, str | None]:
    values: dict[str, str | None] = {
        "": item.name,
        "MUIVerb": item.name,
        "Icon": item.icon or None,
        "Extended": "" if item.extended else None,
        "HasLUAShield": "" if item.shield else None,
    }
    return values


def _diff_changes(item: CustomItem, key_path: str, reg) -> list[journal.ValueChange]:
    changes: list[journal.ValueChange] = []
    for value_name, desired in _desired_values(item).items():
        current = reg.get_value("user", key_path, value_name)
        if desired is None:
            if current is not None:
                changes.append(journal.make_change("user", key_path, value_name, False, reg=reg))
        else:
            if current is None or not isinstance(current[0], str) or current[0] != desired:
                changes.append(
                    journal.make_change(
                        "user", key_path, value_name, True, desired, winreg.REG_SZ, reg=reg
                    )
                )
    command_key = key_path + "\\command"
    current_cmd = reg.get_value("user", command_key, "")
    if current_cmd is None or not isinstance(current_cmd[0], str) or current_cmd[0] != item.command:
        changes.append(
            journal.make_change(
                "user", command_key, "", True, item.command, winreg.REG_SZ, reg=reg
            )
        )
    return changes


def _new_key_changes(item: CustomItem, key_path: str, reg) -> list[journal.ValueChange]:
    """为全新键生成全部值写入记录（旧状态按不存在处理）。"""
    changes: list[journal.ValueChange] = []
    for value_name, desired in _desired_values(item).items():
        if desired is not None:
            changes.append(
                journal.make_change(
                    "user", key_path, value_name, True, desired, winreg.REG_SZ, reg=reg
                )
            )
    changes.append(
        journal.make_change(
            "user", key_path + "\\command", "", True, item.command, winreg.REG_SZ, reg=reg
        )
    )
    return changes


def create_item(item: CustomItem, jrn: journal.Journal, reg=registry) -> journal.Operation:
    errors = validate_item(item.base_rel, item.name, item.command, item.icon)
    if errors:
        raise ValueError("；".join(errors))
    if not CUSTOM_VERB_RE.match(item.verb_key):
        raise ValueError("自定义项键名不合法")
    key_path = item.key_path
    if reg.key_exists("user", key_path):
        raise ValueError(f"注册表项已存在：HKCU\\{key_path}")
    changes = _new_key_changes(item, key_path, reg)
    key_changes = [journal.KeyChange("user", key_path, False, True)]
    title = f"新增自定义菜单项：{item.name}"
    detail = (
        f"作用范围：{item.scope_label} · 注册表：HKCU\\{key_path} · 命令：{item.command}"
        + (" · 仅 Shift 显示" if item.extended else "")
        + (" · 盾牌图标" if item.shield else "")
    )
    op = jrn.apply(title, detail, changes, key_changes)
    assert op is not None
    return op


def update_item(
    old: CustomItem, new: CustomItem, jrn: journal.Journal, reg=registry
) -> journal.Operation | None:
    errors = validate_item(new.base_rel, new.name, new.command, new.icon)
    if errors:
        raise ValueError("；".join(errors))
    if new.verb_key != old.verb_key:
        raise ValueError("不支持修改自定义项的内部键名")
    if new.base_rel == old.base_rel:
        key_path = old.key_path
        changes = _diff_changes(new, key_path, reg)
        if not changes:
            return None
        title = f"编辑自定义菜单项：{new.name}"
        detail = f"作用范围：{new.scope_label} · 注册表：HKCU\\{key_path} · 命令：{new.command}"
        return jrn.apply(title, detail, changes)
    # 作用范围改变：以“新建新位置键树 + 删除旧键树”一个操作完成，撤销时完整恢复旧键
    new_key_path = new.key_path
    if reg.key_exists("user", new_key_path):
        raise ValueError(f"目标位置已存在同名注册表项：HKCU\\{new_key_path}")
    changes = _new_key_changes(new, new_key_path, reg)
    key_changes = [
        journal.KeyChange("user", old.key_path, True, False),
        journal.KeyChange("user", new_key_path, False, True),
    ]
    title = f"调整自定义菜单项范围：{new.name}"
    detail = (
        f"位置：{old.scope_label} → {new.scope_label} · "
        f"HKCU\\{old.key_path} → HKCU\\{new_key_path}"
    )
    return jrn.apply(title, detail, changes, key_changes)


def delete_item(item: CustomItem, jrn: journal.Journal, reg=registry) -> journal.Operation:
    key_path = item.key_path
    if not reg.key_exists("user", key_path):
        raise ValueError(f"自定义项已不存在：HKCU\\{key_path}")
    key_changes = [journal.KeyChange("user", key_path, True, False)]
    title = f"删除自定义菜单项：{item.name}"
    detail = (
        f"作用范围：{item.scope_label} · 注册表：HKCU\\{key_path}（完整键树已写入撤销快照，可随时还原）"
    )
    op = jrn.apply(title, detail, [], key_changes)
    assert op is not None
    return op


def list_custom_items(entries: list[ClassicVerbEntry]) -> list[CustomItem]:
    items: list[CustomItem] = []
    for entry in entries:
        item = item_from_entry(entry)
        if item is not None:
            items.append(item)
    return items
