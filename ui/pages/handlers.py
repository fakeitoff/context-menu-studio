"""Shell 扩展处理器管理页（shellex）。"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QSizePolicy,
    QStackedWidget,
)

from qfluentwidgets import (
    CaptionLabel,
    ComboBox,
    FluentIcon as FIF,
    SearchLineEdit,
    TransparentToolButton,
)

from cms import handlers, registry
from cms.models import HandlerEntry
from ui.pages.base import BasePage
from ui.widgets import EmptyState, FlexTableWidget, SwitchCell, make_item, setup_table


class HandlersPage(BasePage):
    page_key = "handlers"

    def __init__(self, signals=None, settings=None, parent=None) -> None:
        super().__init__(
            "Shell 扩展处理器",
            "管理通过 shellex 注册的经典上下文菜单扩展、属性页扩展与拖放扩展（例如 7-Zip、Git、网盘、安全软件注入的菜单）。"
            "屏蔽会在所选作用域写入系统 Blocked 列表，重启资源管理器后生效。",
            signals,
            settings,
            parent,
        )
        self.entries: list[HandlerEntry] = []
        self.filtered: list[HandlerEntry] = []
        self._populating = False

        toolbar = QHBoxLayout()
        toolbar.setSpacing(10)
        self.search = SearchLineEdit(self)
        self.search.setPlaceholderText("搜索扩展名称、CLSID、DLL 路径…")
        self.search.setMinimumWidth(140)
        self.search.setMaximumWidth(300)
        self.search.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.search.setClearButtonEnabled(True)
        toolbar.addWidget(self.search, 1)

        self.type_combo = ComboBox(self)
        self.type_combo.addItems(["全部类型"] + list(handlers.HANDLER_TYPES.values()))
        self.type_combo.setFixedWidth(108)
        toolbar.addWidget(self.type_combo)

        self.loc_combo = ComboBox(self)
        self.loc_combo.addItems(["全部位置"] + [label for label, _ in handlers.HANDLER_BASES])
        self.loc_combo.setFixedWidth(104)
        toolbar.addWidget(self.loc_combo)

        self.scope_combo = ComboBox(self)
        self.scope_combo.addItems(["作用域：当前用户", "作用域：所有用户（需管理员）"])
        self.scope_combo.setFixedWidth(196)
        toolbar.addWidget(self.scope_combo)

        self.refresh_btn = TransparentToolButton(FIF.SYNC, self)
        self.refresh_btn.setToolTip("重新扫描 Shell 扩展处理器")
        toolbar.addWidget(self.refresh_btn)
        self.root_layout.addLayout(toolbar)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(10)
        self.hint_label = CaptionLabel("同一扩展注册在多个位置时，屏蔽会一次影响全部位置。", self)
        meta_row.addWidget(self.hint_label, 1)
        self.count_label = CaptionLabel("扫描中…", self)
        meta_row.addWidget(self.count_label, 0, Qt.AlignRight | Qt.AlignVCenter)
        self.root_layout.addLayout(meta_row)

        self.stack = QStackedWidget(self)
        self.table = FlexTableWidget(self.stack)
        setup_table(
            self.table,
            ["启用", "扩展名称", "类别 · 位置", "来源", "CLSID", "组件路径"],
            [58, 190, 210, 100, 125, 180],
            [58, 120, 110, 88, 100, 120],
        )
        self.empty = EmptyState("没有匹配的 Shell 扩展处理器", self.stack)
        self.stack.addWidget(self.table)
        self.stack.addWidget(self.empty)
        self.root_layout.addWidget(self.stack, 1)

        self.detail_label = CaptionLabel("选择一行查看注册表位置、CLSID 名称与组件路径。", self)
        self.detail_label.setWordWrap(True)
        self.detail_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.root_layout.addWidget(self.detail_label)

        self.search.textChanged.connect(self._apply_filter)
        self.type_combo.currentIndexChanged.connect(self._apply_filter)
        self.loc_combo.currentIndexChanged.connect(self._apply_filter)
        self.refresh_btn.clicked.connect(self._manual_refresh)
        self.table.itemSelectionChanged.connect(self._on_selection)

        scope = self.settings.get("scope", "user")
        self._populating = True
        self.scope_combo.setCurrentIndex(1 if scope == "machine" else 0)
        self._populating = False
        self.scope_combo.currentIndexChanged.connect(self._on_scope_changed)

    # ---------- 数据 ----------
    def refresh(self) -> None:
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.entries = sorted(
                handlers.scan_handlers(),
                key=lambda e: (e.handler_name.lower(), e.hive, e.base_label, e.handler_type_label),
            )
        finally:
            QApplication.restoreOverrideCursor()
        self._apply_filter()

    def _manual_refresh(self) -> None:
        if self.signals is not None:
            self.signals.data_changed.emit()
        else:
            self.refresh()

    def _on_scope_changed(self, index: int) -> None:
        if self._populating:
            return
        self.settings.set("scope", "machine" if index == 1 else "user")

    def _write_scope(self) -> str:
        return "machine" if self.scope_combo.currentIndex() == 1 else "user"

    def _apply_filter(self) -> None:
        tokens = self.search.text().strip().lower().split()
        type_index = self.type_combo.currentIndex()
        loc_index = self.loc_combo.currentIndex()
        result = []
        for e in self.entries:
            if not all(tok in e.search_text for tok in tokens):
                continue
            if type_index > 0 and e.handler_type_label != self.type_combo.currentText():
                continue
            if loc_index > 0 and e.base_label != self.loc_combo.currentText():
                continue
            result.append(e)
        self.filtered = result

        total = len(self.entries)
        blocked = sum(1 for e in self.entries if e.blocked)
        if len(self.filtered) == total:
            self.count_label.setText(f"共 {total} 项 · 已屏蔽 {blocked} 项")
        else:
            self.count_label.setText(f"显示 {len(self.filtered)} / {total} 项 · 已屏蔽 {blocked} 项")
        self._populate()

    def _populate(self) -> None:
        self._populating = True
        try:
            self.table.setRowCount(0)
            self.table.setRowCount(len(self.filtered))
            # 先按最终行数/行高完成一次布局，后续 setCellWidget 直接落在正确行位置
            self.table.doItemsLayout()
            for row, entry in enumerate(self.filtered):
                cell = SwitchCell(entry.enabled, self.table)
                cell.toggled.connect(
                    lambda checked, ent=entry, c=cell: self._on_toggle(ent, checked, c)
                )
                self.table.setCellWidget(row, 0, cell)
                self.table.setItem(
                    row,
                    1,
                    make_item(
                        entry.handler_name,
                        f"注册表项：{entry.raw_key_name}\nCLSID 名称：{entry.clsid_name or '（未注册名称）'}",
                    ),
                )
                self.table.setItem(
                    row,
                    2,
                    make_item(f"{entry.handler_type_label} · {entry.base_label}", entry.key_path),
                )
                self.table.setItem(
                    row, 3, make_item("当前用户" if entry.hive == "user" else "所有用户")
                )
                self.table.setItem(
                    row,
                    4,
                    make_item(
                        entry.clsid[1:9],
                        f"CLSID：{entry.clsid}\n名称：{entry.clsid_name or '—'}",
                    ),
                )
                self.table.setItem(
                    row,
                    5,
                    make_item(
                        os.path.basename(entry.component) or "—",
                        entry.component or "未找到组件路径",
                    ),
                )

            # 新建单元格控件后重排（立即 + 下一事件循环各一次），避免 QTableView 用旧行位置把开关放低 13px
            self.schedule_table_relayout()
            self.stack.setCurrentWidget(self.table if self.filtered else self.empty)
            if not self.filtered:
                self.empty.set_text(
                    "没有匹配当前筛选条件的 Shell 扩展处理器"
                    if (self.search.text().strip() or self.type_combo.currentIndex() > 0 or self.loc_combo.currentIndex() > 0)
                    else "没有扫描到任何 Shell 扩展处理器"
                )
            self._reset_detail()
        finally:
            self._populating = False

    @staticmethod
    def _full_key(entry: HandlerEntry) -> str:
        root = "HKEY_CURRENT_USER" if entry.hive == "user" else "HKEY_LOCAL_MACHINE"
        return f"{root}\\{entry.key_path}"

    def _reset_detail(self) -> None:
        self.detail_label.setText(
            "选择一行查看注册表位置、CLSID 名称与组件路径。" if self.filtered else " "
        )

    def _on_selection(self) -> None:
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if not rows:
            self._reset_detail()
            return
        row = rows[0].row()
        if not (0 <= row < len(self.filtered)):
            return
        e = self.filtered[row]
        self.detail_label.setText(
            f"{self._full_key(e)} · 注册来源：{'当前用户' if e.hive == 'user' else '所有用户'} · "
            f"CLSID：{e.clsid}（{e.clsid_name or '未注册名称'}） · 组件：{e.component or '—'} · "
            f"屏蔽状态：{'已屏蔽（当前用户）' if e.blocked_user else '未屏蔽'} / "
            f"{'已屏蔽（所有用户）' if e.blocked_machine else '未屏蔽（所有用户）'}"
        )

    # ---------- 开关 ----------
    def _on_toggle(self, entry: HandlerEntry, checked: bool, cell: SwitchCell) -> None:
        scope = self._write_scope()
        try:
            op = handlers.set_handler_enabled(entry, checked, scope)
        except PermissionError:
            cell.set_checked_silent(not checked)
            self.notify_error(
                "权限不足",
                "修改「所有用户」作用域需要管理员权限。请在总览或设置页点击「以管理员身份重启」后再试。",
            )
            return
        except Exception as exc:  # noqa: BLE001
            cell.set_checked_silent(not checked)
            self.notify_error("操作失败", str(exc))
            return

        action = "启用" if checked else "屏蔽"
        if op is None:
            self.notify_info("状态未变化", f"「{entry.handler_name}」无需修改。")
        else:
            self.notify_success(
                f"已{action}",
                f"「{entry.handler_name}」（{entry.handler_type_label}）已{action}，已记录原值；重启资源管理器后生效。",
            )
        if self.signals is not None:
            self.signals.data_changed.emit()
