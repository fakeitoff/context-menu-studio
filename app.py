"""ContextMenu Studio（上下文菜单工作台）入口。

双击「启动.bat」或运行：python app.py
开发/验证参数：
  --page modern                     启动时直接打开指定页面
  --screenshot out.png              截取指定页面后自动退出（配合 --screenshot-page）
  --screenshot-size 980x680         截图时指定窗口逻辑尺寸（用于验证弹性布局）
"""
from __future__ import annotations

import argparse
import ctypes
import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

PAGE_CHOICES = ["overview", "search", "modern", "classic", "handlers", "backup", "profiles", "settings"]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="ContextMenuStudio", add_help=True)
    try:
        from cms import __version__ as _ver
    except Exception:
        _ver = "1.0.0"
    parser.add_argument(
        "--version", action="version", version=f"ContextMenu Studio {_ver} (上下文菜单工作台)"
    )
    parser.add_argument("--page", choices=PAGE_CHOICES, default=None, help="启动后打开的页面")
    parser.add_argument("--screenshot", default=None, help="截取窗口保存到指定 PNG 后退出")
    parser.add_argument("--screenshot-page", choices=PAGE_CHOICES, default="overview")
    parser.add_argument("--screenshot-delay", type=int, default=1500)
    parser.add_argument("--screenshot-size", default=None, help="截图窗口逻辑尺寸，例如 980x680")
    args, _unknown = parser.parse_known_args(argv)
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ContextMenuStudio.App")
    except Exception:
        pass

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtGui import QColor, QFont, QIcon
    from PySide6.QtWidgets import QApplication

    # 让 125% / 150% 等非整数系统缩放按真实比例渲染（Qt6 默认已启用高 DPI，这里保证不取整失真）
    try:
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
    except Exception:
        pass

    from cms import APP_NAME, paths

    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("ContextMenuStudio")
    try:
        app.setFont(QFont("Microsoft YaHei UI", 10))
    except Exception:
        pass
    icon_path = paths.resource_path("assets", "app.ico")
    if os.path.isfile(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    from ui.main_window import MainWindow

    screenshot_mode = bool(args.screenshot)
    # 截图验证时关闭 Mica（透明材质无法被 widget.grab 正确截取）且不读写窗口位置记忆
    window = MainWindow(enable_mica=not screenshot_mode, remember_geometry=not screenshot_mode)

    if screenshot_mode:
        from qfluentwidgets import isDarkTheme

        window.setBackgroundColor(QColor("#202020" if isDarkTheme() else "#F3F3F3"))

    # 恢复最大化状态；否则按（记忆的或默认的）位置尺寸显示
    if window.start_maximized:
        window.showMaximized()
    else:
        window.show()

    if screenshot_mode:
        def shoot() -> None:
            # 等主窗口完成显示/主题样式初始化后再切页（深色主题下预切页会导致页面样式未生效）
            window.show_page(args.screenshot_page)
            if args.screenshot_size:
                try:
                    sw, sh = (int(x) for x in args.screenshot_size.lower().split("x", 1))
                    window.resize(max(window.minimumWidth(), sw), max(window.minimumHeight(), sh))
                    screen = app.primaryScreen()
                    if screen is not None:
                        avail = screen.availableGeometry()
                        window.move(
                            avail.x() + max(0, (avail.width() - window.width()) // 2),
                            avail.y() + max(0, (avail.height() - window.height()) // 2),
                        )
                except Exception:
                    pass

            def save() -> None:
                window.raise_()
                window.activateWindow()
                for _ in range(5):
                    QApplication.processEvents()
                out_path = os.path.abspath(args.screenshot)
                os.makedirs(os.path.dirname(out_path), exist_ok=True)
                window.grab().save(out_path)
                app.quit()

            QTimer.singleShot(max(900, int(args.screenshot_delay)), save)

        QTimer.singleShot(350, shoot)
    elif args.page:
        QTimer.singleShot(0, lambda: window.show_page(args.page or "overview"))

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
