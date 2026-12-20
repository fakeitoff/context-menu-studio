"""无效项 / 冲突项诊断（只读）：命令路径失效、扩展组件缺失、用户项与系统项同名等。"""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass

from .models import ClassicVerbEntry, HandlerEntry, ModernEntry

SEV_ERROR = "错误"
SEV_HINT = "提示"


@dataclass
class DiagIssue:
    severity: str  # 错误 / 提示
    category: str
    layer: str  # Win11 新式 / 经典菜单 / Shell 扩展
    title: str
    detail: str
    hive: str = ""
    key_path: str = ""
    hint: str = ""


def extract_executable(command: str) -> str | None:
    """从命令行取出第一个可执行文件（处理引号、环境变量）；无法判断时返回 None。"""
    text = (command or "").strip()
    if not text:
        return None
    if text.startswith('"'):
        end = text.find('"', 1)
        if end < 0:
            return None
        exe = text[1:end]
    else:
        exe = text.split(None, 1)[0]
        if exe.endswith((",", ";")):
            exe = exe[:-1]
    exe = os.path.expandvars(exe.strip().strip('"')).strip()
    if not exe or "%" in exe:
        return None
    return exe


def _is_absolute_exe(exe: str) -> bool:
    return bool(os.path.isabs(exe)) or (len(exe) > 1 and exe[1] == ":")


def _check_command(command: str) -> tuple[str, str] | None:
    """返回 (severity, message) 或 None（看起来正常 / 无法判断）。"""
    exe = extract_executable(command)
    if exe is None:
        return None
    low = exe.lower()
    if _is_absolute_exe(exe):
        if not os.path.exists(exe):
            return SEV_ERROR, f"命令指向的程序不存在：{exe}"
        return None
    if low.endswith((".exe", ".bat", ".cmd", ".com")):
        if shutil.which(exe) is None:
            return SEV_HINT, f"在 PATH 中未找到命令：{exe}（若只在右键环境或 App Paths 注册可能存在误报）"
    return None


def diagnose(
    modern_entries: list[ModernEntry],
    verbs: list[ClassicVerbEntry],
    handler_entries: list[HandlerEntry],
) -> list[DiagIssue]:
    issues: list[DiagIssue] = []

    # 1) 经典菜单项：命令路径 & 用户/系统同名覆盖
    seen: dict[tuple[str, str], dict[str, ClassicVerbEntry]] = {}
    for e in verbs:
        seen.setdefault((e.location_label, e.verb_key), {})[e.hive] = e
        if e.depth > 0 and not e.command:
            continue
        if not e.command:
            continue
        result = _check_command(e.command)
        if result is None:
            continue
        severity, message = result
        issues.append(
            DiagIssue(
                severity=severity,
                category="命令路径异常" if severity == SEV_ERROR else "命令可能不可用",
                layer="经典菜单",
                title=e.display_name,
                detail=f"{message} · 位置：{e.location_label}",
                hive=e.hive,
                key_path=e.key_path,
                hint="可禁用该菜单项，或在「更多 → 编辑/调整作用范围」中修正命令（自定义项可直接编辑）。",
            )
        )

    for (location, verb_key), hives in seen.items():
        if "user" in hives and "machine" in hives:
            u, m = hives["user"], hives["machine"]
            issues.append(
                DiagIssue(
                    severity=SEV_HINT,
                    category="用户项与系统项同名",
                    layer="经典菜单",
                    title=u.display_name,
                    detail=(
                        f"位置「{location}」下同时存在用户级(HKCU)与系统级(HKLM)同名项 {verb_key}，"
                        "用户项通常会覆盖/合并系统项，可能导致显示重复或修改后不生效。"
                    ),
                    hive="user",
                    key_path=u.key_path,
                    hint="确认是否只需要保留其中一个；本工具不会自动删除系统项。",
                )
            )

    # 2) Shell 扩展：组件 DLL/文件缺失
    for e in handler_entries:
        comp = (e.component or "").strip().strip('"')
        if not comp:
            continue
        expanded = os.path.expandvars(comp)
        if not _is_absolute_exe(expanded):
            continue
        if not os.path.exists(expanded):
            issues.append(
                DiagIssue(
                    severity=SEV_ERROR,
                    category="扩展组件缺失",
                    layer="Shell 扩展",
                    title=f"{e.handler_name}（{e.handler_type_label} · {e.base_label}）",
                    detail=f"组件文件不存在：{expanded}。常见于软件已卸载/升级但 shellex 注册残留。",
                    hive=e.hive,
                    key_path=e.key_path,
                    hint="可屏蔽该扩展，或由对应软件重新安装修复；若确认是残留可导出 .reg 备份后手动清理注册项。",
                )
            )

    # 3) Win11 新式菜单：包内组件文件缺失或不可读（提示级，权限不足可能误报）
    for e in modern_entries:
        package_root = os.path.dirname(e.manifest_path) if e.manifest_path else ""
        rel = (e.server_path or "").replace("\\", os.sep)
        if not package_root or not rel:
            continue
        expected = os.path.join(package_root, rel)
        try:
            # WindowsApps 目录通常禁止普通账户列目录；无法列目录时无法可靠判断，直接跳过避免误报
            os.listdir(package_root)
            exists = os.path.exists(expected)
        except OSError:
            continue
        if not exists:
            issues.append(
                DiagIssue(
                    severity=SEV_HINT,
                    category="新式组件路径未找到",
                    layer="Win11 新式",
                    title=f"{e.app_name} · {e.verb_id}",
                    detail=(
                        f"清单声明的组件文件未找到：{e.server_path}（包 {e.package_full_name}）。"
                        "可能是应用升级残留或当前账户无权读取 WindowsApps 目录。"
                    ),
                    hive="",
                    key_path="",
                    hint="如该菜单项目前仍可正常使用，可忽略此提示；若确认应用已卸载残留，可屏蔽或清理旧包。",
                )
            )

    rank = {SEV_ERROR: 0, SEV_HINT: 1}
    issues.sort(key=lambda x: (rank.get(x.severity, 9), x.layer, x.title.casefold()))
    return issues
