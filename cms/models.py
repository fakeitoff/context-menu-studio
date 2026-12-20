"""数据模型：新式上下文菜单项、经典上下文菜单项、Shell 扩展处理器。"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

CUSTOM_VERB_RE = re.compile(r"^CMS_[0-9a-f]{8}$")

TYPE_LABELS = {
    "Directory": "文件夹",
    "Directory\\Background": "文件夹背景",
    "*": "所有文件",
    "AllFilesystemObjects": "所有文件系统对象",
    "DesktopBackground": "桌面背景",
    "Drive": "驱动器",
    "Folder": "文件夹(通用)",
}


def summarize_types(item_types: list[str]) -> str:
    """把 MSIX 清单里的 ItemType 列表压缩成人类可读的摘要。"""
    exts = [t for t in item_types if t.startswith(".")]
    others = [t for t in item_types if not t.startswith(".")]
    parts = [TYPE_LABELS.get(t, t) for t in others]
    if exts:
        if len(exts) == 1:
            parts.append(exts[0])
        elif len(exts) <= 3:
            parts.append("、".join(exts))
        else:
            parts.append(f"{exts[0]} 等 {len(exts)} 种格式")
    return "、".join(parts) if parts else "—"


# 常见新式菜单 Verb Id 的中文功能提示：菜单显示文字由应用运行时生成，
# 这些提示用于帮助用户按“功能词/中文”搜索，并显示在详情里辅助判断。
VERB_HINTS = {
    "openprojectincodex": "打开项目",
    "openwithcode": "用 VS Code 打开",
    "openterminalhere": "在此处打开终端",
    "openinnotepad": "用记事本打开",
    "editinpaint": "用画图编辑",
    "editwith": "用 Clipchamp 编辑",
    "ashelledit": "用照片查看/编辑",
    "shelledit": "用照片查看/编辑",
    "askm365copilot": "询问 Microsoft 365 Copilot",
    "pixpincontextmenu": "PixPin 截图与贴图",
    "bandizipshellmenu": "Bandizip 压缩/解压",
    "bandizipshellextension": "Bandizip 压缩/解压",
    "bandiviewshellmenu": "BandiView 查看图片",
    "bandiviewshellextension": "BandiView 查看图片",
    "aishellextroot": "360AI 助手",
    "hrcontextmenu": "HR 右键扩展",
}


def verb_hint(verb_id: str) -> str:
    return VERB_HINTS.get((verb_id or "").strip().lower(), "")


@dataclass
class ModernEntry:
    """Windows 11 新式（圆角）上下文菜单项，来自 MSIX 包清单的 FileExplorerContextMenus。"""

    clsid: str  # 大写、带花括号的 GUID
    verb_id: str
    item_types: list[str]
    app_name: str  # 展示用应用名
    package_family: str  # 例如 OpenAI.Codex
    package_full_name: str  # 含版本/架构/发布者 ID
    version: str
    provider: str  # 清单中 ComServer 的 DisplayName
    server_kind: str  # SurrogateServer / ExeServer
    server_path: str  # 相对安装目录的组件路径
    manifest_path: str = ""
    blocked_user: bool = False
    blocked_machine: bool = False

    @property
    def blocked(self) -> bool:
        return self.blocked_user or self.blocked_machine

    @property
    def enabled(self) -> bool:
        return not self.blocked

    @property
    def types_summary(self) -> str:
        return summarize_types(self.item_types)

    @property
    def verb_hint(self) -> str:
        return verb_hint(self.verb_id)

    @property
    def search_text(self) -> str:
        return " ".join(
            [
                self.app_name,
                self.package_family,
                self.package_full_name,
                self.verb_id,
                self.verb_hint,
                self.clsid,
                self.provider,
                self.server_path,
                " ".join(self.item_types),
            ]
        ).lower()


@dataclass
class ClassicVerbEntry:
    """经典上下文菜单项（shell\\verb），位于 HKCU/HKLM\\Software\\Classes 下。"""

    hive: str  # "user" | "machine"
    location_label: str  # 例如 文件夹 / 文件夹背景
    key_path: str  # 完整相对路径，例如 Software\Classes\Directory\shell\cmd
    verb_key: str  # 注册表项短名，例如 cmd
    display_name: str  # 解析后的菜单文字
    raw_name: str  # 原始默认值/MUIVerb（未解析）
    command: str
    legacy_disable: bool
    programmatic_only: bool
    extended: bool
    applies_to: str
    has_shield: bool
    has_subverbs: bool
    depth: int = 0  # 0=一级菜单，>0=子菜单内部项
    icon: str = ""  # Icon 值（自定义菜单项编辑时使用）
    parent_key_path: str = ""  # 父级注册表键路径（depth>0 时有值）
    position: str = ""  # "Top" / "Bottom"（空=默认排序）
    command_flags: int = 0  # CommandFlags 值（bit0=分隔线 before）

    @property
    def is_custom(self) -> bool:
        """是否为本工具创建的自定义菜单项（注册表项名以 CMS_ 开头，用户级）。"""
        return self.hive == "user" and bool(CUSTOM_VERB_RE.match(self.verb_key or ""))

    @property
    def enabled(self) -> bool:
        return not (self.legacy_disable or self.programmatic_only)

    @property
    def hidden_by_tool(self) -> bool:
        return self.legacy_disable

    @property
    def flags_summary(self) -> str:
        flags: list[str] = []
        if self.extended:
            flags.append("仅 Shift 显示")
        if self.programmatic_only:
            flags.append("系统隐藏(PAO)")
        if self.legacy_disable:
            flags.append("LegacyDisable")
        if self.applies_to:
            flags.append("条件显示")
        if self.has_shield:
            flags.append("UAC 盾牌")
        if self.has_subverbs and self.depth == 0:
            flags.append("含子菜单")
        return " · ".join(flags) if flags else "—"

    @property
    def search_text(self) -> str:
        return " ".join(
            [self.display_name, self.location_label, self.verb_key, self.key_path, self.command]
        ).lower()


@dataclass
class HandlerEntry:
    """通过 shellex 注册的经典 Shell 扩展处理器。"""

    hive: str  # 注册位置所在的根
    base_label: str
    base_class: str
    handler_type: str  # ContextMenuHandlers 等
    handler_type_label: str
    handler_name: str  # 注册表项名（已去掉首尾空白）
    raw_key_name: str  # 原始注册表项名
    key_path: str
    clsid: str
    clsid_name: str = ""  # HKCR\CLSID 下的友好名
    component: str = ""  # DLL / 服务器路径
    blocked_user: bool = False
    blocked_machine: bool = False

    @property
    def blocked(self) -> bool:
        return self.blocked_user or self.blocked_machine

    @property
    def enabled(self) -> bool:
        return not self.blocked

    @property
    def search_text(self) -> str:
        return " ".join(
            [
                self.handler_name,
                self.base_label,
                self.handler_type_label,
                self.handler_type,
                self.clsid,
                self.clsid_name,
                self.component,
                self.key_path,
            ]
        ).lower()
