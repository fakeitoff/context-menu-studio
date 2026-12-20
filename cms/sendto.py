"""发送到（SendTo）管理：列出/新建/禁用/启用/删除发送到快捷方式，文件操作走撤销日志。"""
from __future__ import annotations

import os
from dataclasses import dataclass

from . import journal, paths


def sendto_dir() -> str:
    return os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "SendTo")


def sendto_backup_dir() -> str:
    d = os.path.join(paths.data_dir(), "sendto_backup")
    os.makedirs(d, exist_ok=True)
    return d


@dataclass
class SendToEntry:
    name: str
    file_name: str
    path: str
    target: str
    in_backup: bool = False


def _resolve_lnk(path: str) -> str:
    try:
        import win32com.client
        shell = win32com.client.Dispatch("WScript.Shell")
        sc = shell.CreateShortCut(path)
        return sc.TargetPath or ""
    except Exception:
        return ""


def scan_sendto() -> list[SendToEntry]:
    entries = []
    d = sendto_dir()
    backup = sendto_backup_dir()
    for dirpath, active in ((d, True), (backup, False)):
        if not os.path.isdir(dirpath):
            continue
        for f in sorted(os.listdir(dirpath)):
            if not f.lower().endswith(".lnk"):
                continue
            fp = os.path.join(dirpath, f)
            entries.append(SendToEntry(
                name=f[:-4], file_name=f, path=fp,
                target=_resolve_lnk(fp), in_backup=not active,
            ))
    return entries


def disable_sendto(entry, jrn):
    backup_path = os.path.join(sendto_backup_dir(), entry.file_name)
    fc = journal.FileChange(path=entry.path, action="moved", backup_path=backup_path)
    op = jrn.apply_file_op(f"禁用发送到：{entry.name}", f"已移入备份目录", [fc])
    return op


def enable_sendto(entry, jrn):
    target = os.path.join(sendto_dir(), entry.file_name)
    fc = journal.FileChange(path=entry.path, action="moved", backup_path=target)
    op = jrn.apply_file_op(f"启用发送到：{entry.name}", "已移回 SendTo", [fc])
    return op


def delete_sendto(entry, jrn):
    backup_path = os.path.join(sendto_backup_dir(), entry.file_name)
    fc = journal.FileChange(path=entry.path, action="deleted", backup_path=backup_path)
    op = jrn.apply_file_op(f"删除发送到：{entry.name}", f"已删除（可撤销恢复）", [fc])
    return op


def create_sendto(name, target, jrn):
    lnk_path = os.path.join(sendto_dir(), name + ".lnk")
    if os.path.exists(lnk_path):
        raise ValueError(f"快捷方式已存在：{lnk_path}")
    try:
        import win32com.client
        shell = win32com.client.Dispatch("WScript.Shell")
        sc = shell.CreateShortCut(lnk_path)
        sc.TargetPath = target
        sc.save()
    except Exception as exc:
        raise ValueError(f"创建快捷方式失败：{exc}")
    fc = journal.FileChange(path=lnk_path, action="created")
    op = jrn.apply_file_op(f"新建发送到：{name}", f"已创建 → {target}", [fc])
    return op
