"""发送到（SendTo）管理页。"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QHBoxLayout, QStackedWidget

from qfluentwidgets import (
    Action, CaptionLabel, ComboBox, FluentIcon as FIF,
    PushButton, RoundMenu, SearchLineEdit, TransparentToolButton,
)

from cms import journal, sendto
from cms.sendto import SendToEntry
from ui import actions
from ui.dialogs import NameDialog
from ui.pages.base import BasePage
from ui.widgets import EmptyState, FlexTableWidget, MenuCell, SwitchCell, make_item, setup_table


class SendToPage(BasePage):
    page_key = "sendto"

    def __init__(self, signals=None, settings=None, parent=None) -> None:
        super().__init__(
            "发送到管理",
            "管理右键 →「发送到」菜单中的快捷方式。禁用=移入备份目录（可撤销恢复）；支持新建快捷方式。",
            signals, settings, parent,
        )
        self.entries: list[SendToEntry] = []
        self.filtered: list[SendToEntry] = []

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.search = SearchLineEdit(self)
        self.search.setPlaceholderText("搜索名称或目标…")
        self.search.setMinimumWidth(140)
        self.search.setMaximumWidth(320)
        self.search.setClearButtonEnabled(True)
        toolbar.addWidget(self.search, 1)

        self.state_combo = ComboBox(self)
        self.state_combo.addItems(["全部状态", "仅已启用", "仅已禁用"])
        self.state_combo.setFixedWidth(116)
        toolbar.addWidget(self.state_combo)

        self.add_btn = PushButton(FIF.ADD, "新建", self)
        self.add_btn.setFixedWidth(82)
        toolbar.addWidget(self.add_btn)

        self.open_dir_btn = TransparentToolButton(FIF.FOLDER, self)
        self.open_dir_btn.setToolTip("打开 SendTo 目录")
        toolbar.addWidget(self.open_dir_btn)

        self.refresh_btn = TransparentToolButton(FIF.SYNC, self)
        self.refresh_btn.setToolTip("重新扫描")
        toolbar.addWidget(self.refresh_btn)
        self.root_layout.addLayout(toolbar)

        self.stack = QStackedWidget(self)
        self.table = FlexTableWidget(self.stack)
        setup_table(self.table, ["启用", "名称", "目标", "状态"], [58, 200, 300, 100], [58, 110, 140, 80])
        self.empty = EmptyState("没有找到发送到快捷方式", self.stack)
        self.stack.addWidget(self.table)
        self.stack.addWidget(self.empty)
        self.root_layout.addWidget(self.stack, 1)

        self.detail_label = CaptionLabel("选择一行查看目标路径。", self)
        self.detail_label.setWordWrap(True)
        self.root_layout.addWidget(self.detail_label)

        self.search.textChanged.connect(self._apply_filter)
        self.state_combo.currentIndexChanged.connect(self._apply_filter)
        self.add_btn.clicked.connect(self._create_sendto)
        self.open_dir_btn.clicked.connect(lambda: os.startfile(sendto.sendto_dir()))
        self.refresh_btn.clicked.connect(self._manual_refresh)
        self.table.itemSelectionChanged.connect(self._on_selection)
        self.table.itemDoubleClicked.connect(lambda item, col: self._show_more(self.filtered[item.row()], self.table))

    def refresh(self) -> None:
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.entries = sendto.scan_sendto()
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
        state = self.state_combo.currentIndex()
        self.filtered = []
        for e in self.entries:
            if query and query not in (e.name + e.target).lower():
                continue
            if state == 1 and e.in_backup:
                continue
            if state == 2 and not e.in_backup:
                continue
            self.filtered.append(e)
        self._populate()

    def _populate(self) -> None:
        self.table.setRowCount(0)
        self.table.setRowCount(len(self.filtered))
        self.table.doItemsLayout()
        for row, e in enumerate(self.filtered):
            cell = SwitchCell(not e.in_backup, self.table)
            cell.toggled.connect(lambda checked, ent=e, c=cell: self._on_toggle(ent, checked, c))
            self.table.setCellWidget(row, 0, cell)
            self.table.setItem(row, 1, make_item(e.name, e.path))
            self.table.setItem(row, 2, make_item(e.target or "—", e.target))
            self.table.setItem(row, 3, make_item("已禁用" if e.in_backup else "已启用"))
            menu_cell = MenuCell(self.table)
            menu_cell.clicked.connect(lambda ent=e, btn=menu_cell.button: self._show_menu(ent, btn))
            self.table.setCellWidget(row, 4, menu_cell)
        self.schedule_table_relayout()
        self.stack.setCurrentWidget(self.table if self.filtered else self.empty)

    def _on_selection(self) -> None:
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if not rows:
            return
        row = rows[0].row()
        if 0 <= row < len(self.filtered):
            e = self.filtered[row]
            self.detail_label.setText(f"{e.path} → {e.target or '—'}")

    def _show_menu(self, entry: SendToEntry, button) -> None:
        menu = RoundMenu(parent=self)
        if entry.in_backup:
            act = Action(FIF.ACCEPT, "启用", menu)
            act.triggered.connect(lambda: self._toggle(entry, True))
            menu.addAction(act)
        else:
            act = Action(FIF.CANCEL, "禁用", menu)
            act.triggered.connect(lambda: self._toggle(entry, False))
            menu.addAction(act)
        act = Action(FIF.DELETE, "删除", menu)
        act.triggered.connect(lambda: self._delete(entry))
        menu.addAction(act)
        menu.addSeparator()
        act = Action(FIF.FOLDER, "定位目标文件", menu)
        act.triggered.connect(lambda: actions.open_reg_key(self, "", "") if not entry.target else os.startfile(entry.target))
        menu.addAction(act)
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def _on_toggle(self, entry: SendToEntry, checked: bool, cell: SwitchCell) -> None:
        jrn = journal.Journal()
        try:
            if checked:
                sendto.enable_sendto(entry, jrn)
            else:
                sendto.disable_sendto(entry, jrn)
        except Exception as exc:
            cell.set_checked_silent(not checked)
            self.notify_error("操作失败", str(exc))
            return
        self.notify_success("已操作", f"「{entry.name}」已{'启用' if checked else '禁用'}，可在备份与恢复中撤销。")
        self._emit_changed()

    def _toggle_via_menu(self, entry: SendToEntry, enable: bool) -> None:
        jrn = journal.Journal()
        try:
            if enable:
                sendto.enable_sendto(entry, jrn)
                self.notify_success("已启用", f"「{entry.name}」已移回 SendTo。")
            else:
                sendto.disable_sendto(entry, jrn)
                self.notify_success("已禁用", f"「{entry.name}」已移入备份目录。")
        except Exception as exc:
            self.notify_error("操作失败", str(exc))
        self._emit_changed()

    def _delete(self, entry: SendToEntry) -> None:
        if not self.confirm("删除发送到", f"删除「{entry.name}」？可在备份与恢复中撤销恢复。", "删除"):
            return
        jrn = journal.Journal()
        try:
            sendto.delete_sendto(entry, jrn)
        except Exception as exc:
            self.notify_error("删除失败", str(exc))
            return
        self.notify_success("已删除", f"「{entry.name}」已删除，可撤销恢复。")
        self._emit_changed()

    def _create_sendto(self) -> None:
        dlg = NameDialog(self.window(), "新建发送到快捷方式")
        if not dlg.exec() or not dlg.result_name:
            return
        from PySide6.QtWidgets import QFileDialog
        target, _ = QFileDialog.getOpenFileName(self, "选择目标程序或文件")
        if not target:
            return
        jrn = journal.Journal()
        try:
            sendto.create_sendto(dlg.result_name, target, jrn)
        except Exception as exc:
            self.notify_error("创建失败", str(exc))
            return
        self.notify_success("已创建", f"「{dlg.result_name}」已添加到发送到。")
        self._emit_changed()

    def _emit_changed(self) -> None:
        if self.signals is not None:
            self.signals.data_changed.emit()
        else:
            self.refresh()

