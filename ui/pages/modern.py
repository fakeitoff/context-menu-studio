"""Win11 新式上下文菜单管理页：开关、批量屏蔽/启用、行更多菜单。"""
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
    Action,
    CaptionLabel,
    ComboBox,
    FluentIcon as FIF,
    PushButton,
    RoundMenu,
    SearchLineEdit,
    TransparentToolButton,
)

from cms import journal, modern, registry, shellutil
from ui import actions
from ui.scan_worker import ScanWorker
from ui.pages.base import BasePage
from ui.widgets import (
    EmptyState,
    FlexTableWidget,
    MenuCell,
    SwitchCell,
    make_item,
    setup_table,
)


class ModernPage(BasePage):
    page_key = "modern"

    def __init__(self, signals=None, settings=None, parent=None) -> None:
        super().__init__(
            "Win11 新式上下文菜单",
            "这一页是 Win11 默认「第一层圆角上下文菜单」里的项目：直接鼠标右键就会出现，不需要按 Shift。"
            "它们由 MSIX 应用清单声明（如 ChatGPT 的「Open project in ChatGPT」、VS Code、记事本等），只在清单指定的对象上显示。"
            "屏蔽写入系统官方 Blocked 列表，重启资源管理器后生效。",
            signals,
            settings,
            parent,
        )
        self.entries: list[modern.ModernEntry] = []
        self.filtered: list[modern.ModernEntry] = []
        self._populating = False
        self._hint_default = "屏蔽以 CLSID 为单位，会同时隐藏同一提供程序的所有菜单项；按 Ctrl / Shift 可多选批量操作。"

        # 工具栏
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.search = SearchLineEdit(self)
        self.search.setPlaceholderText("搜索应用、菜单项、作用对象、CLSID…")
        self.search.setMinimumWidth(120)
        self.search.setMaximumWidth(320)
        self.search.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.search.setClearButtonEnabled(True)
        toolbar.addWidget(self.search, 1)

        self.state_combo = ComboBox(self)
        self.state_combo.addItems(["全部状态", "仅已启用", "仅已屏蔽"])
        self.state_combo.setFixedWidth(116)
        toolbar.addWidget(self.state_combo)

        self.scope_combo = ComboBox(self)
        self.scope_combo.addItems(["作用域：当前用户（免管理员）", "作用域：所有用户（需管理员）"])
        self.scope_combo.setFixedWidth(236)
        toolbar.addWidget(self.scope_combo)

        self.refresh_btn = TransparentToolButton(FIF.SYNC, self)
        self.refresh_btn.setToolTip("重新扫描新式上下文菜单项")
        toolbar.addWidget(self.refresh_btn)
        self.root_layout.addLayout(toolbar)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(8)
        self.hint_label = CaptionLabel(self._hint_default, self)
        meta_row.addWidget(self.hint_label, 1)
        self.batch_enable_btn = PushButton(FIF.ACCEPT, "启用所选", self)
        self.batch_block_btn = PushButton(FIF.CANCEL, "屏蔽所选", self)
        for btn in (self.batch_enable_btn, self.batch_block_btn):
            btn.setFixedHeight(28)
            btn.hide()
            meta_row.addWidget(btn, 0, Qt.AlignVCenter)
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
        self.state_combo.currentIndexChanged.connect(self._apply_filter)
        self.scope_combo.currentIndexChanged.connect(self._on_scope_changed)
        self.refresh_btn.clicked.connect(self._manual_refresh)
        self.batch_enable_btn.clicked.connect(lambda: self._batch_set(True))
        self.batch_block_btn.clicked.connect(lambda: self._batch_set(False))
        self.table.itemSelectionChanged.connect(self._on_selection)

        self.reload_preferences()

    # ---------- 偏好 ----------
    def reload_preferences(self) -> None:
        scope = self.settings.get("scope", "user")
        self._populating = True
        self.scope_combo.setCurrentIndex(1 if scope == "machine" else 0)
        self._populating = False

    # ---------- 数据 ----------
    def refresh(self) -> None:
        self.count_label.setText("后台扫描中…")
        self._scan_worker = ScanWorker(modern.scan_modern)
        self._scan_worker.scan_done.connect(self._on_scan_done)
        self._scan_worker.start()

    def _on_scan_done(self, result) -> None:
        if isinstance(result, Exception):
            self.notify_error("扫描失败", str(result))
            return
        self.entries = result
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
        state_index = self.state_combo.currentIndex()
        result = []
        for e in self.entries:
            if not all(tok in e.search_text for tok in tokens):
                continue
            if state_index == 1 and not e.enabled:
                continue
            if state_index == 2 and e.enabled:
                continue
            result.append(e)
        self.filtered = result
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
                menu_cell = MenuCell(self.table)
                menu_cell.clicked.connect(
                    lambda ent=entry, btn=menu_cell.button: self._show_more_menu(ent, btn)
                )
                self.table.setCellWidget(row, 6, menu_cell)
            self.schedule_table_relayout()
            self.stack.setCurrentWidget(self.table if self.filtered else self.empty)
            if not self.filtered:
                query = self.search.text().strip()
                state = self.state_combo.currentIndex()
                if query:
                    self.empty.set_text("没有匹配「" + query + "」的新式上下文菜单项（可尝试切换状态筛选）")
                elif state == 1:
                    self.empty.set_text("当前没有符合「仅已启用」条件的新式上下文菜单项")
                elif state == 2:
                    self.empty.set_text("当前没有符合「仅已屏蔽」条件的新式上下文菜单项")
                else:
                    self.empty.set_text("没有检测到任何 Win11 新式上下文菜单项")
            self._hide_batch_buttons()
            self._reset_detail()
        finally:
            self._populating = False

    def _reset_detail(self) -> None:
        self.detail_label.setText(
            "选择一行查看完整信息；点击行尾「更多」可复制 CLSID / 清单路径、打开包目录或 Blocked 注册表位置。"
            if self.filtered
            else " "
        )

    def _selected_entries(self) -> list[modern.ModernEntry]:
        rows = sorted(
            {idx.row() for idx in self.table.selectionModel().selectedRows()}
        ) if self.table.selectionModel() else []
        return [self.filtered[r] for r in rows if 0 <= r < len(self.filtered)]

    def _hide_batch_buttons(self) -> None:
        self.batch_enable_btn.hide()
        self.batch_block_btn.hide()
        if hasattr(self, "hint_label"):
            self.hint_label.setText(self._hint_default)

    def _on_selection(self) -> None:
        selected = self._selected_entries()
        if not selected:
            self._hide_batch_buttons()
            self._reset_detail()
            return
        if len(selected) > 1:
            self.hint_label.setText(f"已选择 {len(selected)} 项：")
            self.batch_enable_btn.show()
            self.batch_block_btn.show()
            self.detail_label.setText(
                f"已选择 {len(selected)} 项：点击「启用所选 / 屏蔽所选」批量操作；只选一行可查看详情。"
            )
            return
        self.batch_enable_btn.hide()
        self.batch_block_btn.hide()
        self.hint_label.setText(self._hint_default)
        row = self.table.selectionModel().selectedRows()[0].row()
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

    # ---------- 更多菜单 ----------
    def _show_more_menu(self, entry: modern.ModernEntry, button) -> None:
        menu = RoundMenu(parent=self)
        act = Action(FIF.COPY, "复制 CLSID", menu)
        act.triggered.connect(lambda: actions.copy_text(self, entry.clsid, "CLSID"))
        menu.addAction(act)
        act = Action(FIF.COPY, "复制 Verb Id", menu)
        act.triggered.connect(lambda: actions.copy_text(self, entry.verb_id, "Verb Id"))
        menu.addAction(act)
        act = Action(FIF.DOCUMENT, "复制包全名", menu)
        act.triggered.connect(lambda: actions.copy_text(self, entry.package_full_name, "包全名"))
        menu.addAction(act)
        act = Action(FIF.DOCUMENT, "复制清单路径", menu)
        act.triggered.connect(lambda: actions.copy_text(self, entry.manifest_path, "清单路径"))
        menu.addAction(act)
        menu.addSeparator()
        act = Action(FIF.FOLDER, "在资源管理器中定位清单", menu)
        act.triggered.connect(
            lambda: shellutil.reveal_in_explorer(entry.manifest_path)
            or self.notify_error("无法定位", "清单文件可能已被卸载或删除。")
        )
        menu.addAction(act)
        act = Action(FIF.SETTING, "打开 Blocked 屏蔽列表（当前用户）", menu)
        act.triggered.connect(lambda: actions.open_reg_key(self, "user", registry.BLOCKED_KEY))
        menu.addAction(act)
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))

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

    # ---------- 批量 ----------
    def _batch_set(self, enabled: bool) -> None:
        selected = self._selected_entries()
        if not selected:
            self.notify_info("未选择项目", "请按住 Ctrl 或 Shift 选择多项后再批量操作。")
            return
        scope = self._write_scope()
        jrn = journal.Journal()
        ok = 0
        fail = 0
        first_error = ""
        for entry in selected:
            try:
                modern.set_modern_enabled(entry, enabled, scope, jrn=jrn)
                ok += 1
            except PermissionError:
                fail += 1
                first_error = first_error or "「所有用户」作用域需要管理员权限"
            except Exception as exc:  # noqa: BLE001
                fail += 1
                first_error = first_error or str(exc)
        action = "启用" if enabled else "屏蔽"
        if fail:
            self.notify_error(
                f"批量{action}部分完成",
                f"成功 {ok} 项，失败 {fail} 项（{first_error}）。成功项已记录原值，可撤销。",
            )
        elif ok:
            self.notify_success(
                f"已批量{action}",
                f"已{action} {ok} 项新式上下文菜单项，均已记录原值；重启资源管理器后生效。",
            )
        if self.signals is not None:
            self.signals.data_changed.emit()


def _make_table(parent) -> FlexTableWidget:
    table = FlexTableWidget(parent)
    setup_table(
        table,
        ["启用", "应用", "菜单项 (Verb Id)", "作用对象", "提供程序 / 组件", "CLSID", "更多"],
        [58, 186, 188, 176, 170, 118, 52],
        [58, 100, 110, 92, 92, 100, 48],
    )
    return table
