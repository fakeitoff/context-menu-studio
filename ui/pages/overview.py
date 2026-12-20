"""总览页：统计、快捷操作与最近操作记录。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QGridLayout,
    QHBoxLayout,
    QVBoxLayout,
    QWidget,
)

from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    FluentIcon as FIF,
    IconWidget,
    PrimaryPushButton,
    PushButton,
    SimpleCardWidget,
    SmoothScrollArea,
    SubtitleLabel,
)

from cms import classic, handlers, journal, modern, shellutil
from ui.pages.base import BasePage
from ui.widgets import StatCard, clear_layout


class OverviewPage(BasePage):
    page_key = "overview"

    def __init__(self, signals=None, settings=None, parent=None) -> None:
        super().__init__(
            "总览",
            "Windows 上下文菜单工作台 —— 同时管理 Win11 新式上下文菜单、经典上下文菜单与 Shell 扩展处理器。",
            signals,
            settings,
            parent,
        )

        # 整个内容区放进滚动区域，窗口变矮时可滚动，不裁剪内容
        self.scroll = SmoothScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet(
            "QScrollArea{background: transparent; border: none;}"
            "QWidget#overviewContainer{background: transparent;}"
        )
        container = QWidget()
        container.setObjectName("overviewContainer")
        content = QVBoxLayout(container)
        content.setContentsMargins(0, 0, 6, 8)
        content.setSpacing(12)
        self.scroll.setWidget(container)
        self.root_layout.addWidget(self.scroll, 1)

        # 说明卡片
        info_card = SimpleCardWidget(container)
        info_layout = QHBoxLayout(info_card)
        info_layout.setContentsMargins(20, 16, 20, 16)
        info_layout.setSpacing(14)
        info_icon = IconWidget(FIF.INFO, info_card)
        info_icon.setFixedSize(22, 22)
        info_layout.addWidget(info_icon, 0, Qt.AlignTop)
        info_text = BodyLabel(
            "Win11 的上下文菜单分两层：默认的圆角「新式上下文菜单」直接鼠标右键就会出现，由 MSIX 应用清单声明"
            "（例如 ChatGPT 的「Open project in ChatGPT」）；旧版「经典菜单」需要 鼠标右键 →「显示更多选项」，"
            "或按住 Shift 再鼠标右键 / 按 Shift+F10 才会打开，由注册表 shell\\verb 与 Shell 扩展（shellex）决定。"
            "本工具两层都能扫描和管理；每次改动先记录原值，可逐条撤销或一键还原，不删除系统原有注册表键或文件。",
            info_card,
        )
        info_text.setWordWrap(True)
        info_layout.addWidget(info_text, 1)
        content.addWidget(info_card)

        # 统计卡片
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        self.card_modern = StatCard("新式上下文菜单", "项", container)
        self.card_classic = StatCard("经典上下文菜单", "项", container)
        self.card_handlers = StatCard("Shell 扩展处理器", "项", container)
        self.card_journal = StatCard("已记录的更改", "步", container)
        for col, card in enumerate(
            (self.card_modern, self.card_classic, self.card_handlers, self.card_journal)
        ):
            grid.addWidget(card, 0, col)
            grid.setColumnStretch(col, 1)
        content.addLayout(grid)

        # 快捷操作
        action_card = SimpleCardWidget(container)
        action_layout = QVBoxLayout(action_card)
        action_layout.setContentsMargins(20, 16, 20, 18)
        action_layout.setSpacing(12)
        action_layout.addWidget(SubtitleLabel("快捷操作", action_card))

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.btn_scan = PrimaryPushButton(FIF.SYNC, "重新扫描全部", action_card)
        self.btn_restart = PushButton(FIF.HISTORY, "重启资源管理器", action_card)
        self.btn_restore = PushButton(FIF.RETURN, "还原全部更改", action_card)
        self.btn_admin = PushButton(FIF.CERTIFICATE, "以管理员身份重启", action_card)
        for btn in (self.btn_scan, self.btn_restart, self.btn_restore, self.btn_admin):
            btn_row.addWidget(btn)
        btn_row.addStretch(1)
        action_layout.addLayout(btn_row)

        self.perm_label = CaptionLabel("", action_card)
        self.perm_label.setWordWrap(True)
        action_layout.addWidget(self.perm_label)
        content.addWidget(action_card)

        # 最近操作
        recent_card = SimpleCardWidget(container)
        recent_layout = QVBoxLayout(recent_card)
        recent_layout.setContentsMargins(20, 16, 20, 16)
        recent_layout.setSpacing(10)
        recent_layout.addWidget(SubtitleLabel("最近操作", recent_card))
        self.recent_items_layout = QVBoxLayout()
        self.recent_items_layout.setSpacing(6)
        recent_layout.addLayout(self.recent_items_layout)
        content.addWidget(recent_card)
        content.addStretch(1)

        self.btn_scan.clicked.connect(self._rescan)
        self.btn_restart.clicked.connect(self._restart_explorer)
        self.btn_restore.clicked.connect(self._restore_all)
        self.btn_admin.clicked.connect(self._relaunch_admin)

    # ---------- 刷新 ----------
    def refresh(self) -> None:
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            modern_entries = modern.scan_modern()
            verbs = classic.scan_verbs()
            ext_entries = handlers.scan_handlers()
            jrn = journal.Journal()
        finally:
            QApplication.restoreOverrideCursor()

        modern_blocked = sum(1 for e in modern_entries if e.blocked)
        classic_disabled = sum(1 for e in verbs if not e.enabled)
        handlers_blocked = sum(1 for e in ext_entries if e.blocked)

        self.card_modern.set_value(len(modern_entries), f"已屏蔽 {modern_blocked} 项")
        self.card_classic.set_value(len(verbs), f"已禁用 {classic_disabled} 项")
        self.card_handlers.set_value(len(ext_entries), f"已屏蔽 {handlers_blocked} 项")
        self.card_journal.set_value(
            jrn.active_change_count,
            f"{len(jrn.active_ops)} 次操作可撤销" if jrn.active_ops else "暂无未撤销的更改",
        )

        admin = shellutil.is_admin()
        os_name, build, ubr = shellutil.shell_version_info()
        version_text = f"{os_name} Build {build}.{ubr}" if build else os_name
        self.perm_label.setText(
            f"当前权限：{'管理员' if admin else '标准用户'} · {version_text} · "
            f"数据目录已记录 {len(jrn.ops)} 条操作"
            + ("" if admin else " · 修改系统级项目时请点击「以管理员身份重启」")
        )
        self.btn_admin.setEnabled(not admin)
        self.btn_restore.setEnabled(bool(jrn.active_ops))
        if not admin:
            self.btn_admin.setToolTip("当前是标准用户，点击后通过 UAC 以管理员身份重新启动")
        else:
            self.btn_admin.setToolTip("当前已经是管理员身份")

        clear_layout(self.recent_items_layout)
        recent = list(reversed(jrn.ops[-5:]))
        if not recent:
            empty = CaptionLabel(
                "还没有任何更改记录。在「Win11 新式上下文菜单 / 经典上下文菜单 / Shell 扩展」中切换开关后，"
                "这里会自动记录原值，可随时撤销。",
                self,
            )
            empty.setWordWrap(True)
            self.recent_items_layout.addWidget(empty)
            return
        for op in recent:
            row = BodyLabel(
                f"{'●' if not op.undone else '○'}  {op.time}    {op.title}"
                + ("（已撤销）" if op.undone else ""),
                self,
            )
            row.setWordWrap(True)
            self.recent_items_layout.addWidget(row)

    # ---------- 快捷操作 ----------
    def _rescan(self) -> None:
        if self.signals is not None:
            self.signals.data_changed.emit()
        else:
            self.refresh()

    def _restart_explorer(self) -> None:
        if self.confirm(
            "重启资源管理器",
            "将结束并重新启动 explorer.exe，桌面和任务栏会短暂消失后恢复。是否继续？",
            "立即重启",
        ):
            ok = shellutil.restart_explorer()
            if ok:
                self.notify_success("已重启资源管理器", "新的上下文菜单设置已生效。")
            else:
                self.notify_error(
                    "重启失败", "未检测到资源管理器进程，请按 Ctrl+Shift+Esc 手动启动 explorer.exe。"
                )

    def _restore_all(self) -> None:
        jrn = journal.Journal()
        if not jrn.active_ops:
            self.notify_info("无需还原", "当前没有尚未撤销的更改。")
            return
        if not self.confirm(
            "还原全部更改",
            f"将按逆序撤销 {len(jrn.active_ops)} 次操作（共 {jrn.active_change_count} 步注册表修改），"
            "恢复到本工具修改前的状态。是否继续？",
            "全部还原",
        ):
            return
        count, errors = jrn.restore_all()
        if errors:
            self.notify_error("部分还原失败", "；".join(errors[:2]))
        elif count:
            self.notify_success("已全部还原", f"已撤销 {count} 次操作，重启资源管理器后生效。")
        if self.signals is not None:
            self.signals.data_changed.emit()
        else:
            self.refresh()

    def _relaunch_admin(self) -> None:
        if shellutil.is_admin():
            self.notify_info("已是管理员", "当前进程已经以管理员身份运行。")
            return
        if self.confirm(
            "以管理员身份重启",
            "将以管理员权限重新启动本工具（会弹出 UAC 确认框），当前窗口关闭，提权成功后会在当前页面重新打开。",
            "继续",
        ):
            self._save_geometry_before_quit()
            if shellutil.relaunch_as_admin(["--page", self.page_key]):
                QApplication.quit()
            else:
                self.notify_error(
                    "启动失败",
                    shellutil.get_last_relaunch_error() or "无法请求管理员权限，可能已取消 UAC 提示。",
                )

    def _save_geometry_before_quit(self) -> None:
        window = self.window()
        save = getattr(window, "_save_window_state", None)
        if callable(save):
            save()
