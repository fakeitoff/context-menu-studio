"""Win11 新式上下文菜单扫描与屏蔽（MSIX 打包应用的 FileExplorerContextMenus）。

原理：
  - 扩展声明写在已安装包的 AppxManifest.xml：
      <desktop4:Extension Category="windows.fileExplorerContextMenus">
        <desktop5:ItemType Type="Directory">
          <desktop5:Verb Id="..." Clsid="{GUID}" />
        </desktop5:ItemType>
      </desktop4:Extension>
  - 包在 HKCR\\PackagedCom\\Package 注册；组件通过 com:ComServer 的 Class Id 对应。
  - 屏蔽方式：在 HKCU/HKLM\\Software\\Microsoft\\Windows\\CurrentVersion\\Shell Extensions\\Blocked
    建立名为 "{CLSID}" 的空字符串值；删除该值即恢复。
"""
from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

import winreg

from . import journal, registry
from .models import ModernEntry

GUID_RE = re.compile(r"^\{?[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\}?$")

PACKAGED_COM_PACKAGES = r"PackagedCom\Package"


def braced_guid(raw: str) -> str | None:
    """把各种写法的 GUID 规范化为 {大写 GUID}；非法输入返回 None。"""
    if not raw or not isinstance(raw, str):
        return None
    s = raw.strip()
    if not GUID_RE.match(s):
        return None
    return "{" + s.strip("{}").upper() + "}"


def windows_apps_dir() -> str:
    program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
    return os.path.join(program_files, "WindowsApps")


@dataclass
class VerbDecl:
    clsid: str
    verb_id: str
    item_types: list[str] = field(default_factory=list)


@dataclass
class ServerDecl:
    clsid: str
    kind: str  # SurrogateServer / ExeServer
    display_name: str
    path: str


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_manifest(data: bytes) -> tuple[list[VerbDecl], dict[str, ServerDecl]]:
    """从 AppxManifest.xml 解析出上下文菜单声明与 COM 服务器。

    使用 local-name 匹配，忽略 desktop4/desktop5/com 等命名空间差异。
    """
    root = ET.fromstring(data)
    verbs: dict[tuple[str, str], VerbDecl] = {}
    servers: dict[str, ServerDecl] = {}

    for elem in root.iter():
        name = _local(elem.tag)
        if name == "FileExplorerContextMenus":
            for item_type in elem:
                if _local(item_type.tag) != "ItemType":
                    continue
                itype = (item_type.attrib.get("Type") or "").strip()
                for verb in item_type:
                    if _local(verb.tag) != "Verb":
                        continue
                    clsid = braced_guid(verb.attrib.get("Clsid") or "")
                    verb_id = (verb.attrib.get("Id") or "").strip()
                    if not clsid or not verb_id:
                        continue
                    key = (clsid, verb_id)
                    decl = verbs.get(key)
                    if decl is None:
                        decl = verbs[key] = VerbDecl(clsid=clsid, verb_id=verb_id)
                    if itype and itype not in decl.item_types:
                        decl.item_types.append(itype)
        elif name in ("SurrogateServer", "ExeServer"):
            server_display = (elem.attrib.get("DisplayName") or "").strip()
            executable = (elem.attrib.get("Executable") or "").strip()
            for cls in elem:
                if _local(cls.tag) != "Class":
                    continue
                clsid = braced_guid(cls.attrib.get("Id") or "")
                if not clsid:
                    continue
                path = (cls.attrib.get("Path") or executable or "").strip()
                servers[clsid] = ServerDecl(
                    clsid=clsid, kind=name, display_name=server_display, path=path
                )

    return list(verbs.values()), servers


def _version_of(package_full_name: str) -> tuple[int, ...]:
    parts = package_full_name.split("_")
    if len(parts) >= 2:
        try:
            return tuple(int(x) for x in parts[1].split("."))
        except ValueError:
            pass
    return (0,)


def _friendly_app_name(provider: str, family: str) -> str:
    """优先用 ComServer 的显示名；过滤泛化技术名、去掉冗余后缀后回退到包族名。"""
    name = (provider or "").strip()
    generic = {
        "context menu verb handler",
        "shell extension",
        "context menu handler",
    }
    if not name or name.lower() in generic:
        # 包族名形如 "BaiduNetdisk.DesktopSyncClient" 时取首段，展示更简洁
        base = family.split(".")[0] if "." in family else family
    else:
        base = name
    # "Clipchamp Shell Extension" -> "Clipchamp"，"Microsoft 365 Copilot Context Menu" -> "Microsoft 365 Copilot"
    for suffix in (" Shell Extensions", " Shell Extension", " Context Menu"):
        if base.lower().endswith(suffix.lower()):
            base = base[: -len(suffix)].strip()
            break
    return base or family


