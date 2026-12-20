"""全局搜索核心（纯逻辑，不依赖 Qt）：把三层上下文菜单统一成可检索结果。

三层来源：
  - modern : Win11 新式（圆角）上下文菜单，由 MSIX 包清单声明（右键直接显示）
  - classic: 经典上下文菜单，由 shell\\verb 注册表项定义（右键「显示更多选项」/ Shift+F10）
  - handler: Shell 扩展处理器，由 shellex 注册（经典层里由扩展提供的菜单项）
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Any, Iterable

from .models import ClassicVerbEntry, HandlerEntry, ModernEntry, verb_hint

KIND_LABELS = {"modern": "Win11 新式", "classic": "经典菜单", "handler": "Shell 扩展"}
KIND_TIPS = {
    "modern": "Win11 新式上下文菜单（右键直接显示的圆角菜单）",
    "classic": "经典上下文菜单（右键 → 显示更多选项 / Shift+F10）",
    "handler": "Shell 扩展处理器（shellex 提供的经典菜单项）",
}
KIND_RANK = {"modern": 0, "classic": 1, "handler": 2}
KIND_ORDER = ("modern", "classic", "handler")

_SEP_RE = re.compile(r"[\s\-_./\\{}()（）【】\[\],，、:：;；·|]+")


def normalize(text: str) -> str:
    """忽略大小写与常见分隔符（空格、-、_、.、/、\\ 等），便于“7zip”匹配“7-Zip”。"""
    return _SEP_RE.sub("", (text or "").casefold())


@dataclass
class SearchResult:
    kind: str  # modern | classic | handler
    kind_label: str
    title: str  # 主要名称 / 菜单项
    where: str  # 出现位置 / 作用对象
    info: str  # 说明 / 标识（命令、DLL、Verb 等）
    detail: str  # 选中后展示的完整说明
    entry: Any  # 原始条目对象（ModernEntry / ClassicVerbEntry / HandlerEntry）
    enabled: bool
    hay_norm: str = ""
    title_norm: str = ""


def _base_name(path: str) -> str:
    return os.path.basename((path or "").replace("\\", "/"))


def build_results(
    modern_entries: Iterable[ModernEntry],
    verbs: Iterable[ClassicVerbEntry],
    handler_entries: Iterable[HandlerEntry],
) -> list[SearchResult]:
    """把三类条目构建成统一的全局搜索结果列表。"""
    out: list[SearchResult] = []

    for e in modern_entries:
        hint = verb_hint(e.verb_id)
        title = f"{e.app_name} · {e.verb_id}"
        info_parts: list[str] = []
        if hint:
            info_parts.append(hint)
        info_parts.append(_base_name(e.server_path) or e.provider or e.server_kind)
        info = " · ".join(info_parts)
        detail = (
            "【Win11 新式上下文菜单（右键直接显示的圆角菜单）】"
            f"应用：{e.app_name} · 菜单标识：{e.verb_id}"
            + (f"（{hint}）" if hint else "")
            + f" · 作用对象：{'、'.join(e.item_types) or '—'}"
            f" · 提供程序：{e.provider or e.server_kind}（{e.server_path}）"
            f" · CLSID：{e.clsid} · 包：{e.package_full_name}"
        )
        hay = " ".join(
            [
                "Win11 新式 上下文菜单 圆角 直接显示",
                title,
                e.app_name,
                e.verb_id,
                hint,
                e.provider,
                e.package_family,
                e.package_full_name,
                e.clsid,
                e.clsid[1:9],
                e.server_path,
                " ".join(e.item_types),
            ]
        )
        out.append(
            SearchResult(
                kind="modern",
                kind_label=KIND_LABELS["modern"],
                title=title,
                where=e.types_summary,
                info=info,
                detail=detail,
                entry=e,
                enabled=e.enabled,
                hay_norm=normalize(hay),
                title_norm=normalize(title),
            )
        )

    for e in verbs:
        where = e.location_label + ("（子菜单项）" if e.depth > 0 else "")
        info = e.command or e.key_path.replace("Software\\Classes\\", "", 1)
        root = "HKCU" if e.hive == "user" else "HKLM"
        detail = (
            "【经典上下文菜单（右键 →「显示更多选项」，或 Shift+F10）】"
            f"菜单名称：{e.display_name} · 位置：{e.location_label}"
            + ("（子菜单项）" if e.depth > 0 else "")
            + f" · 注册表：{root}\\{e.key_path}"
            f" · 原始名称：{e.raw_name or '（无）'}"
            f" · 状态：{'启用' if e.enabled else '禁用'}"
            f" · 命令：{e.command or '（无 command 值，可能由 DropTarget / COM 处理器实现）'}"
            + (f" · 标记：{e.flags_summary}" if e.flags_summary != "—" else "")
        )
        hay = " ".join(
            [
                "经典 旧版 上下文菜单 显示更多选项 Shift F10",
                e.display_name,
                e.raw_name,
                e.verb_key,
                e.location_label,
                e.key_path,
                e.command,
                e.flags_summary,
                e.applies_to,
                "用户 系统 HKCU HKLM",
            ]
        )
        out.append(
            SearchResult(
                kind="classic",
                kind_label=KIND_LABELS["classic"],
                title=e.display_name,
                where=where,
                info=info,
                detail=detail,
                entry=e,
                enabled=e.enabled,
                hay_norm=normalize(hay),
                title_norm=normalize(e.display_name),
            )
        )

    for e in handler_entries:
        info = _base_name(e.component) if e.component else e.clsid
        root = "HKCU" if e.hive == "user" else "HKLM"
        detail = (
            "【Shell 扩展处理器（经典层，由 shellex 扩展提供的菜单项）】"
            f"扩展名称：{e.handler_name} · 类型：{e.handler_type_label}"
            f" · 位置：{e.base_label} · 注册表：{root}\\{e.key_path}"
            f" · CLSID：{e.clsid}（{e.clsid_name or '未注册名称'}）"
            f" · 组件：{e.component or '—'}"
        )
        hay = " ".join(
            [
                "Shell 扩展 处理器 经典层 shellex 上下文菜单",
                e.handler_name,
                e.clsid_name,
                e.clsid,
                e.clsid[1:9],
                e.handler_type_label,
                e.base_label,
                e.component,
                e.key_path,
            ]
        )
        out.append(
            SearchResult(
                kind="handler",
                kind_label=KIND_LABELS["handler"],
                title=e.handler_name,
                where=f"{e.handler_type_label} · {e.base_label}",
                info=info,
                detail=detail,
                entry=e,
                enabled=e.enabled,
                hay_norm=normalize(hay),
                title_norm=normalize(e.handler_name),
            )
        )

    return out


def score_result(res: SearchResult, query: str) -> float | None:
    """返回匹配分数；不匹配返回 None。

    匹配规则：
      1) 把查询去掉分隔符后作为整体子串匹配（“7zip” 能匹配 “7-Zip”，“用WorkBuddy打开” 能匹配带空格的原文）；
      2) 或按空白拆词的每个词都出现在搜索文本中（“chatgpt 打开项目” 跨应用名与功能提示匹配）。
    """
    q = (query or "").strip()
    if not q:
        return None
    compact = normalize(q)
    if not compact:
        return None
    hay = res.hay_norm
    tokens = [normalize(t) for t in q.split()]
    tokens = [t for t in tokens if t]
    if compact in hay:
        score = 50.0
    elif tokens and all(t in hay for t in tokens):
        score = 42.0
    else:
        return None

    title = res.title_norm
    if title == compact:
        score += 60.0
    elif title.startswith(compact) or compact in title:
        score += 35.0
    elif tokens:
        if all(t in title for t in tokens):
            score += 22.0
        elif any(t in title for t in tokens):
            score += 10.0
    return score


def search_results(
    results: list[SearchResult], query: str, kind: str | None = None
) -> list[SearchResult]:
    """按关键词过滤并按相关度排序；kind 为 None 时搜索全部来源。"""
    if not (query or "").strip():
        return []
    pool = [r for r in results if kind is None or r.kind == kind]
    scored: list[tuple[float, int, str, int, SearchResult]] = []
    for index, res in enumerate(pool):
        score = score_result(res, query)
        if score is not None:
            scored.append((-score, KIND_RANK[res.kind], res.title.casefold(), index, res))
    scored.sort(key=lambda item: (item[0], item[1], item[2], item[3]))
    return [item[4] for item in scored]


def count_kinds(results: Iterable[SearchResult]) -> dict[str, int]:
    counts = {kind: 0 for kind in KIND_ORDER}
    for res in results:
        counts[res.kind] = counts.get(res.kind, 0) + 1
    return counts
