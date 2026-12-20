"""后台扫描线程：避免在 UI 线程中扫描注册表导致界面卡顿。"""
from __future__ import annotations

from PySide6.QtCore import QThread, Signal


class ScanWorker(QThread):
    """在后台线程执行扫描函数，完成后通过信号通知 UI 线程。"""

    scan_done = Signal(object)  # 扫描结果（list 或 Exception）

    def __init__(self, func, *args, parent=None):
        super().__init__(parent)
        self._func = func
        self._args = args

    def run(self):
        try:
            result = self._func(*self._args)
            self.scan_done.emit(result)
        except Exception as exc:
            self.scan_done.emit(exc)