def scan_modern(reg=registry, packages_dir: str | None = None) -> list[ModernEntry]:
    """扫描所有已安装 MSIX 包声明的 Win11 新式上下文菜单项（只读）。"""
    packages_dir = packages_dir or windows_apps_dir()
    best: dict[tuple[str, str], tuple[tuple[int, ...], ModernEntry]] = {}

    for package_full_name in reg.enum_subkeys("classes", PACKAGED_COM_PACKAGES):
        manifest_path = os.path.join(packages_dir, package_full_name, "AppxManifest.xml")
        # 注册表里可能残留已卸载的旧版本包（目录不存在），直接跳过。
        if not os.path.isfile(manifest_path):
            continue
        try:
            with open(manifest_path, "rb") as fh:
                data = fh.read()
            verbs, servers = parse_manifest(data)
        except Exception:
            continue
        if not verbs:
            continue

        version = _version_of(package_full_name)
        parts = package_full_name.split("_")
        family = parts[0] if parts else package_full_name
        version_str = parts[1] if len(parts) > 1 else ""

        for decl in verbs:
            server = servers.get(decl.clsid)
            if server is None:
                # 清单没有对应的 ComServer，系统不会加载，忽略。
                continue
            key = (decl.clsid, decl.verb_id)
            prev = best.get(key)
            if prev is not None and prev[0] >= version:
                continue
            entry = ModernEntry(
                clsid=decl.clsid,
                verb_id=decl.verb_id,
                item_types=list(decl.item_types),
                app_name=_friendly_app_name(server.display_name, family),
                package_family=family,
                package_full_name=package_full_name,
                version=version_str,
                provider=server.display_name,
                server_kind=server.kind,
                server_path=server.path.replace("/", "\\"),
                manifest_path=manifest_path,
            )
            best[key] = (version, entry)

    entries = [item[1] for item in best.values()]
    for entry in entries:
        entry.blocked_user = reg.get_value("user", registry.BLOCKED_KEY, entry.clsid) is not None
        entry.blocked_machine = (
            reg.get_value("machine", registry.BLOCKED_KEY, entry.clsid) is not None
        )
    entries.sort(key=lambda e: (e.app_name.lower(), e.verb_id.lower()))
    return entries


def set_modern_enabled(
    entry: ModernEntry,
    enabled: bool,
    write_scope: str,
    jrn: journal.Journal | None = None,
    reg=registry,
) -> journal.Operation | None:
    """启用/屏蔽一个新式上下文菜单项并写入撤销日志。

    - 屏蔽：在 write_scope（user/machine）的 Blocked 键写入 "{CLSID}"。
    - 启用：移除 HKCU 与 HKLM 中该 CLSID 的 Blocked 值（存在哪个删哪个）。
    """
    jrn = jrn or journal.Journal(reg=reg)
    changes: list[journal.ValueChange] = []

    if not enabled:
        if reg.get_value(write_scope, registry.BLOCKED_KEY, entry.clsid) is None:
            changes.append(
                journal.make_change(
                    write_scope,
                    registry.BLOCKED_KEY,
                    entry.clsid,
                    True,
                    "",
                    winreg.REG_SZ,
                    reg=reg,
                )
            )
    else:
        for scope in ("user", "machine"):
            if reg.get_value(scope, registry.BLOCKED_KEY, entry.clsid) is not None:
                changes.append(
                    journal.make_change(
                        scope, registry.BLOCKED_KEY, entry.clsid, False, reg=reg
                    )
                )

    if not changes:
        return None

    scope_note = f"作用域：{registry.SCOPE_LABELS[write_scope]}" if not enabled else "取消屏蔽"
    title = ("启用" if enabled else "屏蔽") + f"新式上下文菜单：{entry.app_name} · {entry.verb_id}"
    detail = (
        f"CLSID {entry.clsid} · 包 {entry.package_full_name} · {scope_note}。"
        "屏蔽以 CLSID 为单位，会同时隐藏该提供程序在所有位置的全部菜单项；重启资源管理器后生效。"
    )
    return jrn.apply(title, detail, changes)
