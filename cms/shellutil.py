"""进程外的系统辅助：MUI 字符串解析、管理员检测、资源管理器重启、注册表定位。"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import time

from . import registry

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_shell32 = ctypes.WinDLL("shell32", use_last_error=True)
_shlwapi = ctypes.WinDLL("shlwapi", use_last_error=True)

# 显式声明 64 位参数/返回类型，避免路径字符串或 HINSTANCE 被截断
_shell32.ShellExecuteW.argtypes = [
    ctypes.c_void_p,  # hwnd
    ctypes.c_wchar_p,  # lpOperation ("runas"/"open")
    ctypes.c_wchar_p,  # lpFile
    ctypes.c_wchar_p,  # lpParameters
    ctypes.c_wchar_p,  # lpDirectory
    ctypes.c_int,  # nShowCmd
]
_shell32.ShellExecuteW.restype = ctypes.c_void_p

_mui_cache: dict[str, str] = {}
_last_relaunch_error = ""
_last_regedit_error = ""


def resolve_mui(text: str) -> str:
    """解析 "@shell32.dll,-8506" 这类间接字符串；失败时原样返回。"""
    if not isinstance(text, str) or not text.startswith("@"):
        return text
    if text in _mui_cache:
        return _mui_cache[text]
    buf = ctypes.create_unicode_buffer(1024)
    candidate = os.path.expandvars(text) if "%" in text else text
    try:
        hr = _shlwapi.SHLoadIndirectString(ctypes.c_wchar_p(candidate), buf, len(buf), None)
    except Exception:
        hr = -1
    resolved = buf.value if hr == 0 and buf.value else text
    _mui_cache[text] = resolved
    return resolved


def clean_menu_text(text: str) -> str:
    """去掉 Windows 菜单加速键标记 &，保留字面 &&。"""
    if not isinstance(text, str):
        return ""
    placeholder = "\x00"
    return text.replace("&&", placeholder).replace("&", "").replace(placeholder, "&").strip()


def is_admin() -> bool:
    try:
        return bool(_shell32.IsUserAnAdmin())
    except Exception:
        return False


def shell_version_info() -> tuple[str, int, int]:
    """读取系统名称与内部版本号（注册表 ProductName 在 Win11 上仍显示 Windows 10）。"""
    try:
        import platform

        v = sys.getwindowsversion()
        major, build = v.major, v.build
        name = "Windows 11" if build >= 22000 else "Windows 10"
        ubr = None
        val = registry.get_value("machine", r"SOFTWARE\Microsoft\Windows NT\CurrentVersion", "UBR")
        if val and isinstance(val[0], int):
            ubr = val[0]
        return name, build, ubr or 0
    except Exception:
        return platform.system(), 0, 0


def notify_assoc_changed() -> None:
    """通知资源管理器刷新关联/图标缓存。"""
    try:
        SHCNE_ASSOCCHANGED = 0x08000000
        SHCNF_IDLIST = 0x0000
        _shell32.SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST, None, None)
    except Exception:
        pass


def _explorer_running() -> bool:
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq explorer.exe", "/NH"],
            capture_output=True,
            text=True,
            timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return "explorer.exe" in out.stdout.lower()
    except Exception:
        return True


def restart_explorer() -> bool:
    """结束并重新拉起资源管理器（桌面会短暂闪烁）。返回是否已重新启动。"""
    create_no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.run(
        ["taskkill", "/F", "/IM", "explorer.exe"],
        capture_output=True,
        creationflags=create_no_window,
        timeout=15,
    )
    time.sleep(0.8)
    if not _explorer_running():
        subprocess.Popen(["explorer.exe"], creationflags=create_no_window)
        time.sleep(0.5)
    notify_assoc_changed()
    return _explorer_running()


def get_last_relaunch_error() -> str:
    """最近一次提权重启失败的原因（成功时为空串）。"""
    return _last_relaunch_error


def construct_launch_params(extra_args: list[str]) -> str:
    """构造 ShellExecuteW 的 lpParameters —— 不包含可执行文件本身（它由 lpFile 指定）。"""
    args = [str(a) for a in extra_args]
    if getattr(sys, "frozen", False):
        argv = args  # exe 已由 lpFile 指定，这里只放额外参数
    else:
        argv = [os.path.abspath(sys.argv[0])] + args  # 非打包：第一项是 app.py 绝对路径
    return subprocess.list2cmdline(argv)


def relaunch_as_admin(extra_args: list[str] | None = None) -> bool:
    """以管理员身份重新启动本程序（UAC 提权），成功后调用方应退出当前进程。"""
    global _last_relaunch_error
    _last_relaunch_error = ""
    if getattr(sys, "frozen", False):
        exe = os.path.abspath(sys.executable)
        workdir = os.path.dirname(exe)
    else:
        script = os.path.abspath(sys.argv[0])
        exe = sys.executable
        workdir = os.path.dirname(script)
    params = construct_launch_params(extra_args or [])
    try:
        ret = _shell32.ShellExecuteW(None, "runas", exe, params, workdir, 1)
    except Exception as exc:  # noqa: BLE001
        _last_relaunch_error = f"{type(exc).__name__}: {exc}"
        return False
    code = int(ret) if ret else 0
    if code > 32:
        return True
    err = ctypes.get_last_error()
    _last_relaunch_error = (
        f"ShellExecuteW 返回 {code}（错误码 {err}）。可能是取消了 UAC 确认，或系统策略阻止了提权。"
    )
    return False


def get_last_regedit_error() -> str:
    """最近一次打开注册表编辑器失败的原因（成功时为空串）。"""
    return _last_regedit_error


def open_regedit_at(hive: str, key_path: str) -> bool:
    """打开 regedit 并尝试定位到指定键。

    Windows 11 的 regedit.exe 清单要求管理员权限，普通进程用 CreateProcess/subprocess
    直接启动会报 WinError 740（需要提升）；必须通过 ShellExecuteW("runas") 触发 UAC。
    LastKey 写入当前用户 HKCU（提权后仍为同一用户配置，regedit 启动时会读取该位置）。
    """
    global _last_regedit_error
    _last_regedit_error = ""
    root = "HKEY_CURRENT_USER" if hive == "user" else "HKEY_LOCAL_MACHINE"
    target = f"{root}\\{key_path}" if key_path else root
    try:
        registry.set_value(
            "user",
            r"Software\Microsoft\Windows\CurrentVersion\Applets\Regedit",
            "LastKey",
            target,
        )
    except Exception:
        # 定位失败不阻止打开注册表，仅影响打开后的默认位置
        pass
    exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "regedit.exe")
    if not os.path.isfile(exe):
        exe = "regedit.exe"
    workdir = os.path.dirname(exe) if os.path.dirname(exe) else None
    try:
        ret = _shell32.ShellExecuteW(None, "runas", exe, None, workdir, 1)
    except Exception as exc:  # noqa: BLE001
        _last_regedit_error = f"{type(exc).__name__}: {exc}"
        return False
    code = int(ret) if ret else 0
    if code > 32:
        return True
    err = ctypes.get_last_error()
    _last_regedit_error = (
        f"ShellExecuteW 返回 {code}（错误码 {err}）。可能是取消了 UAC 确认，或系统策略禁止运行 regedit。"
    )
    return False


def reveal_in_explorer(path: str) -> bool:
    """在资源管理器中打开文件夹或选中文件。"""
    try:
        if not path:
            return False
        if os.path.isfile(path):
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        elif os.path.isdir(path):
            os.startfile(path)
        else:
            return False
        return True
    except Exception:
        return False


def open_folder(path: str) -> bool:
    try:
        os.makedirs(path, exist_ok=True)
        os.startfile(path)
        return True
    except Exception:
        return False
