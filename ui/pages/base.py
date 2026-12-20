"""页面基类：统一标题区、懒加载刷新、通知与确认对话框。"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from qfluentwidgets import (
    CaptionLabel,
    InfoBar,
    InfoBarPosition,
    MessageBox,
    TitleLabel,
)

from ui.settings import AppSettings
from ui.signals import AppSignals


class BasePage(QWidget):
    page_key = ""

    def __init__(
        self,
        title: str,
        subtitle: str,
        signals: AppSignals | None = None,
        settings: AppSettings | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName(f"page_{self.__class__.__name__}")
        self.signals = signals
        self.settings = settings or AppSettings()
        self._loaded = False
        self._dirty = True

        root = QVBoxLayout(self)
        root.setContentsMargins(34, 28, 34, 22)
        root.setSpacing(12)
        self.root_layout = root

        head = QHBoxLayout()
        head.setSpacing(12)
        title_col = QVBoxLayout()
        title_col.setSpacing(4)
        self.title_label = TitleLabel(title, self)
        self.subtitle_label = CaptionLabel(subtitle, self)
        self.subtitle_label.setWordWrap(True)
        title_col.addWidget(self.title_label)
        title_col.addWidget(self.subtitle_label)
        head.addLayout(title_col, 1)

        self.head_actions = QHBoxLayout()
        self.head_actions.setSpacing(8)
        self.head_actions.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        head.addLayout(self.head_actions)
        root.addLayout(head)

    # ---------- 表格重排 ----------
    @staticmethod
    def _relayout_table(table) -> None:
        """重新计算表格行/单元格控件位置（QTableView 在重建单元格控件后可能沿用旧行位置）。"""
        try:
            table.doItemsLayout()
            table.viewport().update()
        except RuntimeError:
            pass

    def schedule_table_relayout(self) -> None:
        table = getattr(self, "table", None)
        if table is None:
            return
        self._relayout_table(table)
        QTimer.singleShot(0, lambda t=table: self._relayout_table(t))

    # ---------- 懒加载 ----------
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._loaded or self._dirty:
            self._loaded = True
            self._dirty = False
            self.refresh()

    def mark_dirty(self) -> None:
        self._dirty = True

    def refresh(self) -> None:  # pragma: no cover - 子类实现
        raise NotImplementedError

    # ---------- 通知 ----------
    def notify_success(self, title: str, content: str) -> None:
        InfoBar.success(
            title=title,
            content=content,
            duration=2800,
            position=InfoBarPosition.TOP_RIGHT,
            parent=self.window(),
        )

    def notify_info(self, title: str, content: str) -> None:
        InfoBar.info(
            title=title,
            content=content,
            duration=2800,
            position=InfoBarPosition.TOP_RIGHT,
            parent=self.window(),
        )

    def notify_error(self, title: str, content: str) -> None:
        InfoBar.error(
            title=title,
            content=content,
            duration=5200,
            position=InfoBarPosition.TOP_RIGHT,
            parent=self.window(),
        )

    def confirm(self, title: str, content: str, yes_text: str = "确定") -> bool:
        box = MessageBox(title, content, self.window())
        box.yesButton.setText(yes_text)
        box.cancelButton.setText("取消")
        return bool(box.exec())
