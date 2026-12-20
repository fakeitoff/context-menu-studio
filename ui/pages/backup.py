"""备份与恢复页：展示撤销日志，支持逐条撤销、全部还原与导出。"""
from __future__ import annotations

import os
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QVBoxLayout,
    QWidget,
)

from qfluentwidgets import (
    CaptionLabel,
    ComboBox,
    FluentIcon as FIF,
    PushButton,
    SimpleCardWidget,
    SmoothScrollArea,
    StrongBodyLabel,
)

from cms import journal, paths, shellutil
from ui.pages.base import BasePage
from ui.widgets import EmptyState, clear_layout


class BackupPage(BasePage):
    page_key = "backup"

    def __init__(self, signals=None, settings=None, parent=None) -> None:
        super().__init__(
            "备份与恢复",
            "每次更改前自动记录原值，可逐条撤销或一键还原；只写入可逆的 Blocked 值与 LegacyDisable 标记，"
            "不删除任何注册表键或文件。",
            signals,
            settings,
            parent,
        )

        self.btn_dir = PushButton(FIF.FOLDER, "打开数据目录", self)
        self.btn_export = PushButton(FIF.SAVE, "导出记录", self)
        self.btn_restore = PushButton(FIF.RETURN, "全部还原", self)
        self.btn_clear = PushButton(FIF.DELETE, "清空记录", self)
        self.btn_errlog = PushButton(FIF.INFO, "启动错误日志", self)
        self.head_actions.addWidget(self.btn_dir)
        self.head_actions.addWidget(self.btn_export)
        self.head_actions.addWidget(self.btn_restore)
        self.head_actions.addWidget(self.btn_clear)
        self.head_actions.addWidget(self.btn_errlog)

        # 历史筛选
        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)
        self.filter_label = CaptionLabel("筛选类型：", self)
        self.filter_combo = ComboBox(self)
        self.filter_combo.addItems(["全部操作", "注册表值变更", "键树操作", "文件操作"])
        self.filter_combo.setFixedWidth(150)
        filter_row.addWidget(self.filter_label)
        filter_row.addWidget(self.filter_combo)
        filter_row.addStretch(1)
        self.root_layout.addLayout(filter_row)

        self.count_label = CaptionLabel("加载中…", self)
        self.count_label.setWordWrap(True)
        self.root_layout.addWidget(self.count_label)

        self.scroll = SmoothScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet(
            "QScrollArea{background: transparent; border: none;}"
            "QWidget#backupContainer{background: transparent;}"
        )
        self.container = QWidget()
        self.container.setObjectName("backupContainer")
        self.list_layout = QVBoxLayout(self.container)
        self.list_layout.setContentsMargins(0, 0, 6, 8)
        self.list_layout.setSpacing(10)
        self.scroll.setWidget(self.container)
        self.root_layout.addWidget(self.scroll, 1)

        self.btn_dir.clicked.connect(lambda: shellutil.open_folder(paths.data_dir()))
        self.btn_export.clicked.connect(self._export)
        self.btn_restore.clicked.connect(self._restore_all)
        self.btn_clear.clicked.connect(self._clear_all)
        self.btn_errlog.clicked.connect(self._view_error_log)
        self.filter_combo.currentIndexChanged.connect(lambda _: self._rebuild_list())
        self._ops: list[journal.Operation] = []

    def _view_error_log(self) -> None:
        from cms import paths
        import os
        log_path = os.path.join(paths.data_dir(), "startup_error.log")
        if not os.path.isfile(log_path):
            self.notify_info("无启动错误日志", "data\\startup_error.log 不存在（程序未发生过启动错误）。")
            return
        os.startfile(log_path)

    # ---------- 刷新 ----------
    def refresh(self) -> None:
        jrn = journal.Journal()
        self._all_ops = list(reversed(jrn.ops))
        self._rebuild_list()

    def _rebuild_list(self) -> None:
        filter_idx = self.filter_combo.currentIndex()
        all_ops = self._all_ops
        if filter_idx == 1:  # 注册表值变更
            self._ops = [op for op in all_ops if op.changes and not op.key_changes]
        elif filter_idx == 2:  # 键树操作
            self._ops = [op for op in all_ops if op.key_changes]
        elif filter_idx == 3:  # 文件操作
            self._ops = [op for op in all_ops if op.file_changes]
        else:
            self._ops = all_ops
        active = [op for op in self._ops if not op.undone]
        if self._ops:
            self.count_label.setText(
                f"共 {len(self._ops)} 条操作记录 · {len(active)} 条生效中 · "
                f"涉及 {sum(len(o.changes) for o in active)} 步注册表值修改\n数据目录：{paths.data_dir()}"
            )
        else:
            self.count_label.setText(f"数据目录：{paths.data_dir()}")
        self.btn_restore.setEnabled(bool(active))
        self.btn_export.setEnabled(bool(self._ops))
        self.btn_clear.setEnabled(bool(self._ops))
        self._rebuild_cards()

    def _rebuild_cards(self) -> None:
        clear_layout(self.list_layout)
        if not self._ops:
            empty = EmptyState(
                "还没有任何更改记录。切换任意开关后，这里会自动生成可撤销记录。",
                self.container,
            )
            self.list_layout.addWidget(empty)
            self.list_layout.addStretch(1)
            return

        for op in self._ops:
            card = SimpleCardWidget(self.container)
            outer = QVBoxLayout(card)
            outer.setContentsMargins(18, 14, 18, 14)
            outer.setSpacing(6)

            # 第一行：状态（左）+ 时间与元信息（右）；标题与详情各占整行并自动换行，避免被挤压裁剪
            top_row = QHBoxLayout()
            top_row.setSpacing(8)
            status = CaptionLabel("○ 已撤销" if op.undone else "● 已生效", card)
            top_row.addWidget(status, 0, Qt.AlignLeft)
            top_row.addStretch(1)
            meta = CaptionLabel(
                f"{op.time} · {len(op.changes)} 步修改 · 编号 {op.id}", card
            )
            top_row.addWidget(meta, 0, Qt.AlignRight)
            outer.addLayout(top_row)

            title = StrongBodyLabel(op.title, card)
            title.setWordWrap(True)
            outer.addWidget(title)

            detail = CaptionLabel(op.detail, card)
            detail.setWordWrap(True)
            outer.addWidget(detail)

            btn_row = QHBoxLayout()
            btn_row.setContentsMargins(0, 4, 0, 0)
            btn_row.setSpacing(8)
            btn_row.addStretch(1)
            delete_btn = PushButton(FIF.DELETE, "删除", card)
            delete_btn.setFixedWidth(92)
            delete_btn.clicked.connect(lambda checked=False, oid=op.id: self._delete(oid))
            btn_row.addWidget(delete_btn)
            undo_btn = PushButton(FIF.RETURN, "撤销", card)
            undo_btn.setEnabled(not op.undone)
            undo_btn.setFixedWidth(92)
            undo_btn.clicked.connect(lambda checked=False, oid=op.id: self._undo(oid))
            btn_row.addWidget(undo_btn)
            outer.addLayout(btn_row)

            self.list_layout.addWidget(card)

        self.list_layout.addStretch(1)

    # ---------- 操作 ----------
    def _undo(self, op_id: str) -> None:
        jrn = journal.Journal()
        try:
            jrn.undo(op_id)
        except PermissionError:
            self.notify_error(
                "权限不足",
                "撤销这条记录需要写入系统级注册表（HKLM），请以管理员身份重启本工具后再试。",
            )
        except Exception as exc:  # noqa: BLE001
            self.notify_error("撤销失败", str(exc))
        else:
            self.notify_success("已撤销", "已恢复该操作之前的注册表值，重启资源管理器后生效。")
        if self.signals is not None:
            self.signals.data_changed.emit()
        else:
            self.refresh()

    def _restore_all(self) -> None:
        jrn = journal.Journal()
        if not jrn.active_ops:
            self.notify_info("无需还原", "当前没有尚未撤销的更改。")
            return
        if not self.confirm(
            "还原全部更改",
            f"将按逆序撤销 {len(jrn.active_ops)} 次操作（共 {jrn.active_change_count} 步注册表修改），"
            "恢复到本工具修改前的状态。是否继续？",
            "全部还原",
        ):
            return
        count, errors = jrn.restore_all()
        if errors:
            self.notify_error("部分还原失败", "；".join(errors[:2]))
        elif count:
            self.notify_success("已全部还原", f"已撤销 {count} 次操作，重启资源管理器后生效。")
        if self.signals is not None:
            self.signals.data_changed.emit()
        else:
            self.refresh()

    def _delete(self, op_id: str) -> None:
        """删除单条日志记录（不还原注册表）。"""
        jrn = journal.Journal()
        op = next((o for o in jrn.ops if o.id == op_id), None)
        if op is None:
            if self.signals is not None:
                self.signals.data_changed.emit()
            else:
                self.refresh()
            return
        if op.undone:
            content = "删除这条已撤销的记录？\n\n只移除日志记录，不影响系统。"
            yes_text = "删除"
        else:
            content = (
                "删除这条更改记录？\n\n它对应的注册表修改仍然生效。删除只清除这条撤销日志，"
                "不会还原注册表，之后将无法在本工具中撤销该项修改。\n"
                "如果想恢复系统状态，请先点「撤销」，或改用「全部还原」。"
            )
            yes_text = "仍要删除"
        if not self.confirm(f"删除记录：{op.title}", content, yes_text):
            return
        try:
            removed = jrn.remove(op_id)
        except Exception as exc:  # noqa: BLE001
            self.notify_error("删除失败", str(exc))
            return
        if removed:
            self.notify_success("已删除记录", "已从日志中移除该条记录；如对应的修改仍生效，可另行手动还原。")
        if self.signals is not None:
            self.signals.data_changed.emit()
        else:
            self.refresh()

    def _clear_all(self) -> None:
        """清空全部日志记录（不还原注册表）。"""
        jrn = journal.Journal()
        total = len(jrn.ops)
        if total == 0:
            self.notify_info("无需清空", "当前没有操作记录。")
            return
        active = len(jrn.active_ops)
        if active:
            content = (
                f"清空全部 {total} 条操作记录？\n\n"
                f"其中 {active} 条更改仍然生效。清空只删除日志，不会还原这些注册表修改，"
                "之后将无法在本工具中撤销。\n建议先点「全部还原」，或逐条「撤销」后再清空。"
            )
            yes_text = "仍要清空"
        else:
            content = f"清空全部 {total} 条操作记录？\n\n这些更改都已撤销，清空只移除日志，不影响系统。"
            yes_text = "清空"
        if not self.confirm("清空全部记录", content, yes_text):
            return
        try:
            cleared = jrn.clear()
        except Exception as exc:  # noqa: BLE001
            self.notify_error("清空失败", str(exc))
            return
        self.notify_success("已清空记录", f"已清除 {cleared} 条操作日志。")
        if self.signals is not None:
            self.signals.data_changed.emit()
        else:
            self.refresh()

    def _export(self) -> None:
        default_name = f"contextmenu-studio-backup-{datetime.now():%Y%m%d-%H%M%S}.json"
        # 默认保存到程序目录下的 data\backups，不写系统用户目录
        filename, _ = QFileDialog.getSaveFileName(
            self, "导出更改记录", os.path.join(paths.backups_dir(), default_name), "JSON 文件 (*.json)"
        )
        if not filename:
            return
        try:
            with open(filename, "w", encoding="utf-8") as fh:
                fh.write(journal.Journal().export_visible_json())
        except Exception as exc:  # noqa: BLE001
            self.notify_error("导出失败", str(exc))
        else:
            self.notify_success("已导出", f"更改记录已保存到：{filename}")
