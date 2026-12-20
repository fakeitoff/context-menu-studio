"""主窗口：FluentWindow + 左侧导航 + 跨页刷新 + 窗口位置尺寸记忆。"""
from __future__ import annotations

import os

from PySide6.QtCore import QRect, QTimer
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication

from qfluentwidgets import (
    FluentIcon as FIF,
    FluentWindow,
    InfoBar,
    InfoBarPosition,
    NavigationItemPosition,
    Theme,
    setTheme,
)

from cms import APP_NAME, APP_NAME_CN, __version__, paths
from ui.pages.backup import BackupPage
from ui.pages.classic import ClassicPage
from ui.pages.handlers import HandlersPage
from ui.pages.modern import ModernPage
from ui.pages.overview import OverviewPage
from ui.pages.profiles import ProfilesPage
from ui.pages.search import GlobalSearchPage
from ui.pages.sendto import SendToPage
from ui.pages.settings import SettingsPage
from ui.pages.shellnew import ShellNewPage
from ui.settings import AppSettings
from ui.signals import AppSignals

THEME_MAP = {"light": Theme.LIGHT, "dark": Theme.DARK}
MIN_WINDOW_W = 960
MIN_WINDOW_H = 600


class MainWindow(FluentWindow):
    def __init__(self, enable_mica: bool = True, remember_geometry: bool = True) -> None:
        # 必须在创建任何 Fluent 窗口/页面控件之前先应用目标主题：
        # 首次以深色启动时若在 super().__init__() 之后才 setTheme，
        # 页面容器会沿用浅色底导致白底白字（第二次开窗口才正常）。
        settings = AppSettings()
        setTheme(THEME_MAP.get(settings.get("theme", "light"), Theme.LIGHT))
        super().__init__()
        self.setObjectName("mainWindow")
        self.setWindowTitle(f"{APP_NAME} v{__version__} · {APP_NAME_CN}")

        # 关闭页面切换动画（大表格切换时抖动/弹跳效果不舒适）
        self.stackedWidget.setAnimationEnabled(False)
        self.signals = AppSignals(self)
        self.settings = settings

        self._remember_geometry = bool(remember_geometry)
        self._geometry_ready = False
        self._shown_once = False
        self.start_maximized = False

        self.setMinimumSize(MIN_WINDOW_W, MIN_WINDOW_H)
        self._init_window_geometry()

        self._geometry_timer = QTimer(self)
        self._geometry_timer.setSingleShot(True)
        self._geometry_timer.setInterval(650)
        self._geometry_timer.timeout.connect(self._save_window_state)

        icon_path = paths.resource_path("assets", "app.ico")
        if os.path.isfile(icon_path):
            self.setWindowIcon(QIcon(icon_path))

        self.overview_page = OverviewPage(self.signals, self.settings, self)
        self.search_page = GlobalSearchPage(self.signals, self.settings, self)
        self.modern_page = ModernPage(self.signals, self.settings, self)
        self.classic_page = ClassicPage(self.signals, self.settings, self)
        self.handlers_page = HandlersPage(self.signals, self.settings, self)
        self.backup_page = BackupPage(self.signals, self.settings, self)
        self.profiles_page = ProfilesPage(self.signals, self.settings, self)
        self.sendto_page = SendToPage(self.signals, self.settings, self)
        self.shellnew_page = ShellNewPage(self.signals, self.settings, self)
        self.settings_page = SettingsPage(self.signals, self.settings, self)

        self.addSubInterface(self.overview_page, FIF.HOME, "总览")
        self.addSubInterface(self.search_page, FIF.SEARCH, "全局搜索")
        self.addSubInterface(self.modern_page, FIF.APPLICATION, "Win11 新式上下文菜单")
        self.addSubInterface(self.classic_page, FIF.MENU, "经典上下文菜单")
        self.addSubInterface(self.handlers_page, FIF.DEVELOPER_TOOLS, "Shell 扩展")
        self.addSubInterface(self.backup_page, FIF.HISTORY, "备份与恢复")
        self.addSubInterface(self.profiles_page, FIF.LIBRARY, "方案与诊断")
        self.addSubInterface(self.sendto_page, FIF.SHARE, "发送到")
        self.addSubInterface(self.shellnew_page, FIF.DOCUMENT, "新建菜单")
        self.addSubInterface(
            self.settings_page, FIF.SETTING, "设置", NavigationItemPosition.BOTTOM
        )

        self._pages = [
            self.overview_page,
            self.search_page,
            self.modern_page,
            self.classic_page,
            self.handlers_page,
            self.backup_page,
            self.profiles_page,
            self.sendto_page,
            self.shellnew_page,
            self.settings_page,
        ]
        self.signals.data_changed.connect(self._on_data_changed)

        # 全局快捷键：Ctrl+F 随时跳到全局搜索并聚焦搜索框
        self._search_shortcut = QShortcut(QKeySequence("Ctrl+F"), self)
        self._search_shortcut.activated.connect(self._focus_global_search)

        # 左侧导航：窗口宽度 >= 900 时保持展开；最小宽度 960，因此正常拉伸时始终展开
        self.navigationInterface.setExpandWidth(232)
        try:
            self.navigationInterface.setMinimumExpandWidth(900)
        except Exception:
            pass
        try:
            self.navigationInterface.expand(useAni=False)
        except Exception:
            pass

        self.setMicaEffectEnabled(bool(enable_mica))

    # ---------- 窗口位置与尺寸记忆 ----------
    @staticmethod
    def _screen_rects() -> list[QRect]:
        return [s.availableGeometry() for s in QApplication.screens()]

    def _default_geometry(self) -> QRect:
        rects = self._screen_rects()
        avail = rects[0] if rects else QRect(0, 0, 1280, 800)
        width = min(1240, max(MIN_WINDOW_W, avail.width() - 40))
        height = min(820, max(MIN_WINDOW_H, avail.height() - 48))
        x = avail.x() + (avail.width() - width) // 2
        y = avail.y() + (avail.height() - height) // 2
        return QRect(x, y, width, height)

    @staticmethod
    def _geometry_visible(rect: QRect, rects: list[QRect]) -> bool:
        """窗口主体与标题栏至少有一部分落在某个屏幕的工作区内，才算有效位置。"""
        title_height = min(64, rect.height())
        title_rect = QRect(rect.x(), rect.y(), rect.width(), title_height)
        for avail in rects:
            inter = avail.intersected(rect)
            if inter.width() < 180 or inter.height() < 120:
                continue
            title_inter = avail.intersected(title_rect)
            if title_inter.width() >= 180 and title_inter.height() >= 24:
                return True
        return False

    def _init_window_geometry(self) -> None:
        default_rect = self._default_geometry()
        if not self._remember_geometry:
            self.setGeometry(default_rect)
            return

        saved = self.settings.get("window")
        if not isinstance(saved, dict):
            self.setGeometry(default_rect)
            return
        try:
            x, y = int(saved["x"]), int(saved["y"])
            w, h = int(saved["w"]), int(saved["h"])
        except Exception:
            self.setGeometry(default_rect)
            return

        rects = self._screen_rects()
        if not rects:
            self.setGeometry(default_rect)
            return
        max_w = max(r.width() for r in rects)
        max_h = max(r.height() for r in rects)
        w = max(MIN_WINDOW_W, min(w, max_w))
        h = max(MIN_WINDOW_H, min(h, max_h))
        rect = QRect(x, y, w, h)

        if not self._geometry_visible(rect, rects):
            # 上次位置已经跑到屏幕外或尺寸失效：重置到主屏居中
            self.setGeometry(default_rect)
            return

        self.setGeometry(rect)
        self.start_maximized = bool(saved.get("maximized", False))

    def _current_normal_geometry(self) -> QRect:
        if self.isMaximized() or self.isFullScreen():
            return self.normalGeometry()
        return self.geometry()

    def _save_window_state(self) -> None:
        if not self._remember_geometry:
            return
        geo = self._current_normal_geometry()
        if geo.width() < 200 or geo.height() < 100:
            return
        self.settings.set(
            "window",
            {
                "x": geo.x(),
                "y": geo.y(),
                "w": geo.width(),
                "h": geo.height(),
                "maximized": bool(self.isMaximized()),
            },
        )

    def _schedule_geometry_save(self) -> None:
        # 基类构造过程中也会触发 resizeEvent/moveEvent，此时属性尚未初始化
        if not getattr(self, "_remember_geometry", False):
            return
        if not getattr(self, "_geometry_ready", False):
            return
        timer = getattr(self, "_geometry_timer", None)
        if timer is not None:
            timer.start()

    def _enable_geometry_save(self) -> None:
        self._geometry_ready = True

    def moveEvent(self, event) -> None:  # noqa: N802
        super().moveEvent(event)
        self._schedule_geometry_save()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._schedule_geometry_save()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._shown_once:
            self._shown_once = True
            QTimer.singleShot(450, self._enable_geometry_save)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._geometry_timer.stop()
        self._save_window_state()
        super().closeEvent(event)

    # ---------- 主题 ----------
    def _apply_theme(self, mode: str) -> None:
        setTheme(THEME_MAP.get(mode, Theme.LIGHT))

    def apply_theme(self, mode: str) -> None:
        """供设置页调用：立即切换主题并记住选择。"""
        mode = "dark" if mode == "dark" else "light"
        self.settings.set("theme", mode)
        self._apply_theme(mode)

    # ---------- 导航 ----------
    def _focus_global_search(self) -> None:
        self.show_page("search")
        QTimer.singleShot(0, self.search_page.focus_search)

    def show_page(self, key: str) -> None:
        for page in self._pages:
            if page.page_key == key:
                if self.stackedWidget.currentWidget() is page:
                    page.refresh()
                else:
                    self.switchTo(page)
                return

    # ---------- 数据变化 ----------
    def _on_data_changed(self) -> None:
        for page in self._pages:
            page.mark_dirty()
        # 延迟到下一次事件循环再重建当前页，避免在开关自身的信号回调中销毁它
        QTimer.singleShot(0, self._refresh_current)

    def _refresh_current(self) -> None:
        page = self.stackedWidget.currentWidget()
        if page not in self._pages:
            return
        page._loaded = True
        page._dirty = False
        try:
            page.refresh()
        except Exception as exc:  # noqa: BLE001
            InfoBar.error(
                title="刷新失败",
                content=str(exc),
                duration=5000,
                position=InfoBarPosition.TOP_RIGHT,
                parent=self,
            )
