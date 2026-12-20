"""打包发布 zip：包含源码与内置运行时（若有），排除 data/、.git/、tests/_runtime/ 等运行产物。

用法：
  python tools/package_release.py                 # 输出 release/ContextMenuStudio-v1.0.0.zip
  python tools/package_release.py --version 1.0.0
  python tools/package_release.py --out D:\\pkgs\\my.zip
"""
from __future__ import annotations

import argparse
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

EXCLUDE_DIRS = {
    ".git",
    "data",                # 用户个人数据（设置/撤销历史/方案/导出）
    "tests/_runtime",      # 测试运行产物
    "__pycache__",
    "build",
    "dist",
    "release",
    "runtime/.temp",       # uv 构建残留
}
EXCLUDE_FILES = {
    "debug.log",
    "Thumbs.db",
    "desktop.ini",
}


def version() -> str:
    text = (ROOT / "cms" / "__init__.py").read_text(encoding="utf-8")
    import re

    m = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    return m.group(1) if m else "1.0.0"


def should_skip(path: Path) -> bool:
    rel = path.relative_to(ROOT)
    parts = rel.parts
    if not parts:
        return False
    if parts[0] in EXCLUDE_DIRS:
        return True
    if "tests" in parts and "_runtime" in parts:
        return True
    if "runtime" in parts and any(p in (".temp", ".lock") for p in parts):
        return True
    if path.name in EXCLUDE_FILES:
        return True
    if "__pycache__" in parts:
        return True
    return False


def _collect_licenses(out_path: Path) -> None:
    """扫描 runtime/python 中的许可证文件并汇总到一个 txt。"""
    import os
    runtime_py = ROOT / "runtime" / "python"
    sections = []
    # Python 本体许可证
    py_license = runtime_py / "LICENSE.txt"
    if py_license.exists():
        sections.append(("=" * 60, "Python (PSF License)", "=" * 60, py_license.read_text(encoding="utf-8", errors="replace")[:3000]))
    # PySide6 / Qt 许可证
    pyside = runtime_py / "Lib" / "site-packages" / "PySide6"
    if pyside.exists():
        qt_license = pyside / "LICENSE.txt"
        if not qt_license.exists():
            qt_license = pyside.parent / "PySide6" / "Qt" / "LICENSE.txt"
        if qt_license.exists():
            sections.append(("=" * 60, "Qt / PySide6 (LGPL v3)", "=" * 60, qt_license.read_text(encoding="utf-8", errors="replace")[:3000]))
    # 通用：搜索 LICENSE*/COPYING* 文件
    for dp, dn, fn in os.walk(runtime_py):
        rel = os.path.relpath(dp, runtime_py)
        depth = len(Path(rel).parts)
        if depth > 3:
            continue
        for f in fn:
            if f.upper().startswith(("LICENSE", "COPYING", "NOTICE")) and f.upper().endswith((".TXT", ".MD", "")):
                fp = os.path.join(dp, f)
                if fp == str(py_license) or fp == str(qt_license):
                    continue
                try:
                    content = Path(fp).read_text(encoding="utf-8", errors="replace")[:2000]
                    pkg = os.path.basename(dp)
                    sections.append(("-" * 60, f"{pkg} / {f}", "-" * 60, content))
                except Exception:
                    pass
    lines = []
    for sep, title, sep2, content in sections:
        lines.extend([sep, title, sep2, "", content, "", ""])
    out_path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="打包发布 zip（含内置运行时，不含 data/ 等运行数据）")
    parser.add_argument("--version", default=version(), help=f"发布版本号（默认 v{version()}）")
    parser.add_argument("--out", default=None, help="输出 zip 路径（默认 release/ContextMenuStudio-v<ver>.zip）")
    args = parser.parse_args()

    out_path = Path(args.out) if args.out else ROOT / "release" / f"ContextMenuStudio-v{args.version}.zip"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if not (ROOT / "runtime" / "python" / "pythonw.exe").exists():
        print("[WARN] 未检测到 runtime\\python\\pythonw.exe：将打包“纯源码包”，用户需要自装 Python。")
        print("       如需内置运行时，请先执行：python tools\\build_runtime.py")

    # 生成 LICENSES.txt（收集内置运行时中的许可证文件）
    licenses_path = ROOT / "runtime" / "LICENSES.txt"
    if licenses_path.parent.exists():
        _collect_licenses(licenses_path)
        print("已生成 runtime/LICENSES.txt")

    files = [p for p in sorted(ROOT.rglob("*")) if p.is_file() and not should_skip(p)]

    # zip 内所有文件名均为 ASCII（启动器为 Start.bat），任何解压工具/系统区域设置都不会乱码；
    # 条目路径统一使用正斜杠，避免个别解压器把反斜杠当文件名一部分。
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for p in files:
            rel = p.relative_to(ROOT)
            arcname = (Path("ContextMenuStudio") / rel).as_posix()
            zf.write(p, arcname)

    size_mb = out_path.stat().st_size / 1048576.0
    print(f"已生成：{out_path}")
    print(f"包含文件：{len(files)} 个 · zip 大小 {size_mb:.1f} MB")
    print("提示：zip 不包含 data/（用户运行数据）。用户解压后首次运行会自动生成新的 data/。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
