"""新建菜单（ShellNew）管理页。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QHBoxLayout, QStackedWidget

from qfluentwidgets import (
    CaptionLabel, ComboBox, FluentIcon as FIF,
    SearchLineEdit, TransparentToolButton,
)

from cms import journal, shellnew
from ui.pages.base import BasePage
from ui.widgets import EmptyState, FlexTableWidget, make_item, setup_table


class ShellNewPage(BasePage):
    page_key = "shellnew"

    def __init__(self, signals=None, settings=None, parent=None) -> None:
        super().__init__(
            "新建菜单管理",
            "管理右键「新建」子菜单中的项目（ShellNew 注册）。禁用=删除 ShellNew 键（快照可撤销恢复）。",
            signals, settings, parent,
        )
        self.entries: list = []
        self.filtered: list = []

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.search = SearchLineEdit(self)
        self.search.setPlaceholderText("搜索扩展名…")
        self.search.setMinimumWidth(140)
        self.search.setMaximumWidth(300)
        self.search.setClearButtonEnabled(True)
        toolbar.addWidget(self.search, 1)

        self.hive_combo = ComboBox(self)
        self.hive_combo.addItems(["全部来源", "当前用户", "所有用户"])
        self.hive_combo.setFixedWidth(110)
        toolbar.addWidget(self.hive_combo)

        self.refresh_btn = TransparentToolButton(FIF.SYNC, self)
        self.refresh_btn.setToolTip("重新扫描 ShellNew 注册")
        toolbar.addWidget(self.refresh_btn)
        self.root_layout.addLayout(toolbar)

        self.count_label = CaptionLabel("扫描中…", self)
        self.count_label.setWordWrap(True)
        self.root_layout.addWidget(self.count_label)

        self.stack = QStackedWidget(self)
        self.table = FlexTableWidget(self.stack)
        setup_table(self.table, ["状态", "扩展名", "来源", "类型", "值"], [58, 120, 100, 120, 300], [58, 90, 80, 90, 150])
        self.empty = EmptyState("没有扫描到 ShellNew 注册", self.stack)
        self.stack.addWidget(self.table)
        self.stack.addWidget(self.empty)
        self.root_layout.addWidget(self.stack, 1)

        self.detail_label = CaptionLabel("选择一行查看 ShellNew 注册详情。", self)
        self.detail_label.setWordWrap(True)
        self.root_layout.addWidget(self.detail_label)

        self.search.textChanged.connect(self._apply_filter)
        self.hive_combo.currentIndexChanged.connect(self._apply_filter)
        self.refresh_btn.clicked.connect(self._manual_refresh)
        self.table.itemSelectionChanged.connect(self._on_selection)

    def refresh(self) -> None:
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.entries = shellnew.scan_shellnew()
        finally:
            QApplication.restoreOverrideCursor()
        self._apply_filter()

    def _manual_refresh(self) -> None:
        if self.signals is not None:
            self.signals.data_changed.emit()
        else:
            self.refresh()

    def _apply_filter(self) -> None:
        query = self.search.text().strip().lower()
        hive_idx = self.hive_combo.currentIndex()
        self.filtered = []
        for e in self.entries:
            if query and query not in e.ext.lower():
                continue
            if hive_idx == 1 and e.hive != "user":
                continue
            if hive_idx == 2 and e.hive != "machine":
                continue
            self.filtered.append(e)
        self.count_label.setText(f"共 {len(self.entries)} 项 · 显示 {len(self.filtered)} 项")
        self._populate()

    def _populate(self) -> None:
        self.table.setRowCount(0)
        self.table.setRowCount(len(self.filtered))
        self.table.doItemsLayout()
        for row, e in enumerate(self.filtered):
            self.table.setItem(row, 0, make_item("已启用", f"ShellNew 注册存在"))
            self.table.setItem(row, 1, make_item(e.ext))
            self.table.setItem(row, 2, make_item("当前用户" if e.hive == "user" else "所有用户"))
            types = []
            if "NullFile" in e.values: types.append("空文件")
            if "FileName" in e.values: types.append("模板文件")
            if "Command" in e.values: types.append("命令")
            if "Directory" in e.values: types.append("目录")
            self.table.setItem(row, 3, make_item("、".join(types) or "—", str(e.values)))
            val_str = " | ".join(f"{k}={v}" for k, v in e.values.items())
            self.table.setItem(row, 4, make_item(val_str[:60] or "—", val_str))
        self.schedule_table_relayout()
        self.stack.setCurrentWidget(self.table if self.filtered else self.empty)

    def _on_selection(self) -> None:
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if not rows:
            return
        row = rows[0].row()
        if 0 <= row < len(self.filtered):
            e = self.filtered[row]
            root = "HKCU" if e.hive == "user" else "HKLM"
            self.detail_label.setText(f"{root}\\{e.key_path} · 类型：{str(e.values)}")

    def _toggle_disable(self, entry) -> None:
        if not self.confirm(f"禁用新建菜单：{entry.ext}",
                            f"将删除 ShellNew 注册（{entry.ext}），快照可撤销恢复。", "禁用"):
            return
        jrn = journal.Journal()
        try:
            shellnew.disable_shellnew(entry, jrn)
        except Exception as exc:
            self.notify_error("禁用失败", str(exc))
            return
        self.notify_success("已禁用", f"「{entry.ext}」新建菜单已禁用，可在备份与恢复中撤销。")
        self._emit_changed()
