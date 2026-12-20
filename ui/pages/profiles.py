"""方案与诊断页：配置方案（导出/导入/一键应用）与无效项 / 冲突项诊断。"""
from __future__ import annotations

import json
import os
import shutil

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QVBoxLayout,
    QWidget,
)

from qfluentwidgets import (
    CaptionLabel,
    FluentIcon as FIF,
    PrimaryPushButton,
    PushButton,
    SimpleCardWidget,
    SmoothScrollArea,
    StrongBodyLabel,
    SubtitleLabel,
)

from cms import classic, diagnostics, handlers, journal, modern, paths, profile
from ui import actions
from ui.dialogs import NameDialog
from ui.pages.base import BasePage
from ui.widgets import EmptyState, clear_layout


class ProfilesPage(BasePage):
    page_key = "profiles"

    def __init__(self, signals=None, settings=None, parent=None) -> None:
        super().__init__(
            "方案与诊断",
            "把当前屏蔽列表、经典菜单禁用状态、自定义项与界面偏好保存为配置方案，实现「极简 / 办公 / 游戏」等模式一键切换；"
            "并诊断命令失效、组件缺失与同名冲突项。",
            signals,
            settings,
            parent,
        )

        self.btn_save = PrimaryPushButton(FIF.SAVE, "保存当前为方案", self)
        self.btn_import = PushButton(FIF.FOLDER, "导入方案…", self)
        self.btn_open_dir = PushButton(FIF.FOLDER, "打开方案目录", self)
        self.head_actions.addWidget(self.btn_save)
        self.head_actions.addWidget(self.btn_import)
        self.head_actions.addWidget(self.btn_open_dir)

        self.scroll = SmoothScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet(
            "QScrollArea{background: transparent; border: none;}"
            "QWidget#profilesContainer{background: transparent;}"
        )
        self.container = QWidget()
        self.container.setObjectName("profilesContainer")
        self.content = QVBoxLayout(self.container)
        self.content.setContentsMargins(0, 0, 6, 10)
        self.content.setSpacing(10)
        self.scroll.setWidget(self.container)
        self.root_layout.addWidget(self.scroll, 1)

        self.btn_save.clicked.connect(self._save_current)
        self.btn_import.clicked.connect(self._import_profile)
        self.btn_open_dir.clicked.connect(lambda: os.startfile(profile.profiles_dir()))

        self._issues: list[diagnostics.DiagIssue] = []

    # ---------- 刷新 ----------
    def refresh(self) -> None:
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            modern_entries = modern.scan_modern()
            verbs = classic.scan_verbs()
            ext_entries = handlers.scan_handlers()
            self._issues = diagnostics.diagnose(modern_entries, verbs, ext_entries)
        finally:
            QApplication.restoreOverrideCursor()
        self._rebuild()

    def _rebuild(self) -> None:
        clear_layout(self.content)

        # ===== 配置方案 =====
        self.content.addWidget(SubtitleLabel("配置方案", self.container))
        files = profile.list_profile_files()
        if not files:
            self.content.addWidget(
                EmptyState(
                    "还没有保存过方案。点击右上角「保存当前为方案」，把当前屏蔽列表、经典菜单禁用状态、"
                    "自定义项与主题/作用域偏好保存为 JSON，之后可一键切换模式。",
                    self.container,
                )
            )
        else:
            for file_path in files:
                self.content.addWidget(self._build_profile_card(file_path))

        # ===== 无效项诊断 =====
        self.content.addSpacing(6)
        diag_head = QHBoxLayout()
        diag_head.setSpacing(10)
        diag_head.addWidget(SubtitleLabel("无效项诊断", self.container))
        errors = sum(1 for i in self._issues if i.severity == diagnostics.SEV_ERROR)
        hints = len(self._issues) - errors
        summary = (
            f"发现 {errors} 个错误、{hints} 个提示"
            if self._issues
            else "未发现命令失效、组件缺失或同名冲突项"
        )
        summary_label = CaptionLabel(summary, self.container)
        diag_head.addWidget(summary_label, 1)
        export_btn = PushButton(FIF.SAVE, "导出报告", self.container)
        export_btn.clicked.connect(self._export_diag_report)
        diag_head.addWidget(export_btn)
        rediag_btn = PushButton(FIF.SYNC, "重新诊断", self.container)
        rediag_btn.clicked.connect(self._emit_changed)
        diag_head.addWidget(rediag_btn)
        self.content.addLayout(diag_head)
        note = CaptionLabel(
            "诊断只读：基于当前扫描结果检查命令程序路径、Shell 扩展组件文件、新式清单组件路径以及用户/系统同名经典项；"
            "提示级问题可能因权限或 PATH 判定出现误报，请结合实际判断。",
            self.container,
        )
        note.setWordWrap(True)
        self.content.addWidget(note)

        if not self._issues:
            self.content.addWidget(
                EmptyState("当前未发现无效项或冲突项。", self.container)
            )
        else:
            for issue in self._issues:
                self.content.addWidget(self._build_issue_card(issue))
        self.content.addStretch(1)

    def _build_profile_card(self, file_path: str) -> SimpleCardWidget:
        card = SimpleCardWidget(self.container)
        outer = QVBoxLayout(card)
        outer.setContentsMargins(18, 14, 18, 14)
        outer.setSpacing(6)
        try:
            data = profile.load_profile_file(file_path)
        except Exception as exc:  # noqa: BLE001
            outer.addWidget(StrongBodyLabel("无法读取方案：" + os.path.basename(file_path), card))
            err = CaptionLabel(f"文件损坏或格式不兼容：{exc}", card)
            err.setWordWrap(True)
            outer.addWidget(err)
            btn_row = QHBoxLayout()
            btn_row.addStretch(1)
            del_btn = PushButton(FIF.DELETE, "删除文件", card)
            del_btn.clicked.connect(lambda checked=False, p=file_path: self._delete_profile_file(p))
            btn_row.addWidget(del_btn)
            outer.addLayout(btn_row)
            return card

        top = QHBoxLayout()
        top.setSpacing(8)
        title = StrongBodyLabel(str(data.get("name", "未命名方案")), card)
        top.addWidget(title, 1)
        top.addWidget(CaptionLabel(f"保存于 {data.get('created_at', '—')}", card), 0, Qt.AlignRight)
        outer.addLayout(top)

        prefs = data.get("preferences", {}) or {}
        theme_txt = {"light": "浅色", "dark": "深色"}.get(prefs.get("theme"), "默认")
        scope_txt = {"user": "当前用户", "machine": "所有用户"}.get(prefs.get("scope"), "默认")
        summary = (
            f"屏蔽列表：当前用户 {len(data.get('blocked_user', []))} 项 · 所有用户 {len(data.get('blocked_machine', []))} 项 · "
            f"经典菜单禁用 {len(data.get('disabled_verbs', []))} 项 · 自定义项 {len(data.get('custom_items', []))} 个 · "
            f"偏好：主题 {theme_txt} / 默认作用域 {scope_txt}"
        )
        sum_label = CaptionLabel(summary, card)
        sum_label.setWordWrap(True)
        outer.addWidget(sum_label)
        file_label = CaptionLabel(os.path.basename(file_path), card)
        outer.addWidget(file_label)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch(1)
        apply_btn = PushButton(FIF.PLAY, "应用方案", card)
        apply_btn.setFixedWidth(100)
        apply_btn.clicked.connect(lambda checked=False, d=data: self._apply_profile(d))
        export_btn = PushButton(FIF.SAVE, "导出文件", card)
        export_btn.setFixedWidth(100)
        export_btn.clicked.connect(
            lambda checked=False, p=file_path, d=data: self._export_profile(p, d)
        )
        del_btn = PushButton(FIF.DELETE, "删除方案", card)
        del_btn.setFixedWidth(100)
        del_btn.clicked.connect(
            lambda checked=False, p=file_path, n=str(data.get("name", "")): self._delete_profile_file(p, n)
        )
        for b in (apply_btn, export_btn, del_btn):
            btn_row.addWidget(b)
        outer.addLayout(btn_row)
        return card

    def _build_issue_card(self, issue: diagnostics.DiagIssue) -> SimpleCardWidget:
        card = SimpleCardWidget(self.container)
        outer = QVBoxLayout(card)
        outer.setContentsMargins(18, 12, 18, 12)
        outer.setSpacing(5)

        top = QHBoxLayout()
        top.setSpacing(8)
        mark = "● 错误" if issue.severity == diagnostics.SEV_ERROR else "○ 提示"
        top.addWidget(CaptionLabel(f"{mark} · {issue.layer} · {issue.category}", card), 1)
        top.addWidget(StrongBodyLabel(issue.title, card), 0, Qt.AlignRight)
        outer.addLayout(top)

        detail = CaptionLabel(issue.detail, card)
        detail.setWordWrap(True)
        outer.addWidget(detail)
        hint = CaptionLabel(issue.hint, card)
        hint.setWordWrap(True)
        outer.addWidget(hint)

        if issue.hive and issue.key_path:
            btn_row = QHBoxLayout()
            btn_row.setSpacing(8)
            btn_row.addStretch(1)
            open_btn = PushButton(FIF.SETTING, "打开注册表", card)
            open_btn.clicked.connect(
                lambda checked=False, h=issue.hive, k=issue.key_path: actions.open_reg_key(self, h, k)
            )
            copy_btn = PushButton(FIF.COPY, "复制路径", card)
            copy_btn.clicked.connect(
                lambda checked=False, h=issue.hive, k=issue.key_path: actions.copy_text(
                    self, actions.full_key(h, k), "注册表路径"
                )
            )
            export_btn = PushButton(FIF.SAVE, "导出 .reg", card)
            export_btn.clicked.connect(
                lambda checked=False, h=issue.hive, k=issue.key_path, t=issue.title: actions.export_reg(
                    self, h, k, f"诊断_{t}"
                )
            )
            for b in (open_btn, copy_btn, export_btn):
                btn_row.addWidget(b)
            outer.addLayout(btn_row)
        return card

    # ---------- 方案操作 ----------
    def _save_current(self) -> None:
        dlg = NameDialog(self.window(), "保存当前为方案")
        if not dlg.exec() or not dlg.result_name:
            return
        name = dlg.result_name
        target = os.path.join(profile.profiles_dir(), profile.profile_filename(name) + ".json")
        if os.path.exists(target) and not self.confirm(
            "覆盖已有方案",
            f"已存在同名方案文件「{os.path.basename(target)}」，是否覆盖？",
            "覆盖",
        ):
            return
        try:
            data = profile.capture_profile(name, self.settings, verbs=classic.scan_verbs())
            profile.save_profile_file(target, data)
        except Exception as exc:  # noqa: BLE001
            self.notify_error("保存方案失败", str(exc))
            return
        self.notify_success("已保存方案", f"方案「{name}」已保存到 {target}")
        self._emit_changed()

    def _import_profile(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self, "导入配置方案", profile.profiles_dir(), "方案文件 (*.json);;所有文件 (*.*)"
        )
        if not filename:
            return
        try:
            data = profile.load_profile_file(filename)
        except Exception as exc:  # noqa: BLE001
            self.notify_error("方案文件无效", str(exc)[:500])
            return
        base = profile.profile_filename(str(data.get("name", "profile")))
        target = os.path.join(profile.profiles_dir(), base + ".json")
        if os.path.abspath(filename) == os.path.abspath(target):
            self.notify_info("方案已存在", f"「{data.get('name')}」已经在方案列表中。")
            return
        counter = 2
        while os.path.exists(target):
            target = os.path.join(profile.profiles_dir(), f"{base}_{counter}.json")
            counter += 1
        try:
            shutil.copyfile(filename, target)
        except Exception as exc:  # noqa: BLE001
            self.notify_error("导入失败", str(exc))
            return
        self.notify_success("已导入方案", f"方案「{data.get('name', '')}」已导入到 {target}")
        self._emit_changed()

    def _export_profile(self, file_path: str, data: dict) -> None:
        export_dir = os.path.join(paths.data_dir(), "exports")
        os.makedirs(export_dir, exist_ok=True)
        default = os.path.join(
            export_dir, profile.profile_filename(str(data.get("name", "profile"))) + ".json"
        )
        filename, _ = QFileDialog.getSaveFileName(self, "导出配置方案", default, "JSON 文件 (*.json)")
        if not filename:
            return
        if not filename.lower().endswith(".json"):
            filename += ".json"
        try:
            with open(filename, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, indent=2)
        except Exception as exc:  # noqa: BLE001
            self.notify_error("导出失败", str(exc))
            return
        self.notify_success("已导出方案", f"方案已导出到：{filename}")

    def _delete_profile_file(self, file_path: str, name: str = "") -> None:
        label = name or os.path.basename(file_path)
        if not self.confirm(
            "删除方案文件",
            f"删除方案「{label}」？\n\n只删除方案 JSON 文件，不会改动当前系统设置或撤销日志。",
            "删除",
        ):
            return
        try:
            os.remove(file_path)
        except Exception as exc:  # noqa: BLE001
            self.notify_error("删除失败", str(exc))
            return
        self.notify_success("已删除方案", f"已删除方案「{label}」。")
        self._emit_changed()

    def _apply_profile(self, data: dict) -> None:
        name = str(data.get("name", "未命名方案"))
        from cms.profile import plan_profile
        try:
            plan = plan_profile(data, self.settings)
        except Exception:
            plan = None
        diff_text = ""
        if plan:
            parts = []
            if plan["blocked_add"]:
                parts.append(f"新增屏蔽 {len(plan['blocked_add'])} 项")
            if plan["blocked_remove"]:
                parts.append(f"移除屏蔽 {len(plan['blocked_remove'])} 项")
            if plan["verbs_disable"]:
                parts.append(f"禁用经典 {len(plan['verbs_disable'])} 项")
            if plan["verbs_enable"]:
                parts.append(f"启用经典 {len(plan['verbs_enable'])} 项")
            if plan["custom_create"]:
                parts.append(f"新增自定义 {len(plan['custom_create'])} 个")
            if plan["custom_update"]:
                parts.append(f"更新自定义 {len(plan['custom_update'])} 个")
            if plan["custom_delete"]:
                parts.append(f"删除自定义 {len(plan['custom_delete'])} 个")
            if plan["prefs"]:
                parts.append("偏好：" + "、".join(f"{k}={v}" for k, v in plan["prefs"].items()))
            if plan["skipped"]:
                parts.append(f"跳过不存在项 {plan['skipped']} 个")
            diff_text = "\n· ".join(parts) if parts else "无差异（当前状态已与方案一致）"
        else:
            diff_text = "差异预览不可用"
        if not self.confirm(
            f"应用配置方案：{name}",
            f"将要执行的变更：\n· {diff_text}\n\n"
            "所有更改都会进入撤销日志，可在「备份与恢复」中逐条撤销或全部还原。是否继续？",
            "应用方案",
        ):
            return
        jrn = journal.Journal()
        try:
            report = profile.apply_profile(data, self.settings, jrn)
        except Exception as exc:  # noqa: BLE001
            self.notify_error("应用方案失败", str(exc)[:500])
            return
        changed = report.preferences_changed
        window = self.window()
        if "theme" in changed and hasattr(window, "apply_theme"):
            try:
                window.apply_theme(changed["theme"])
            except Exception:
                pass
        for page in getattr(window, "_pages", []):
            reload_fn = getattr(page, "reload_preferences", None)
            if callable(reload_fn):
                try:
                    reload_fn()
                except Exception:
                    pass
        if report.errors:
            self.notify_error("方案已部分应用", report.summary()[:700])
        else:
            self.notify_success("方案已应用", report.summary()[:700])
        self._emit_changed()

    def _emit_changed(self) -> None:
        if self.signals is not None:
            self.signals.data_changed.emit()
        else:
            self.refresh()

    def _export_diag_report(self) -> None:
        import json as _json
        import os as _os
        from datetime import datetime
        from cms import paths as _paths
        from PySide6.QtWidgets import QFileDialog
        export_dir = _os.path.join(_paths.data_dir(), "exports")
        _os.makedirs(export_dir, exist_ok=True)
        default = _os.path.join(export_dir, "diagnostic_report.json")
        filename, _ = QFileDialog.getSaveFileName(self, "导出诊断报告", default, "JSON (*.json)")
        if not filename:
            return
        if not filename.lower().endswith(".json"):
            filename += ".json"
        report = {"timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                  "issues": [{"severity": i.severity, "layer": i.layer, "category": i.category,
                              "title": i.title, "detail": i.detail, "hint": i.hint} for i in self._issues],
                  "total": len(self._issues)}
        try:
            with open(filename, "w", encoding="utf-8") as fh:
                _json.dump(report, fh, ensure_ascii=False, indent=2)
        except Exception as exc:
            self.notify_error("导出失败", str(exc)); return
        self.notify_success("已导出诊断报告", f"文件：{filename}（{len(self._issues)} 项发现）")
