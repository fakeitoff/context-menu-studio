"""可逆更改日志：每次修改注册表前自动记录原值，支持逐条撤销与全部还原。

本模块不直接依赖真实注册表实现，接受 reg 参数（默认 cms.registry），便于单元测试。
"""
from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from . import paths, registry


@dataclass
class ValueChange:
    hive: str
    key: str
    name: str  # "" 表示默认值
    old_exists: bool
    old_type: int | None = None
    old_data: Any = None
    new_exists: bool = True
    new_type: int | None = None
    new_data: Any = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "hive": self.hive,
            "key": self.key,
            "name": self.name,
            "old_exists": self.old_exists,
            "old_type": self.old_type,
            "old_data": self.old_data,
            "new_exists": self.new_exists,
            "new_type": self.new_type,
            "new_data": self.new_data,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ValueChange":
        return cls(**d)


@dataclass
class Operation:
    id: str
    time: str
    title: str
    detail: str
    changes: list[ValueChange] = field(default_factory=list)
    undone: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "time": self.time,
            "title": self.title,
            "detail": self.detail,
            "changes": [c.to_dict() for c in self.changes],
            "undone": self.undone,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Operation":
        return cls(
            id=d["id"],
            time=d["time"],
            title=d["title"],
            detail=d.get("detail", ""),
            changes=[ValueChange.from_dict(c) for c in d.get("changes", [])],
            undone=bool(d.get("undone", False)),
        )


def make_change(
    hive: str,
    key: str,
    name: str,
    new_exists: bool,
    new_data: Any = None,
    new_type: int | None = None,
    reg: Any = None,
) -> ValueChange:
    """读取当前值作为旧状态，构造一个“变更前→变更后”的记录。"""
    reg = reg or registry
    current = reg.get_value(hive, key, name)
    if current is None:
        old_exists, old_type, old_data = False, None, None
    else:
        old_data, old_type = current
        old_exists = True
    if new_exists and new_type is None:
        new_type = registry.winreg.REG_SZ if hasattr(registry, "winreg") else 1
    return ValueChange(
        hive=hive,
        key=key,
        name=name,
        old_exists=old_exists,
        old_type=old_type,
        old_data=old_data,
        new_exists=new_exists,
        new_type=new_type,
        new_data=new_data if new_exists else None,
    )


class Journal:
    """持久化到「程序目录/data/history.json」的操作日志。"""

    def __init__(self, path: str | None = None, reg: Any = None) -> None:
        self.path = path or paths.history_path()
        self.reg = reg or registry
        self.ops: list[Operation] = []
        self.load()

    # ---------- 持久化 ----------
    def load(self) -> None:
        self.ops = []
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, list):
                self.ops = [Operation.from_dict(x) for x in data]
        except FileNotFoundError:
            pass
        except Exception:
            # 损坏的日志不应阻止程序运行
            self.ops = []

    def save(self) -> None:
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump([op.to_dict() for op in self.ops], fh, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    # ---------- 查询 ----------
    def reload(self) -> None:
        self.load()

    @property
    def active_ops(self) -> list[Operation]:
        return [op for op in self.ops if not op.undone]

    @property
    def active_change_count(self) -> int:
        return sum(len(op.changes) for op in self.active_ops)

    def export_visible_json(self) -> str:
        return json.dumps([op.to_dict() for op in self.ops], ensure_ascii=False, indent=2)

    # ---------- 记录维护（只动日志，不改注册表） ----------
    def remove(self, op_id: str) -> bool:
        """从日志中删除一条操作记录；不还原注册表。未找到返回 False。"""
        before = len(self.ops)
        self.ops = [op for op in self.ops if op.id != op_id]
        if len(self.ops) == before:
            return False
        self.save()
        return True

    def clear(self) -> int:
        """清空全部操作记录；不还原注册表。返回被清除的记录条数。"""
        count = len(self.ops)
        self.ops = []
        self.save()
        return count

    # ---------- 执行 ----------
    def _apply_state(self, change: ValueChange, use_new: bool) -> None:
        exists = change.new_exists if use_new else change.old_exists
        data = change.new_data if use_new else change.old_data
        rtype = change.new_type if use_new else change.old_type
        self.reg.set_value_state(change.hive, change.key, change.name, exists, data, rtype)

    def apply(self, title: str, detail: str, changes: list[ValueChange]) -> Operation | None:
        """依次应用变更；任一步失败则回滚已执行部分并抛出原异常。"""
        changes = [c for c in changes if not self._is_noop(c)]
        if not changes:
            return None
        applied: list[ValueChange] = []
        try:
            for change in changes:
                self._apply_state(change, use_new=True)
                applied.append(change)
        except Exception:
            for change in reversed(applied):
                try:
                    self._apply_state(change, use_new=False)
                except Exception:
                    pass
            raise
        op = Operation(
            id=uuid.uuid4().hex[:12],
            time=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            title=title,
            detail=detail,
            changes=changes,
        )
        self.ops.append(op)
        self.save()
        return op

    @staticmethod
    def _is_noop(change: ValueChange) -> bool:
        for attr in ("exists", "data", "type"):
            old_v = getattr(change, f"old_{attr}")
            new_v = getattr(change, f"new_{attr}")
            if attr == "exists" and not old_v and not new_v:
                continue
            if old_v != new_v:
                return False
        return True

    def undo(self, op_id: str) -> None:
        """把一条操作涉及的所有值恢复为旧状态。"""
        op = next((o for o in self.ops if o.id == op_id), None)
        if op is None or op.undone:
            return
        reverted: list[ValueChange] = []
        try:
            for change in reversed(op.changes):
                self._apply_state(change, use_new=False)
                reverted.append(change)
        except Exception:
            # 回滚本次撤销中已恢复的项，保持“要么全撤销，要么不变”
            for change in reversed(reverted):
                try:
                    self._apply_state(change, use_new=True)
                except Exception:
                    pass
            raise
        op.undone = True
        self.save()

    def restore_all(self) -> tuple[int, list[str]]:
        """按逆序撤销全部尚未撤销的操作。返回 (成功撤销的操作数, 失败信息列表)。"""
        count = 0
        errors: list[str] = []
        for op in reversed(list(self.ops)):
            if op.undone:
                continue
            try:
                self.undo(op.id)
                count += 1
            except Exception as exc:  # 权限不足等
                errors.append(f"{op.title}: {exc}")
                break  # 顺序依赖，遇到失败即停止
        return count, errors
