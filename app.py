"""ContextMenu Studio（上下文菜单工作台）入口。

双击「Start.bat」或运行：python app.py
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
import traceback
from datetime import datetime
from pathlib import Path

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

PAGE_CHOICES = ["overview", "search", "modern", "classic", "handlers", "backup", "profiles", "sendto", "shellnew", "settings"]


def _fatal_dialog(exc: BaseException) -> None:
    """启动依赖缺失/损坏时的兜底提示：写 data\\startup_error.log + 系统级错误弹窗（不依赖 Qt）。

    设置环境变量 CMS_NO_FATAL_DIALOG=1 可跳过弹窗（供自动化测试使用），日志仍会写入。
    """
    detail = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)).strip()
    log_path = ""
    try:
        from cms import paths

        log_dir = Path(paths.data_dir())
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = str(Path(log_dir) / "startup_error.log")
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(f"\n[{stamp}] {type(exc).__name__}: {exc}\n{detail}\n")
    except Exception:
        log_path = ""

    message = (
        "启动失败：缺少或损坏了必要的运行依赖，无法继续。\n\n"
        f"错误：{type(exc).__name__}: {exc}\n\n"
        "处理建议：\n"
        "1) 使用内置运行时：在项目目录执行\n"
        "   python tools\\build_runtime.py\n"
        "2) 或使用系统 Python 安装依赖：\n"
        "   python -m pip install -r requirements.txt\n\n"
    )
    if log_path:
        message += f"技术细节已写入：{log_path}\n\n"
    message += f"技术细节：\n{detail[-1200:]}"

    if os.environ.get("CMS_NO_FATAL_DIALOG") == "1":
        print(message)
        return
    try:
        MB_ICONERROR = 0x10
        MB_TOPMOST = 0x40000
        ctypes.windll.user32.MessageBoxW(
            None, message, "ContextMenu Studio 启动失败", MB_ICONERROR | MB_TOPMOST
        )
    except Exception:
        print(message)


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
    parser.add_argument("--export-profile", default=None, help="导出当前配置方案到 JSON 文件（CLI 模式）")
    parser.add_argument("--apply-profile", default=None, help="应用指定配置方案 JSON 文件（CLI 模式）")
    parser.add_argument("--scan-report", default=None, help="扫描结果导出为 JSON 报告（CLI 模式）")
    args, _unknown = parser.parse_known_args(argv)
    return args


def _cli_main(args) -> int:
    """无界面模式：导出/应用方案、扫描报告。"""
    import json as _json
    if args.export_profile:
        from cms import classic as _cls, profile as _prof
        data = _prof.capture_profile("CLI导出", {"theme": "light", "scope": "user", "get": lambda k, d=None: d}, verbs=_cls.scan_verbs())
        with open(args.export_profile, "w", encoding="utf-8") as fh:
            _json.dump(data, fh, ensure_ascii=False, indent=2)
        print(f"方案已导出：{args.export_profile}")
        return 0
    if args.apply_profile:
        from cms import journal as _jrn, profile as _prof
        data = _prof.load_profile_file(args.apply_profile)
        jrn = _jrn.Journal()
        report = _prof.apply_profile(data, {"theme": "light", "scope": "user", "get": lambda k, d=None: d, "set": lambda k, v: None}, jrn)
        print(report.summary())
        if report.errors:
            return 1
        return 0
    if args.scan_report:
        from cms import classic as _cls, diagnostics as _diag, handlers as _hd, modern as _md
        modern_entries = _md.scan_modern()
        verbs = _cls.scan_verbs()
        ext_entries = _hd.scan_handlers()
        issues = _diag.diagnose(modern_entries, verbs, ext_entries)
        report = {
            "modern": len(modern_entries), "classic": len(verbs), "handlers": len(ext_entries),
            "issues": [{"severity": i.severity, "layer": i.layer, "category": i.category, "title": i.title, "detail": i.detail} for i in issues],
        }
        with open(args.scan_report, "w", encoding="utf-8") as fh:
            _json.dump(report, fh, ensure_ascii=False, indent=2)
        print(f"扫描报告已导出：{args.scan_report}（{len(issues)} 项发现）")
        return 0
    return -1


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.export_profile or args.apply_profile or args.scan_report:
        return _cli_main(args)

    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ContextMenuStudio.App")
    except Exception:
        pass

    try:
        from PySide6.QtCore import Qt, QTimer
        from PySide6.QtGui import QColor, QFont, QIcon
        from PySide6.QtWidgets import QApplication
    except Exception as exc:
        _fatal_dialog(exc)
        return 1

    # 让 125% / 150% 等非整数系统缩放按真实比例渲染（Qt6 默认已启用高 DPI，这里保证不取整失真）
    try:
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
    except Exception:
        pass

    try:
        from cms import APP_NAME, paths
    except Exception as exc:
        _fatal_dialog(exc)
        return 1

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

    try:
        from ui.main_window import MainWindow
    except Exception as exc:
        _fatal_dialog(exc)
        return 1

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
