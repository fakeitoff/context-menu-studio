"""Win11 新式上下文菜单管理页。"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
)

from qfluentwidgets import (
    CaptionLabel,
    ComboBox,
    FluentIcon as FIF,
    SearchLineEdit,
    TransparentToolButton,
)

from cms import modern
from ui.pages.base import BasePage
from ui.widgets import EmptyState, FlexTableWidget, SwitchCell, make_item, setup_table


class ModernPage(BasePage):
    page_key = "modern"

    def __init__(self, signals=None, settings=None, parent=None) -> None:
        super().__init__(
            "Win11 新式上下文菜单",
            "管理 MSIX/打包应用声明的 Windows 11 圆角上下文菜单项（如 ChatGPT 的「Open project in ChatGPT」）。"
            "屏蔽写入系统官方 Blocked 列表，可随时恢复；重启资源管理器后生效。",
            signals,
            settings,
            parent,
        )
        self.entries: list[modern.ModernEntry] = []
        self.filtered: list[modern.ModernEntry] = []
        self._populating = False

        # 工具栏
        toolbar = QHBoxLayout()
        toolbar.setSpacing(10)
        self.search = SearchLineEdit(self)
        self.search.setPlaceholderText("搜索应用、菜单项、作用对象、CLSID…")
        self.search.setMinimumWidth(150)
        self.search.setMaximumWidth(320)
        self.search.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.search.setClearButtonEnabled(True)
        toolbar.addWidget(self.search, 1)

        self.scope_combo = ComboBox(self)
        self.scope_combo.addItems(["作用域：当前用户（免管理员）", "作用域：所有用户（需管理员）"])
        self.scope_combo.setFixedWidth(236)
        toolbar.addWidget(self.scope_combo)

        self.refresh_btn = TransparentToolButton(FIF.SYNC, self)
        self.refresh_btn.setToolTip("重新扫描新式上下文菜单项")
        toolbar.addWidget(self.refresh_btn)

        self.root_layout.addLayout(toolbar)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(10)
        self.hint_label = CaptionLabel(
            "屏蔽以 CLSID 为单位，会同时隐藏同一提供程序的所有菜单项。", self
        )
        meta_row.addWidget(self.hint_label, 1)
        self.count_label = CaptionLabel("扫描中…", self)
        meta_row.addWidget(self.count_label, 0, Qt.AlignRight | Qt.AlignVCenter)
        self.root_layout.addLayout(meta_row)

        # 表格 + 空状态
        self.stack = QStackedWidget(self)
        self.table = _make_table(self)
        self.empty = EmptyState("没有匹配的新式上下文菜单项", self.stack)
        self.stack.addWidget(self.table)
        self.stack.addWidget(self.empty)
        self.root_layout.addWidget(self.stack, 1)

        self.detail_label = CaptionLabel("选择一行查看完整信息（包名、清单路径、屏蔽状态）。", self)
        self.detail_label.setWordWrap(True)
        self.detail_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.root_layout.addWidget(self.detail_label)

        # 事件
        self.search.textChanged.connect(self._apply_filter)
        self.scope_combo.currentIndexChanged.connect(self._on_scope_changed)
        self.refresh_btn.clicked.connect(self._manual_refresh)
        self.table.itemSelectionChanged.connect(self._on_selection)

        # 初始作用域
        scope = self.settings.get("scope", "user")
        self._populating = True
        self.scope_combo.setCurrentIndex(1 if scope == "machine" else 0)
        self._populating = False

    # ---------- 数据 ----------
    def refresh(self) -> None:
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.entries = modern.scan_modern()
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
        self.filtered = [
            e for e in self.entries if all(tok in e.search_text for tok in tokens)
        ]
        blocked = sum(1 for e in self.entries if e.blocked)
        total = len(self.entries)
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
                cell.toggled.connect(lambda checked, ent=entry, c=cell: self._on_toggle(ent, checked, c))
                self.table.setCellWidget(row, 0, cell)
                self.table.setItem(row, 1, make_item(entry.app_name, entry.package_full_name))
                self.table.setItem(
                    row,
                    2,
                    make_item(
                        entry.verb_id,
                        f"Verb Id：{entry.verb_id}\n提供程序：{entry.provider}\n类型：{entry.server_kind}",
                    ),
                )
                self.table.setItem(
                    row, 3, make_item(entry.types_summary, "\n".join(entry.item_types) or "—")
                )
                self.table.setItem(
                    row,
                    4,
                    make_item(
                        os.path.basename(entry.server_path) or "—",
                        entry.server_path or "—",
                    ),
                )
                self.table.setItem(
                    row,
                    5,
                    make_item(
                        entry.clsid[1:9],
                        f"CLSID：{entry.clsid}\n包：{entry.package_full_name}",
                    ),
                )
            # 新建单元格控件后重排（立即 + 下一事件循环各一次），避免 QTableView 用旧行位置把开关放低 13px
            self.schedule_table_relayout()
            self.stack.setCurrentWidget(self.table if self.filtered else self.empty)
            if not self.filtered:
                self.empty.set_text(
                    "没有匹配「" + self.search.text().strip() + "」的新式上下文菜单项"
                    if self.search.text().strip()
                    else "没有检测到任何 Win11 新式上下文菜单项"
                )
            self._reset_detail()
        finally:
            self._populating = False

    def _reset_detail(self) -> None:
        self.detail_label.setText(
            "选择一行查看完整信息（包名、清单路径、屏蔽状态）。" if self.filtered else " "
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
        scope = "当前用户" if e.blocked_user else "未屏蔽"
        scope_m = "所有用户" if e.blocked_machine else "未屏蔽"
        self.detail_label.setText(
            f"CLSID {e.clsid} · Verb Id {e.verb_id} · 包 {e.package_family} {e.version} · "
            f"作用对象：{'、'.join(e.item_types) or '—'} · 屏蔽状态：{scope}（当前用户）/ {scope_m}（所有用户） · "
            f"组件：{e.server_path} · 清单：{e.manifest_path}"
        )

    # ---------- 开关 ----------
    def _on_toggle(self, entry: modern.ModernEntry, checked: bool, cell: SwitchCell) -> None:
        scope = self._write_scope()
        try:
            op = modern.set_modern_enabled(entry, checked, scope)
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
            self.notify_info("状态未变化", f"「{entry.app_name} · {entry.verb_id}」无需修改。")
        else:
            self.notify_success(
                f"已{action}",
                f"「{entry.app_name} · {entry.verb_id}」已{action}，已记录原值；重启资源管理器后生效。",
            )
        if self.signals is not None:
            self.signals.data_changed.emit()


def _make_table(parent) -> FlexTableWidget:
    table = FlexTableWidget(parent)
    setup_table(
        table,
        ["启用", "应用", "菜单项 (Verb Id)", "作用对象", "提供程序 / 组件", "CLSID"],
        [58, 190, 200, 190, 180, 118],
        [58, 110, 110, 100, 100, 100],
    )
    return table
