"""设置与关于页。"""
from __future__ import annotations

import json
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QVBoxLayout,
    QWidget,
)

from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    ComboBox,
    FluentIcon as FIF,
    PrimaryPushButton,
    PushButton,
    SimpleCardWidget,
    SmoothScrollArea,
    StrongBodyLabel,
    Theme,
    setTheme,
)

from cms import APP_NAME, APP_NAME_CN, __version__, paths, shellutil
from cms.paths import history_path
from ui.pages.base import BasePage

THEME_OPTIONS = [("light", "浅色（白色）", Theme.LIGHT), ("dark", "深色（黑色）", Theme.DARK)]


class SettingsPage(BasePage):
    page_key = "settings"

    def __init__(self, signals=None, settings=None, parent=None) -> None:
        super().__init__(
            "设置",
            "外观主题、权限管理、数据目录与工具说明。",
            signals,
            settings,
            parent,
        )

        scroll = SmoothScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet(
            "QScrollArea{background: transparent; border: none;}"
            "QWidget#settingsContainer{background: transparent;}"
        )
        container = QWidget()
        container.setObjectName("settingsContainer")
        col = QVBoxLayout(container)
        col.setContentsMargins(0, 0, 6, 8)
        col.setSpacing(12)
        col.setAlignment(Qt.AlignTop)

        # ----- 外观 -----
        card_theme, lay_theme = self._make_card(
            "外观主题",
            "只提供浅色（白色）与深色（黑色）两种界面方案，点击后立即生效并记住选择；"
            "首次运行时自动采用系统当前明暗。",
        )
        theme_row = QHBoxLayout()
        theme_row.setSpacing(12)
        self.theme_combo = ComboBox(card_theme)
        self.theme_combo.addItems([label for _, label, _ in THEME_OPTIONS])
        self.theme_combo.setFixedWidth(180)
        current_theme = self.settings.get("theme", "light")
        for index, (key, _, _) in enumerate(THEME_OPTIONS):
            if key == current_theme:
                self.theme_combo.setCurrentIndex(index)
                break
        self.theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        theme_row.addWidget(self.theme_combo)
        theme_row.addStretch(1)
        lay_theme.addLayout(theme_row)
        col.addWidget(card_theme)

        # ----- 权限 -----
        card_perm, lay_perm = self._make_card(
            "管理员权限",
            "「所有用户」作用域的屏蔽，以及注册在 HKEY_LOCAL_MACHINE 下的系统级经典上下文菜单项，"
            "都需要管理员权限才能修改。点击下方按钮会弹出 UAC 确认框并以管理员身份重新启动本工具。",
        )
        self.perm_caption = CaptionLabel("", card_perm)
        self.perm_caption.setWordWrap(True)
        lay_perm.addWidget(self.perm_caption)
        perm_row = QHBoxLayout()
        perm_row.setSpacing(10)
        self.btn_admin = PrimaryPushButton(FIF.CERTIFICATE, "以管理员身份重启", card_perm)
        self.btn_restart = PushButton(FIF.SYNC, "重启资源管理器", card_perm)
        perm_row.addWidget(self.btn_admin)
        perm_row.addWidget(self.btn_restart)
        perm_row.addStretch(1)
        lay_perm.addLayout(perm_row)
        col.addWidget(card_perm)

        # ----- 数据 -----
        card_data, lay_data = self._make_card(
            "数据与备份",
            "设置文件、撤销日志与导出的备份都保存在程序目录下的 data 文件夹中，"
            "不写入系统用户目录，也不上传网络。"
            "更改记录包含每一步注册表值的原值与新值，可用于核对或手动恢复。",
        )
        self.path_caption = CaptionLabel("", card_data)
        self.path_caption.setWordWrap(True)
        self.path_caption.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay_data.addWidget(self.path_caption)
        data_row = QHBoxLayout()
        data_row.setSpacing(10)
        self.btn_open_dir = PushButton(FIF.FOLDER, "打开数据目录", card_data)
        self.btn_open_history = PushButton(FIF.DOCUMENT, "定位 history.json", card_data)
        data_row.addWidget(self.btn_open_dir)
        data_row.addWidget(self.btn_open_history)
        data_row.addStretch(1)
        lay_data.addLayout(data_row)
        col.addWidget(card_data)

        # ----- 关于 -----
        card_about, lay_about = self._make_card(
            f"关于 {APP_NAME}（{APP_NAME_CN}） v{__version__}",
            "同时管理 Windows 11 新式上下文菜单（MSIX 打包应用的 FileExplorerContextMenus）与经典上下文菜单"
            "（shell\\verb 与 shellex 扩展处理器），并统一提供备份、撤销与全部还原。",
        )
        about_mech = BodyLabel(
            "菜单分层：新式上下文菜单直接鼠标右键就显示；经典菜单与 Shell 扩展（shellex）需要 鼠标右键 →「显示更多选项」，"
            "或按住 Shift 再鼠标右键 / Shift+F10 才会出现。新式项与 Shell 扩展处理器通过在 Shell Extensions\\Blocked 列表"
            "写入 {CLSID} 屏蔽；经典上下文菜单项通过写入 LegacyDisable 隐藏、通过清理 LegacyDisable / ProgrammaticAccessOnly 恢复。"
            "所有修改都会先记录原值，写入中断时自动回滚。本工具不删除注册表键或文件、不安装服务、不联网。",
            card_about,
        )
        about_mech.setWordWrap(True)
        lay_about.addWidget(about_mech)
        about_ref = CaptionLabel(
            "实现：Python 3 + PySide6 + QFluentWidgets。功能参考并致谢两个 MIT 开源项目："
            "BluePointLilac/ContextMenuManager（经典上下文菜单管理）与 "
            "branhill/windows-11-context-menu-manager（Win11 新式上下文菜单屏蔽）。",
            card_about,
        )
        about_ref.setWordWrap(True)
        lay_about.addWidget(about_ref)
        # 运行时信息（读取 runtime/manifest.json）
        runtime_info = self._load_runtime_info()
        if runtime_info:
            runtime_text = (
                f"内置运行时：Python {runtime_info.get('python', '?')} · "
                f"PySide6 {runtime_info.get('packages', {}).get('PySide6', '?')} · "
                f"QFluentWidgets {runtime_info.get('packages', {}).get('PySide6-Fluent-Widgets', '?')} · "
                f"构建时间 {runtime_info.get('built_at', '?')}"
            )
            runtime_label = CaptionLabel(runtime_text, card_about)
            runtime_label.setWordWrap(True)
            lay_about.addWidget(runtime_label)

        about_warn = CaptionLabel(
            "温馨提示：修改注册表仍有一定风险，首次使用前建议先创建系统还原点。"
            "若某项修改后没有立即生效，请重启资源管理器或重新登录。",
            card_about,
        )
        about_warn.setWordWrap(True)
        lay_about.addWidget(about_warn)
        col.addWidget(card_about)

        scroll.setWidget(container)
        self.root_layout.addWidget(scroll, 1)

        self.btn_admin.clicked.connect(self._relaunch_admin)
        self.btn_restart.clicked.connect(self._restart_explorer)
        self.btn_open_dir.clicked.connect(lambda: shellutil.open_folder(paths.data_dir()))
        self.btn_open_history.clicked.connect(self._reveal_history)

    @staticmethod
    def _make_card(title: str, caption: str):
        card = SimpleCardWidget()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 16, 20, 18)
        layout.setSpacing(8)
        layout.addWidget(StrongBodyLabel(title, card))
        cap = CaptionLabel(caption, card)
        cap.setWordWrap(True)
        layout.addWidget(cap)
        return card, layout

    # ---------- 刷新 ----------
    def refresh(self) -> None:
        admin = shellutil.is_admin()
        self.perm_caption.setText(
            f"当前状态：{'管理员身份' if admin else '标准用户（未提权）'}"
            + ("。已拥有修改系统级项目所需的全部权限。" if admin else "。用户级（HKCU）项目无需管理员即可修改。")
        )
        self.btn_admin.setEnabled(not admin)
        self.btn_admin.setText("当前已是管理员" if admin else "以管理员身份重启")
        self.path_caption.setText(
            f"数据目录：{paths.data_dir()}\n撤销日志：{history_path()}"
        )
        self.btn_open_history.setEnabled(os.path.isfile(history_path()))

    # ---------- 事件 ----------
    def _on_theme_changed(self, index: int) -> None:
        if not (0 <= index < len(THEME_OPTIONS)):
            return
        key, _, theme = THEME_OPTIONS[index]
        self.settings.set("theme", key)
        setTheme(theme)

    def _relaunch_admin(self) -> None:
        if shellutil.is_admin():
            self.notify_info("已是管理员", "当前进程已经以管理员身份运行。")
            return
        if self.confirm(
            "以管理员身份重启",
            "将以管理员权限重新启动本工具（会弹出 UAC 确认框），当前窗口关闭，提权成功后会在当前页面重新打开。",
            "继续",
        ):
            save = getattr(self.window(), "_save_window_state", None)
            if callable(save):
                save()
            if shellutil.relaunch_as_admin(["--page", self.page_key]):
                QApplication.quit()
            else:
                self.notify_error(
                    "启动失败",
                    shellutil.get_last_relaunch_error() or "无法请求管理员权限，可能已取消 UAC 提示。",
                )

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

    def _reveal_history(self) -> None:
        if not os.path.isfile(history_path()):
            self.notify_info("暂无记录", "还没有生成 history.json。")
            return
        shellutil.reveal_in_explorer(history_path())


    def _load_runtime_info(self) -> dict | None:
        """读取 runtime/manifest.json 返回运行时构建信息（不存在返回 None）。"""
        import os
        manifest_path = os.path.join(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "runtime", "manifest.json"))
        if not os.path.isfile(manifest_path):
            return None
        try:
            with open(manifest_path, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            return None
