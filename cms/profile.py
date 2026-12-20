"""配置方案（Profile）：把当前屏蔽列表、经典菜单禁用状态、自定义项与界面偏好保存为 JSON，
并可在之后（或另一台机器）按方案同步，实现“极简模式 / 办公模式 / 游戏模式”一键切换。

方案格式（format=contextmenu-studio-profile, version=1）：
{
  "format": "contextmenu-studio-profile",
  "version": 1,
  "name": "极简模式",
  "created_at": "2026-12-20 13:00:00",
  "preferences": {"theme": "light", "scope": "user"},
  "blocked_user": ["{CLSID}", ...],       # HKCU Blocked 列表
  "blocked_machine": ["{CLSID}", ...],    # HKLM Blocked 列表
  "disabled_verbs": [{"hive":"user","key":"Software\\Classes\\...","label":"..."}],
  "custom_items": [{"verb_key":"CMS_xxxxxxxx","base_rel":"...","name":"...","command":"...",
                    "icon":"","extended":false,"shield":false}]
}
应用方案会同步以上状态（仅变化项才写入，全部进入撤销日志）；不会删除任何系统原有键。
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from . import classic, custom, journal, paths, registry
from .modern import braced_guid

PROFILE_FORMAT = "contextmenu-studio-profile"
PROFILE_VERSION = 1
CLASSES_ROOT = custom.CLASSES_ROOT


def profiles_dir() -> str:
    path = os.path.join(paths.data_dir(), "profiles")
    os.makedirs(path, exist_ok=True)
    return path


def _canon_clsid(name: Any) -> str:
    text = str(name or "").strip()
    return braced_guid(text) or text


def _blocked_names(hive: str, reg) -> list[str]:
    names: set[str] = set()
    for name, _data, _typ in reg.enum_values(hive, registry.BLOCKED_KEY):
        if not name:
            continue
        canon = _canon_clsid(name)
        if canon:
            names.add(canon)
    return sorted(names)


def capture_profile(
    name: str,
    settings,
    reg=registry,
    verbs=None,
) -> dict[str, Any]:
    """采集当前状态生成方案字典（只读）。"""
    name = (name or "").strip() or "未命名方案"
    if verbs is None:
        verbs = classic.scan_verbs(reg)
    custom_items = custom.list_custom_items(verbs)
    disabled = [
        {"hive": e.hive, "key": e.key_path, "label": e.display_name}
        for e in verbs
        if not e.enabled
    ]
    disabled.sort(key=lambda x: (x["hive"], x["key"]))
    return {
        "format": PROFILE_FORMAT,
        "version": PROFILE_VERSION,
        "name": name,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "preferences": {
            "theme": settings.get("theme", "light"),
            "scope": settings.get("scope", "user"),
        },
        "blocked_user": _blocked_names("user", reg),
        "blocked_machine": _blocked_names("machine", reg),
        "disabled_verbs": disabled,
        "custom_items": [
            {
                "verb_key": it.verb_key,
                "base_rel": it.base_rel,
                "name": it.name,
                "command": it.command,
                "icon": it.icon,
                "extended": bool(it.extended),
                "shield": bool(it.shield),
            }
            for it in sorted(custom_items, key=lambda x: (x.base_rel, x.verb_key))
        ],
    }


def validate_profile(data: Any) -> list[str]:
    """校验方案结构，返回错误列表（空列表=有效）。"""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["方案文件内容不是 JSON 对象"]
    if data.get("format") != PROFILE_FORMAT:
        errors.append("不是 ContextMenu Studio 的方案文件（format 不匹配）")
    try:
        version = int(data.get("version", 0))
    except Exception:
        version = 0
    if version != PROFILE_VERSION:
        errors.append(f"不支持的方案版本：{data.get('version')!r}（当前支持 {PROFILE_VERSION}）")
    for key in ("blocked_user", "blocked_machine"):
        val = data.get(key, [])
        if not isinstance(val, list) or any(not isinstance(x, str) for x in val):
            errors.append(f"{key} 必须是字符串数组")
    dv = data.get("disabled_verbs", [])
    if not isinstance(dv, list):
        errors.append("disabled_verbs 必须是数组")
    else:
        for idx, item in enumerate(dv):
            if not isinstance(item, dict) or item.get("hive") not in ("user", "machine"):
                errors.append(f"disabled_verbs[{idx}] 缺少合法的 hive")
                continue
            key = item.get("key")
            if not isinstance(key, str) or not key.startswith(CLASSES_ROOT + "\\"):
                errors.append(f"disabled_verbs[{idx}] 的注册表路径不合法")
    items = data.get("custom_items", [])
    if not isinstance(items, list):
        errors.append("custom_items 必须是数组")
    else:
        seen_keys: set[str] = set()
        for idx, it in enumerate(items):
            if not isinstance(it, dict):
                errors.append(f"custom_items[{idx}] 不是对象")
                continue
            verb_key = str(it.get("verb_key", ""))
            if not custom.CUSTOM_VERB_RE.match(verb_key):
                errors.append(f"custom_items[{idx}] 的 verb_key 不合法（需 CMS_ + 8 位十六进制）")
            if verb_key in seen_keys:
                errors.append(f"custom_items[{idx}] 的 verb_key 重复：{verb_key}")
            seen_keys.add(verb_key)
            base_rel = str(it.get("base_rel", ""))
            try:
                if base_rel.startswith("SystemFileAssociations\\"):
                    if not base_rel.endswith("\\shell"):
                        raise ValueError
                    ext = base_rel[len("SystemFileAssociations\\") : -len("\\shell")]
                    custom.normalize_ext(ext)
                elif base_rel not in custom.SCOPE_MAP.values():
                    raise ValueError
            except Exception:
                errors.append(f"custom_items[{idx}] 的作用范围不合法：{base_rel}")
            for err in custom.validate_item(
                base_rel,
                str(it.get("name", "")),
                str(it.get("command", "")),
                str(it.get("icon", "")),
            ):
                errors.append(f"custom_items[{idx}]：{err}")
    prefs = data.get("preferences", {})
    if not isinstance(prefs, dict):
        errors.append("preferences 必须是对象")
    else:
        if prefs.get("theme") not in ("light", "dark", None):
            errors.append("preferences.theme 只能是 light / dark")
        if prefs.get("scope") not in ("user", "machine", None):
            errors.append("preferences.scope 只能是 user / machine")
    return errors


def save_profile_file(path: str, profile: dict[str, Any]) -> None:
    errors = validate_profile(profile)
    if errors:
        raise ValueError("；".join(errors))
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(profile, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def load_profile_file(path: str) -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    errors = validate_profile(data)
    if errors:
        raise ValueError("；".join(errors))
    return data


def profile_filename(name: str) -> str:
    """把方案名转成安全文件名（保留中文/字母/数字/连字符，其余转下划线）。"""
    text = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", (name or "").strip(), flags=re.UNICODE)
    text = text.strip("._ ") or "profile"
    return text[:60]


def list_profile_files() -> list[str]:
    folder = profiles_dir()
    files = []
    for name in os.listdir(folder):
        if name.lower().endswith(".json"):
            files.append(os.path.join(folder, name))
    files.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    return files


@dataclass
class ApplyReport:
    profile_name: str = ""
    blocked_added: int = 0
    blocked_removed: int = 0
    verbs_enabled: int = 0
    verbs_disabled: int = 0
    custom_created: int = 0
    custom_updated: int = 0
    custom_deleted: int = 0
    skipped_verbs: int = 0
    preferences_changed: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def summary(self) -> str:
        parts = [
            f"屏蔽列表：新增 {self.blocked_added}、移除 {self.blocked_removed}",
            f"经典菜单：禁用 {self.verbs_disabled}、启用 {self.verbs_enabled}",
            f"自定义项：新增 {self.custom_created}、更新 {self.custom_updated}、删除 {self.custom_deleted}",
        ]
        if self.preferences_changed:
            parts.append("偏好：" + "、".join(f"{k}={v}" for k, v in self.preferences_changed.items()))
        if self.skipped_verbs:
            parts.append(f"跳过方案中本机不存在的经典项 {self.skipped_verbs} 个")
        text = "；".join(parts) + "。"
        if self.errors:
            text += "\n失败：" + "；".join(self.errors[:4])
        return text


def _sync_blocked_scope(
    scope: str,
    desired_names: list[str],
    report: ApplyReport,
    jrn: journal.Journal,
    reg,
) -> None:
    desired = {_canon_clsid(n) for n in desired_names if str(n).strip()}
    current: dict[str, str] = {}
    for name, _data, _typ in reg.enum_values(scope, registry.BLOCKED_KEY):
        if not name:
            continue
        canon = _canon_clsid(name)
        current[canon.upper()] = name  # 保留原始值名，删除时用原名
    current_by_key = {k: v for k, v in current.items()}
    desired_by_key = {k.upper(): k for k in desired}
    changes: list[journal.ValueChange] = []
    added = removed = 0
    for key, new_name in desired_by_key.items():
        if key not in current_by_key:
            changes.append(
                journal.make_change(
                    scope, registry.BLOCKED_KEY, new_name, True, "", 1, reg=reg
                )
            )
            added += 1
    for key, old_name in current_by_key.items():
        if key not in desired_by_key:
            changes.append(
                journal.make_change(scope, registry.BLOCKED_KEY, old_name, False, reg=reg)
            )
            removed += 1
    if not changes:
        return
    try:
        jrn.apply(
            f"应用方案：{report.profile_name}（{'当前用户' if scope == 'user' else '所有用户'}屏蔽列表）",
            f"同步 Blocked 列表：新增 {added} 个屏蔽项，移除 {removed} 个屏蔽项",
            changes,
        )
        report.blocked_added += added
        report.blocked_removed += removed
    except Exception as exc:  # noqa: BLE001
        report.errors.append(
            f"{'系统级（HKLM）' if scope == 'machine' else '用户级'}屏蔽列表同步失败：{exc}"
        )


def plan_profile(profile: dict[str, Any], settings, reg=registry) -> dict[str, Any]:
    """计算方案与当前状态的差异（不执行），返回变更清单供 UI 预览。"""
    errors = validate_profile(profile)
    if errors:
        raise ValueError("方案文件无效：" + "；".join(errors))
    plan = {
        "blocked_add": [], "blocked_remove": [],
        "verbs_enable": [], "verbs_disable": [],
        "custom_create": [], "custom_update": [], "custom_delete": [],
        "prefs": {}, "skipped": 0,
    }
    for scope, key in (("user", "blocked_user"), ("machine", "blocked_machine")):
        desired = {_canon_clsid(n) for n in profile.get(key, []) if str(n).strip()}
        current = {_canon_clsid(n) for n, _, _ in reg.enum_values(scope, registry.BLOCKED_KEY) if n}
        plan["blocked_add"] = sorted(desired - current)
        plan["blocked_remove"] = sorted(current - desired)
    verbs = classic.scan_verbs(reg)
    vmap = {(e.hive, e.key_path): e for e in verbs}
    desired_disabled = {
        (str(it.get("hive")), str(it.get("key")))
        for it in profile.get("disabled_verbs", []) if isinstance(it, dict)
    }
    plan["skipped"] = len(desired_disabled - set(vmap.keys()))
    for k, e in vmap.items():
        want_enabled = k not in desired_disabled
        if e.enabled != want_enabled:
            (plan["verbs_disable"] if not want_enabled else plan["verbs_enable"]).append(e.display_name)
    current_custom = {it.verb_key: it for it in custom.list_custom_items(verbs)}
    desired_keys = set()
    for it in profile.get("custom_items", []):
        vk = str(it.get("verb_key", ""))
        desired_keys.add(vk)
        old = current_custom.get(vk)
        if old is None:
            plan["custom_create"].append(str(it.get("name", vk)))
        elif (old.name != it.get("name") or old.command != it.get("command")):
            plan["custom_update"].append(str(it.get("name", vk)))
    plan["custom_delete"] = [old.name for vk, old in current_custom.items() if vk not in desired_keys]
    prefs = profile.get("preferences", {}) or {}
    if prefs.get("theme") in ("light", "dark") and prefs["theme"] != settings.get("theme", "light"):
        plan["prefs"]["theme"] = prefs["theme"]
    if prefs.get("scope") in ("user", "machine") and prefs["scope"] != settings.get("scope", "user"):
        plan["prefs"]["scope"] = prefs["scope"]
    return plan


def apply_profile(
    profile: dict[str, Any],
    settings,
    jrn: journal.Journal | None = None,
    reg=registry,
) -> ApplyReport:
    """把当前系统状态同步为方案描述（按差异写入，全部记录到撤销日志）。"""
    errors = validate_profile(profile)
    if errors:
        raise ValueError("方案文件无效：" + "；".join(errors))
    jrn = jrn or journal.Journal(reg=reg)
    report = ApplyReport(profile_name=str(profile.get("name", "未命名方案")))

    # 1) 屏蔽列表（HKCU + HKLM）
    _sync_blocked_scope("user", profile.get("blocked_user", []), report, jrn, reg)
    _sync_blocked_scope("machine", profile.get("blocked_machine", []), report, jrn, reg)

    # 2) 自定义项：以方案为准做完整同步（新增 / 更新 / 删除方案中不存在的自定义项）
    desired_items: list[custom.CustomItem] = []
    for it in profile.get("custom_items", []):
        desired_items.append(
            custom.CustomItem(
                verb_key=str(it.get("verb_key", "")),
                base_rel=str(it.get("base_rel", "")),
                name=str(it.get("name", "")),
                command=str(it.get("command", "")),
                icon=str(it.get("icon", "") or ""),
                extended=bool(it.get("extended", False)),
                shield=bool(it.get("shield", False)),
            )
        )
    current_verbs = classic.scan_verbs(reg)
    current_custom = {it.verb_key: it for it in custom.list_custom_items(current_verbs)}
    desired_keys = {it.verb_key for it in desired_items}
    for item in desired_items:
        try:
            old = current_custom.get(item.verb_key)
            if old is None:
                custom.create_item(item, jrn, reg)
                report.custom_created += 1
            else:
                same = (
                    old.base_rel == item.base_rel
                    and old.name == item.name
                    and old.command == item.command
                    and old.icon == item.icon
                    and old.extended == item.extended
                    and old.shield == item.shield
                )
                if not same:
                    custom.update_item(old, item, jrn, reg)
                    report.custom_updated += 1
        except Exception as exc:  # noqa: BLE001
            report.errors.append(f"自定义项「{item.name}」同步失败：{exc}")
    for verb_key, old in current_custom.items():
        if verb_key not in desired_keys:
            try:
                custom.delete_item(old, jrn, reg)
                report.custom_deleted += 1
            except Exception as exc:  # noqa: BLE001
                report.errors.append(f"删除旧自定义项「{old.name}」失败：{exc}")

    # 3) 经典菜单禁用状态（自定义项同步后重新扫描）
    current_verbs = classic.scan_verbs(reg)
    current_map = {(e.hive, e.key_path): e for e in current_verbs}
    desired_disabled = {
        (str(it.get("hive")), str(it.get("key")))
        for it in profile.get("disabled_verbs", [])
        if isinstance(it, dict)
    }
    report.skipped_verbs = len(desired_disabled - set(current_map.keys()))
    for key, entry in current_map.items():
        want_enabled = key not in desired_disabled
        if entry.enabled == want_enabled:
            continue
        try:
            op = classic.set_verb_enabled(entry, want_enabled, jrn, reg)
            if op is not None:
                if want_enabled:
                    report.verbs_enabled += 1
                else:
                    report.verbs_disabled += 1
        except Exception as exc:  # noqa: BLE001
            report.errors.append(f"经典项「{entry.display_name}」同步失败：{exc}")

    # 4) 偏好（主题 / 默认作用域）；界面应用由调用方根据 preferences_changed 响应
    prefs = profile.get("preferences", {}) or {}
    theme = prefs.get("theme")
    if theme in ("light", "dark") and theme != settings.get("theme", "light"):
        settings.set("theme", theme)
        report.preferences_changed["theme"] = theme
    scope_pref = prefs.get("scope")
    if scope_pref in ("user", "machine") and scope_pref != settings.get("scope", "user"):
        settings.set("scope", scope_pref)
        report.preferences_changed["scope"] = scope_pref

    return report
