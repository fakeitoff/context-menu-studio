"""Shell 扩展处理器管理页（shellex）：开关、批量屏蔽/启用、行更多菜单。"""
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

from cms import handlers, journal, shellutil
from cms.models import HandlerEntry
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


class HandlersPage(BasePage):
    page_key = "handlers"

    def __init__(self, signals=None, settings=None, parent=None) -> None:
        super().__init__(
            "Shell 扩展处理器",
            "这一页是 Shell 扩展处理器（shellex，经典 COM 扩展），只在经典菜单层生效：Win11 上需要 鼠标右键 →「显示更多选项」，"
            "或按住 Shift 再鼠标右键 / 按 Shift+F10 打开经典菜单后才会看到它们（默认第一层圆角新菜单不显示，也不是按 Shift 才触发）。"
            "其中「上下文菜单扩展」提供菜单项，「属性页扩展」给属性窗口加标签页，「拖放扩展」影响拖放行为——所以屏蔽后不一定表现为菜单项消失。"
            "屏蔽会在所选作用域写入系统 Blocked 列表，重启资源管理器后生效。",
            signals,
            settings,
            parent,
        )
        self.entries: list[HandlerEntry] = []
        self.filtered: list[HandlerEntry] = []
        self._populating = False
        self._hint_default = "同一扩展注册在多个位置时，屏蔽会一次影响全部位置；按 Ctrl / Shift 可多选批量操作。"

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.search = SearchLineEdit(self)
        self.search.setPlaceholderText("搜索扩展名称、CLSID、DLL 路径…")
        self.search.setMinimumWidth(84)
        self.search.setMaximumWidth(300)
        self.search.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.search.setClearButtonEnabled(True)
        toolbar.addWidget(self.search, 1)

        self._type_items = ["全部类型"] + list(handlers.HANDLER_TYPES.values())
        self.type_combo = ComboBox(self)
        self.type_combo.addItems(self._type_items)
        self.type_combo.setFixedWidth(148)
        toolbar.addWidget(self.type_combo)

        self._loc_items = ["全部位置"] + [label for label, _ in handlers.HANDLER_BASES]
        short_loc = {
            "所有文件系统对象": "所有对象",
            "文件夹(通用)": "通用文件夹",
            "文件夹（通用）": "通用文件夹",
        }
        self.loc_combo = ComboBox(self)
        self.loc_combo.addItems(
            ["全部位置"] + [short_loc.get(label, label) for label, _ in handlers.HANDLER_BASES]
        )
        self.loc_combo.setFixedWidth(120)
        toolbar.addWidget(self.loc_combo)

        self.scope_combo = ComboBox(self)
        self.scope_combo.addItems(["作用域：当前用户", "作用域：所有用户（需管理员）"])
        self.scope_combo.setFixedWidth(232)
        toolbar.addWidget(self.scope_combo)

        self.refresh_btn = TransparentToolButton(FIF.SYNC, self)
        self.refresh_btn.setToolTip("重新扫描 Shell 扩展处理器")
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

        self.stack = QStackedWidget(self)
        self.table = FlexTableWidget(self.stack)
        setup_table(
            self.table,
            ["启用", "扩展名称", "类别 · 位置", "来源", "CLSID", "组件路径", "更多"],
            [58, 180, 200, 110, 125, 170, 52],
            [58, 104, 96, 92, 100, 104, 48],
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
        self.batch_enable_btn.clicked.connect(lambda: self._batch_set(True))
        self.batch_block_btn.clicked.connect(lambda: self._batch_set(False))
        self.table.itemSelectionChanged.connect(self._on_selection)

        self.reload_preferences()
        self.scope_combo.currentIndexChanged.connect(self._on_scope_changed)

    # ---------- 偏好 ----------
    def reload_preferences(self) -> None:
        scope = self.settings.get("scope", "user")
        self._populating = True
        self.scope_combo.setCurrentIndex(1 if scope == "machine" else 0)
        self._populating = False

    # ---------- 数据 ----------
    def refresh(self) -> None:
        self.count_label.setText("后台扫描中…")
        self._scan_worker = ScanWorker(lambda: sorted(
            handlers.scan_handlers(),
            key=lambda e: (e.handler_name.lower(), e.hive, e.base_label, e.handler_type_label),
        ))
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
        type_index = self.type_combo.currentIndex()
        type_target = self._type_items[type_index] if type_index > 0 else None
        loc_index = self.loc_combo.currentIndex()
        loc_target = self._loc_items[loc_index] if loc_index > 0 else None
        result = []
        for e in self.entries:
            if not all(tok in e.search_text for tok in tokens):
                continue
            if type_target is not None and e.handler_type_label != type_target:
                continue
            if loc_target is not None and e.base_label != loc_target:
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
                menu_cell = MenuCell(self.table)
                menu_cell.clicked.connect(
                    lambda ent=entry, btn=menu_cell.button: self._show_more_menu(ent, btn)
                )
                self.table.setCellWidget(row, 6, menu_cell)
            self.schedule_table_relayout()
            self.stack.setCurrentWidget(self.table if self.filtered else self.empty)
            if not self.filtered:
                self.empty.set_text(
                    "没有匹配当前筛选条件的 Shell 扩展处理器"
                    if (self.search.text().strip() or self.type_combo.currentIndex() > 0 or self.loc_combo.currentIndex() > 0)
                    else "没有扫描到任何 Shell 扩展处理器"
                )
            self._hide_batch_buttons()
            self._reset_detail()
        finally:
            self._populating = False

    @staticmethod
    def _full_key(entry: HandlerEntry) -> str:
        root = "HKEY_CURRENT_USER" if entry.hive == "user" else "HKEY_LOCAL_MACHINE"
        return f"{root}\\{entry.key_path}"

    def _reset_detail(self) -> None:
        self.detail_label.setText(
            "选择一行查看注册表位置、CLSID 名称与组件路径；点击行尾「更多」可复制信息、打开注册表或导出 .reg。"
            if self.filtered
            else " "
        )

    def _selected_entries(self) -> list[HandlerEntry]:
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
        e = selected[0]
        self.detail_label.setText(
            f"{self._full_key(e)} · 注册来源：{'当前用户' if e.hive == 'user' else '所有用户'} · "
            f"CLSID：{e.clsid}（{e.clsid_name or '未注册名称'}） · 组件：{e.component or '—'} · "
            f"屏蔽状态：{'已屏蔽（当前用户）' if e.blocked_user else '未屏蔽'} / "
            f"{'已屏蔽（所有用户）' if e.blocked_machine else '未屏蔽（所有用户）'}"
        )

    # ---------- 更多菜单 ----------
    def _show_more_menu(self, entry: HandlerEntry, button) -> None:
        menu = RoundMenu(parent=self)
        act = Action(FIF.COPY, "复制 CLSID", menu)
        act.triggered.connect(lambda: actions.copy_text(self, entry.clsid, "CLSID"))
        menu.addAction(act)
        act = Action(FIF.DOCUMENT, "复制扩展名称", menu)
        act.triggered.connect(lambda: actions.copy_text(self, entry.handler_name, "扩展名称"))
        menu.addAction(act)
        act = Action(FIF.COPY, "复制组件路径", menu)
        act.triggered.connect(lambda: actions.copy_text(self, entry.component, "组件路径"))
        menu.addAction(act)
        menu.addSeparator()
        act = Action(FIF.SETTING, "打开注册表位置", menu)
        act.triggered.connect(lambda: actions.open_reg_key(self, entry.hive, entry.key_path))
        menu.addAction(act)
        act = Action(FIF.COPY, "复制注册表路径", menu)
        act.triggered.connect(lambda: actions.copy_text(self, self._full_key(entry), "注册表路径"))
        menu.addAction(act)
        act = Action(FIF.FOLDER, "定位组件文件", menu)
        act.triggered.connect(
            lambda: shellutil.reveal_in_explorer(entry.component)
            or self.notify_info("未找到组件", "该项没有可定位的组件文件，或文件已不存在。")
        )
        menu.addAction(act)
        act = Action(FIF.SAVE, "导出注册表项 (.reg)…", menu)
        act.triggered.connect(
            lambda: actions.export_reg(
                self,
                entry.hive,
                entry.key_path,
                f"Shell扩展_{entry.handler_name}_{entry.base_label}",
            )
        )
        menu.addAction(act)
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))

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
                handlers.set_handler_enabled(entry, enabled, scope, jrn=jrn)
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
                f"已{action} {ok} 项 Shell 扩展处理器，均已记录原值；重启资源管理器后生效。",
            )
        if self.signals is not None:
            self.signals.data_changed.emit()
