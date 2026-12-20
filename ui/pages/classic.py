"""经典上下文菜单管理页。"""
from __future__ import annotations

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

from cms import classic
from cms.models import ClassicVerbEntry
from ui.pages.base import BasePage
from ui.widgets import EmptyState, FlexTableWidget, SwitchCell, make_item, setup_table


class ClassicPage(BasePage):
    page_key = "classic"

    def __init__(self, signals=None, settings=None, parent=None) -> None:
        super().__init__(
            "经典上下文菜单",
            "管理注册表 shell\\verb 定义的经典上下文菜单项 —— 也就是 Win11「显示更多选项」(Shift+F10) 与旧式上下文菜单里的条目。"
            "禁用通过写入 LegacyDisable 实现，不删除任何注册表键。",
            signals,
            settings,
            parent,
        )
        self.entries: list[ClassicVerbEntry] = []
        self.filtered: list[ClassicVerbEntry] = []
        self._populating = False

        toolbar = QHBoxLayout()
        toolbar.setSpacing(10)
        self.search = SearchLineEdit(self)
        self.search.setPlaceholderText("搜索菜单名称、注册表项、命令…")
        self.search.setMinimumWidth(150)
        self.search.setMaximumWidth(320)
        self.search.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.search.setClearButtonEnabled(True)
        toolbar.addWidget(self.search, 1)

        self.loc_combo = ComboBox(self)
        self.loc_combo.addItems(["全部位置"] + [label for label, _ in classic.CLASSIC_LOCATIONS])
        self.loc_combo.setFixedWidth(114)
        toolbar.addWidget(self.loc_combo)

        self.state_combo = ComboBox(self)
        self.state_combo.addItems(["全部状态", "仅已启用", "仅已禁用"])
        self.state_combo.setFixedWidth(100)
        toolbar.addWidget(self.state_combo)

        self.refresh_btn = TransparentToolButton(FIF.SYNC, self)
        self.refresh_btn.setToolTip("重新扫描经典上下文菜单项")
        toolbar.addWidget(self.refresh_btn)
        self.root_layout.addLayout(toolbar)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(10)
        self.hint_label = CaptionLabel("禁用通过写入 LegacyDisable 实现，不删除注册表键。", self)
        meta_row.addWidget(self.hint_label, 1)
        self.count_label = CaptionLabel("扫描中…", self)
        meta_row.addWidget(self.count_label, 0, Qt.AlignRight | Qt.AlignVCenter)
        self.root_layout.addLayout(meta_row)

        self.stack = QStackedWidget(self)
        self.table = FlexTableWidget(self.stack)
        setup_table(
            self.table,
            ["启用", "菜单名称", "位置", "来源", "标记", "注册表项"],
            [58, 260, 112, 100, 150, 180],
            [58, 130, 96, 88, 112, 130],
        )
        self.empty = EmptyState("没有匹配的经典上下文菜单项", self.stack)
        self.stack.addWidget(self.table)
        self.stack.addWidget(self.empty)
        self.root_layout.addWidget(self.stack, 1)

        self.detail_label = CaptionLabel("选择一行查看完整注册表路径、原始名称与执行命令。", self)
        self.detail_label.setWordWrap(True)
        self.detail_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.root_layout.addWidget(self.detail_label)

        self.search.textChanged.connect(self._apply_filter)
        self.loc_combo.currentIndexChanged.connect(self._apply_filter)
        self.state_combo.currentIndexChanged.connect(self._apply_filter)
        self.refresh_btn.clicked.connect(self._manual_refresh)
        self.table.itemSelectionChanged.connect(self._on_selection)

    # ---------- 数据 ----------
    def refresh(self) -> None:
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.entries = classic.scan_verbs()
        finally:
            QApplication.restoreOverrideCursor()
        self._apply_filter()

    def _manual_refresh(self) -> None:
        if self.signals is not None:
            self.signals.data_changed.emit()
        else:
            self.refresh()

    def _apply_filter(self) -> None:
        tokens = self.search.text().strip().lower().split()
        loc_index = self.loc_combo.currentIndex()
        state_index = self.state_combo.currentIndex()

        result = []
        for e in self.entries:
            if all(tok in e.search_text for tok in tokens):
                if loc_index > 0 and e.location_label != self.loc_combo.currentText():
                    continue
                if state_index == 1 and not e.enabled:
                    continue
                if state_index == 2 and e.enabled:
                    continue
                result.append(e)
        self.filtered = result

        total = len(self.entries)
        disabled = sum(1 for e in self.entries if not e.enabled)
        if len(self.filtered) == total:
            self.count_label.setText(f"共 {total} 项 · 已禁用 {disabled} 项")
        else:
            self.count_label.setText(f"显示 {len(self.filtered)} / {total} 项 · 已禁用 {disabled} 项")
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

                name_text = ("　└ " if entry.depth > 0 else "") + entry.display_name
                self.table.setItem(
                    row,
                    1,
                    make_item(
                        name_text,
                        f"注册表项：{entry.verb_key}\n原始名称：{entry.raw_name or '（无）'}\n"
                        f"命令：{entry.command or '（无 command 值）'}",
                    ),
                )
                self.table.setItem(row, 2, make_item(entry.location_label))
                self.table.setItem(
                    row, 3, make_item("当前用户" if entry.hive == "user" else "所有用户")
                )
                self.table.setItem(
                    row,
                    4,
                    make_item(entry.flags_summary, f"Enabled={entry.enabled}  {entry.flags_summary}"),
                )
                short_key = entry.key_path.replace("Software\\Classes\\", "", 1)
                self.table.setItem(row, 5, make_item(short_key, self._full_key(entry)))

            # 新建单元格控件后重排（立即 + 下一事件循环各一次），避免 QTableView 用旧行位置把开关放低 13px
            self.schedule_table_relayout()
            self.stack.setCurrentWidget(self.table if self.filtered else self.empty)
            if not self.filtered:
                self.empty.set_text(
                    "没有匹配当前筛选条件的经典上下文菜单项"
                    if (self.search.text().strip() or self.loc_combo.currentIndex() > 0 or self.state_combo.currentIndex() > 0)
                    else "没有扫描到任何经典上下文菜单项"
                )
            self._reset_detail()
        finally:
            self._populating = False

    @staticmethod
    def _full_key(entry: ClassicVerbEntry) -> str:
        root = "HKEY_CURRENT_USER" if entry.hive == "user" else "HKEY_LOCAL_MACHINE"
        return f"{root}\\{entry.key_path}"

    def _reset_detail(self) -> None:
        self.detail_label.setText(
            "选择一行查看完整注册表路径、原始名称与执行命令。" if self.filtered else " "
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
        command = e.command if e.command else "（无 command 值，可能由 DropTarget / COM 处理器实现）"
        extra = f" · AppliesTo：{e.applies_to}" if e.applies_to else ""
        self.detail_label.setText(
            f"{self._full_key(e)} · 来源：{'当前用户' if e.hive == 'user' else '所有用户（需管理员）'} · "
            f"原始名称：{e.raw_name or '（无）'} · 状态：{'启用' if e.enabled else '禁用'} · "
            f"命令：{command}{extra}"
        )

    # ---------- 开关 ----------
    def _on_toggle(self, entry: ClassicVerbEntry, checked: bool, cell: SwitchCell) -> None:
        try:
            op = classic.set_verb_enabled(entry, checked)
        except PermissionError:
            cell.set_checked_silent(not checked)
            if entry.hive == "machine":
                self.notify_error(
                    "权限不足",
                    "该项目注册在系统级（HKEY_LOCAL_MACHINE），修改需要管理员权限。"
                    "请在总览或设置页点击「以管理员身份重启」后再试。",
                )
            else:
                self.notify_error("权限不足", "当前用户配置项也被系统保护，无法写入该注册表值。")
            return
        except Exception as exc:  # noqa: BLE001
            cell.set_checked_silent(not checked)
            self.notify_error("操作失败", str(exc))
            return

        action = "启用" if checked else "禁用"
        if op is None:
            self.notify_info("状态未变化", f"「{entry.display_name}」无需修改。")
        else:
            self.notify_success(
                f"已{action}",
                f"「{entry.display_name}」已{action}，已记录原值；重启资源管理器后生效。",
            )
        if self.signals is not None:
            self.signals.data_changed.emit()
