r"""使用 uv 构建项目内置便携 Python 完整环境（方案 B）。

产物只写入当前项目目录：
  runtime\
    python\                       # uv 下载的 python-build-standalone 完整 CPython（可直接整体搬移）
      python.exe  pythonw.exe ...
      Lib\site-packages\          # uv 安装的项目依赖（与系统 Python 隔离）
    manifest.json                 # 版本与构建信息
  tests\_runtime\uv_cache\ / tmp\ # uv 缓存与临时目录（均在项目内，不进 Git）

说明：
  - 直接使用 uv 管理的完整便携 CPython 作为项目隔离环境，不使用 venv trampoline，
    避免虚拟环境 pyvenv.cfg 记录绝对路径导致 zip 解压到其他目录/机器后失效；
  - 默认用阿里云 PyPI 镜像安装依赖（--index 可改）；Python 本体由 uv 从
    python-build-standalone 下载（PyPI 镜像不提供该发行包）；
  - 默认移除未使用的 PySide6-Addons / WebEngine / PDF，并恢复 Essentials 共享文件以减小体积；
    如需完整 Qt 组件加 --full-addons。

用法：
  python tools\\build_runtime.py
  python tools\\build_runtime.py --full-addons
  python tools\\build_runtime.py --python 3.11.16 --index https://mirrors.aliyun.com/pypi/simple/
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNTIME = ROOT / "runtime"
RUNTIME_PY = RUNTIME / "python"
RUNTIME_TMP = ROOT / "tests" / "_runtime"
CACHE_DIR = RUNTIME_TMP / "uv_cache"
TMP_DIR = RUNTIME_TMP / "tmp"
DEFAULT_INDEX = "https://mirrors.aliyun.com/pypi/simple/"
DEFAULT_PYTHON = "3.11.16"

PACKAGE_NAMES = [
    "PySide6",
    "PySide6-Essentials",
    "PySide6-Addons",
    "PySide6-WebEngine",
    "PySide6-Pdf",
    "PySide6-Fluent-Widgets",
    "PySideSix-Frameless-Window",
    "Pillow",
]


def app_version() -> str:
    text = (ROOT / "cms" / "__init__.py").read_text(encoding="utf-8")
    m = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    return m.group(1) if m else "0.0.0"


def find_uv() -> str:
    uv = shutil.which("uv")
    if not uv:
        raise SystemExit(
            "未找到 uv。请先安装 uv（例如：winget install --id=astral-sh.uv -e 或 python -m pip install uv），"
            "然后重新运行本脚本。"
        )
    return uv


def make_env() -> dict[str, str]:
    env = os.environ.copy()
    # uv 缓存/临时目录、Python 安装目录全部限制在项目内，不写系统 temp 或用户目录
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    env["UV_CACHE_DIR"] = str(CACHE_DIR)
    env["UV_PYTHON_INSTALL_DIR"] = str(RUNTIME / "python")
    env["TMP"] = str(TMP_DIR)
    env["TEMP"] = str(TMP_DIR)
    env["TMPDIR"] = str(TMP_DIR)
    for key in ("VIRTUAL_ENV", "PYTHONPATH", "PYTHONHOME", "CONDA_PREFIX"):
        env.pop(key, None)
    return env


def run(cmd: list, env: dict[str, str] | None = None, title: str = "", check: bool = True):
    printable = " ".join(f'"{c}"' if " " in str(c) else str(c) for c in cmd)
    print(f"\n>>> {title or 'run'}\n    {printable}", flush=True)
    res = subprocess.run([str(c) for c in cmd], env=env)
    if check and res.returncode != 0:
        raise SystemExit(f"[ERROR] {title or 'command'} 失败（退出码 {res.returncode}）")
    return res


def capture(cmd: list, env: dict[str, str]) -> str:
    res = subprocess.run([str(c) for c in cmd], env=env, capture_output=True, text=True)
    if res.returncode != 0:
        raise SystemExit(
            f"[ERROR] 命令失败（{res.returncode}）：{' '.join(map(str, cmd))}\n{res.stderr or res.stdout}"
        )
    return res.stdout


def uv_pip(uv: str, env: dict[str, str], args: list, title: str, check: bool = True):
    """对项目独立 Python 环境执行 uv pip（--system 表示目标是独立的非 venv 环境）。"""
    cmd = [
        uv, "pip", *args[:1],
        "--python", RUNTIME_PY / "python.exe",
        "--system",
        *args[1:],
    ]
    return run(cmd, env, title, check=check)


def dir_size_mb(path: Path) -> float:
    total = 0
    if not path.exists():
        return 0.0
    for dp, _dn, fn in os.walk(path):
        for f in fn:
            try:
                total += os.path.getsize(os.path.join(dp, f))
            except OSError:
                pass
    return total / 1048576.0


def package_versions(env: dict[str, str]) -> dict[str, str]:
    code = (
        "import json, importlib.metadata as m\n"
        f"names = {PACKAGE_NAMES!r}\n"
        "out = {}\n"
        "for n in names:\n"
        "    try: out[n] = m.version(n)\n"
        "    except m.PackageNotFoundError: pass\n"
        "print('RUNTIME_JSON:' + json.dumps(out, ensure_ascii=False))\n"
    )
    out = capture([RUNTIME_PY / "python.exe", "-c", code], env)
    for line in reversed(out.splitlines()):
        if line.startswith("RUNTIME_JSON:"):
            return json.loads(line[len("RUNTIME_JSON:"):])
    raise SystemExit("[ERROR] 无法读取依赖版本")


def flatten_python_install() -> str:
    """把 uv 安装的 cpython-3.11.x-windows-x86_64-none 目录整理成稳定的 runtime\\python 根目录。

    uv 会在安装目录创建版本别名（符号链接/junction）和 .temp/.lock 等元数据；
    直接作为发布包会带绝对路径链接，这里只保留真实完整发行目录并提升为 runtime\\python。
    """
    if not RUNTIME_PY.exists():
        raise SystemExit("[ERROR] 未找到 runtime\\python")
    candidates = [
        d
        for d in RUNTIME_PY.iterdir()
        if d.is_dir()
        and not d.is_symlink()
        and re.match(r"^cpython-\d+\.\d+\.\d+-", d.name)
        and (d / "python.exe").exists()
    ]
    if not candidates:
        raise SystemExit("[ERROR] 未在 runtime\\python 中找到完整 Python 安装目录")
    installed = sorted(candidates)[0]
    tmp_dir = RUNTIME / "_python_base_tmp"
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir)
    installed.rename(tmp_dir)
    # 删除版本别名与临时元数据（别名此时指向已移走的目录，仅剩悬空链接/小文件）
    shutil.rmtree(RUNTIME_PY, ignore_errors=True)
    if RUNTIME_PY.exists():
        import stat

        for entry in RUNTIME_PY.iterdir():
            try:
                if entry.is_dir():
                    shutil.rmtree(entry)
                else:
                    entry.unlink()
            except OSError:
                pass
        shutil.rmtree(RUNTIME_PY, ignore_errors=True)
        if RUNTIME_PY.exists():
            try:
                os.chmod(RUNTIME_PY, stat.S_IWRITE)
                os.rmdir(RUNTIME_PY)
            except OSError:
                raise SystemExit(f"[ERROR] 无法清理旧目录：{RUNTIME_PY}")
    tmp_dir.rename(RUNTIME_PY)
    return installed.name


def build(args) -> int:
    uv = find_uv()
    env = make_env()
    uv_ver = capture([uv, "--version"], env).strip()

    if RUNTIME.exists():
        print(f"清理旧运行时：{RUNTIME}")
        shutil.rmtree(RUNTIME)
    RUNTIME.mkdir(parents=True, exist_ok=True)

    # 1) uv-managed 完整便携 CPython（python-build-standalone），不注册系统、不写用户 bin
    run(
        [
            uv, "python", "install", args.python,
            "--install-dir", RUNTIME_PY,
            "--no-bin", "--no-registry", "--managed-python",
        ],
        env,
        f"安装便携完整 Python {args.python} 到 runtime\\python",
    )
    dist_name = flatten_python_install()
    base_py = RUNTIME_PY / "python.exe"
    if not base_py.exists():
        raise SystemExit("[ERROR] 整理后未找到 runtime\\python\\python.exe")
    print("便携 Python:", base_py, f"（发行构建 {dist_name}）")

    # uv 的独立 Python 带 PEP 668 标记（EXTERNALLY-MANAGED，提示“managed by uv 不应修改”）；
    # 这是项目自己的运行时副本，移除标记后可用 uv pip 安装项目依赖。
    for marker in RUNTIME_PY.rglob("EXTERNALLY-MANAGED"):
        try:
            marker.unlink()
        except OSError:
            pass

    # 2) 直接用 uv pip 安装依赖到项目独立环境（隔离于系统 Python）
    uv_pip(
        uv, env,
        ["install", "-r", ROOT / "requirements.txt", "--default-index", args.index],
        "把 requirements.txt 依赖安装到项目隔离环境（阿里云镜像）",
    )

    # 3) 精简：移除未使用的 Addons / WebEngine / PDF
    # PySide6 多个 wheel 共享少量顶层文件（PySide6/__init__.py 等），卸载 Addons 后会连带
    # 删掉 Essentials 的共享文件，因此卸载后必须 --reinstall --no-deps 恢复同版本 Essentials。
    slimmed = False
    if not args.full_addons:
        ess_ver = capture(
            [
                base_py, "-c",
                "import importlib.metadata as m; print(m.version('PySide6-Essentials'))",
            ],
            env,
        ).strip()
        for pkg in ("PySide6-Addons", "PySide6-WebEngine", "PySide6-Pdf"):
            uv_pip(uv, env, ["uninstall", pkg], f"移除未使用的 {pkg}", check=False)
        uv_pip(
            uv, env,
            [
                "install", "--reinstall", "--no-deps",
                f"PySide6-Essentials=={ess_ver}",
                "--default-index", args.index,
            ],
            f"恢复 PySide6-Essentials {ess_ver} 的共享文件",
        )
        slimmed = True

    # 4) 依赖导入冒烟校验（QtCore/Gui/Widgets/Svg/Xml/Test + qfluentwidgets + Pillow）
    smoke = (
        "import PySide6, qfluentwidgets, PIL;"
        "from PySide6 import QtCore, QtGui, QtWidgets, QtSvg, QtSvgWidgets, QtXml, QtTest;"
        "print('RUNTIME_IMPORT_OK', PySide6.__version__, qfluentwidgets.__version__)"
    )
    run([base_py, "-c", smoke], env, "校验运行时依赖导入")

    # 5) 写 manifest + 记录 Python 自身版本
    py_ver = capture([base_py, "-c", "import platform; print(platform.python_version())"], env).strip()
    manifest = {
        "product": "ContextMenu Studio",
        "app_version": app_version(),
        "built_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "python": py_ver,
        "python_distribution": dist_name,
        "environment": "uv-managed standalone CPython + uv pip (isolated from system Python)",
        "python_path": "runtime/python/python.exe",
        "uv": uv_ver,
        "index": args.index,
        "slimmed_addons": slimmed,
        "packages": package_versions(env),
    }
    (RUNTIME / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print("\n=== 构建完成 ===")
    print(f"软件版本：v{manifest['app_version']} | Python {py_ver} | {dist_name}")
    print("依赖：" + "、".join(f"{k} {v}" for k, v in manifest["packages"].items()))
    print(f"体积：runtime 合计 {dir_size_mb(RUNTIME):.1f} MB（python {dir_size_mb(RUNTIME_PY):.1f} MB）")
    print("启动方式：Start.bat（默认优先内置项目环境，缺失时回退系统 Python）")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="使用 uv 构建项目内置便携 Python 完整环境")
    parser.add_argument("--python", default=DEFAULT_PYTHON, help=f"便携 Python 版本（默认 {DEFAULT_PYTHON}）")
    parser.add_argument(
        "--index",
        default=os.environ.get("CMS_UV_INDEX", DEFAULT_INDEX),
        help=f"PyPI 镜像地址（默认 {DEFAULT_INDEX}）",
    )
    parser.add_argument(
        "--full-addons",
        action="store_true",
        help="保留 PySide6-Addons/WebEngine/PDF 完整组件（默认移除，显著减小体积）",
    )
    args = parser.parse_args()
    return build(args)


if __name__ == "__main__":
    raise SystemExit(main())
