"""跨页面通知信号：任一页面修改注册表后通知主窗口刷新。"""
from __future__ import annotations

from PySide6.QtCore import QObject, Signal


class AppSignals(QObject):
    data_changed = Signal()
