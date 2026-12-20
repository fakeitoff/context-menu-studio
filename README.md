# ContextMenu Studio · 上下文菜单工作台

Windows 11 可视化上下文菜单管理工具（Python + PySide6 + QFluentWidgets，Fluent 风格）。同时管理 **Win11 新式上下文菜单**（MSIX 应用清单声明，如 ChatGPT 的「Open project in ChatGPT」）、**经典 `shell\verb` 上下文菜单项** 与 **Shell 扩展处理器（shellex）**。

**当前版本：v1.1.0**（版本号定义在 `cms/__init__.py`，标题栏与设置页“关于”同步显示）。

所有修改只使用系统官方可逆机制（Blocked 列表、LegacyDisable / ProgrammaticAccessOnly，以及自定义项的独立键树快照），写入前自动记录原值，支持逐条撤销、一键还原；不删除任何系统原有的注册表键或文件（自定义项删除前保存完整键树快照，可撤销恢复）；不装服务、不联网。

## 界面

![总览](docs/shots/overview.png)

![深色主题](docs/shots/backup_dark.png)

## 功能

- **三个管理页**：Win11 新式上下文菜单、经典上下文菜单、Shell 扩展处理器；均支持搜索、筛选、开关启用/屏蔽，以及「用户 / 所有用户」作用域切换。触发方式：新式项直接鼠标右键就会出现在第一层圆角菜单（无需 Shift）；经典菜单项与 Shell 扩展（shellex）只在经典层生效，Win11 上需右键 →「显示更多选项」，或按住 Shift 再鼠标右键 / Shift+F10 打开经典菜单（Shell 扩展中属性页/拖放类屏蔽后未必表现为菜单项消失）。
- **批量操作与行「更多」菜单**：三个管理页表格支持按住 Ctrl / Shift 多选后批量启用/禁用/屏蔽；每行末尾「更多」可复制 CLSID、注册表路径、命令/组件路径，打开注册表位置，定位清单/组件文件，导出 `.reg`。
- **自定义经典菜单项**：在经典页点击「新增」，可从模板（管理员 CMD/PowerShell/Terminal、复制路径、记事本、指定程序等）快速创建；支持七类作用范围与指定扩展名、图标、`Extended`（仅 Shift）、`HasLUAShield` 盾牌与命令预览；自定义项（`CMS_` 开头，写入 HKCU）支持编辑、修改范围、删除，键树变更全部可撤销。仅出现在「显示更多选项」/ Shift+F10 的经典层，不进入右键第一层圆角新菜单。
- **调整现有经典项的作用范围**：将经典项复制到其他位置（文件夹/文件夹背景/桌面/驱动器/所有文件/所有对象/指定扩展名等），可选在原位置写入 `LegacyDisable` 隐藏原项，并自动调整 `%V ↔ %1` 命令占位符；撤销时自动清理副本并恢复原项。新式菜单范围写死在 MSIX 清单中，不支持修改。
- **方案与诊断**：配置方案（Profile）把屏蔽列表（用户级/系统级）、经典菜单禁用状态、自定义项与主题/默认作用域偏好保存为 JSON，支持导入、导出与一键应用（仅写入差异项，全部进撤销日志）；诊断面板只读检查命令目标失效、Shell 扩展组件缺失、新式清单组件未找到、用户/系统同名经典项。
- **全局搜索（Ctrl+F）**：不用先分辨菜单项属于哪一层；**不输关键词时默认直接列出全部条目**，可按来源（Win11 新式 / 经典菜单 / Shell 扩展）与开关状态（全部状态 / 仅已开启 / 仅已关闭）筛选；输入鼠标右键后看到的文字、应用名、命令、DLL 或 CLSID 可叠加检索并直接开关（标注来源层级与出现位置）。新式菜单的显示文字由应用运行时生成，可改用应用名或功能词搜索（如 ChatGPT、打开项目、7-Zip）。
- **备份与恢复**：自动记录每一步注册表值与键树变更的原值/快照，可逐条撤销、全部还原、导出 JSON 记录，也可删除单条记录或清空全部记录（删除/清空仅移除日志、不还原注册表，界面会明确确认提示）。
- **主题**：只保留浅色（白色）与深色（黑色）两种，首次运行按系统当前明暗初始化，之后记住选择。
- **弹性布局与窗口记忆**：窗口可自由拉伸（最小 960×600），表格多列自适应；关闭或调整后记住位置、尺寸和最大化状态，下次恢复；若记忆位置已跑到屏幕外会自动重置到主屏居中。
- **缩放适配**：Qt6 高 DPI + PassThrough 取整策略，适配 125%、150% 等系统缩放。
- **刷新与提权**：一键重启资源管理器；修改「所有用户」作用域或系统级（HKLM）项目时，可点击「以管理员身份重启」弹出 UAC 提权，成功后回到当前页面（也可以在 `Start.bat` 上选择「以管理员身份运行」）。

## 内置运行时与启动方式（推荐发布方式）

使用 **uv** 构建的项目专属便携 Python（python-build-standalone 完整 CPython 3.11.16）+ 项目依赖，全部放在 `runtime\python\`，与系统 Python 完全隔离，可随目录整体搬移。

| 启动入口 | 行为 |
| --- | --- |
| `Start.bat`（唯一入口） | 优先使用内置 `runtime\python\pythonw.exe`；缺失时回退系统 Python。需要查看报错时，可临时在命令行运行 `runtime\python\python.exe app.py` |

### 构建内置运行时

前置条件：安装 [uv](https://docs.astral.sh/uv/)（如 `winget install --id=astral-sh.uv -e` 或 `python -m pip install uv`）。构建脚本会：

1. 用 uv 下载便携完整 CPython 3.11.16 到 `runtime\python\`（python-build-standalone 发行包）；
2. 用 uv pip 从 **阿里云 PyPI 镜像** 安装 `requirements.txt` 依赖到该独立环境（可 `--index` 更换镜像）；
3. 移除未使用的 `PySide6-Addons / WebEngine / PDF`（恢复 Essentials 共享文件），显著减小体积；
4. 写入 `runtime\manifest.json`（软件版本、Python 与依赖版本、构建时间）。

```bat
python tools\build_runtime.py                 # 默认构建（约 300+ MB，已按需精简）
python tools\build_runtime.py --full-addons   # 保留完整 PySide6 组件（体积大很多）
python tools\build_runtime.py --index https://pypi.tuna.tsinghua.edu.cn/simple
```

- 构建缓存/临时目录在项目内 `tests\_runtime\uv_cache`、`tests\_runtime\tmp`，不写系统临时目录；
- `runtime\` 体积较大，**不提交 Git**（已忽略）；用户数据仍在 `data\`，与运行时无关；
- 从全局 Python `site-packages` 直接复制依赖也可行（相同 Python 3.11 x64、同版本 PySide6 时），但容易混入无关包或路径问题；构建脚本用 uv + 镜像更干净，依赖下载本身只需数秒。

### 发布打包

```bat
python tools\package_release.py               # 生成 release\ContextMenuStudio-v1.0.0.zip
python tools\package_release.py --version 1.0.0 --out D:\pkgs\my.zip
```

- zip 包含：源码、文档、图标、`启动*.bat`、`runtime\`（若已构建）；
- zip 不包含：`data\`（用户运行数据）、`.git\`、`tests\_runtime\`、`__pycache__` 等运行产物；
- 手动打包同理：在项目目录选中全部内容（或运行上面脚本），**排除 `data\`、`.git\`、`tests\_runtime\`、`__pycache__` 后**压缩为 zip 即可；用户解压后双击 `Start.bat` 使用，升级时保留其 `data\` 目录即可。
- **zip 内所有文件名均为 ASCII**（启动器为 `Start.bat`）：部分解压工具会忽略 zip 的 UTF-8 文件名标志并把非 ASCII 文件名解成乱码，因此打包内容不使用中文文件名。
- **下载后首次运行的安全提示**：从网上下载的 zip 解压出的文件会带 Windows“来自网络”标记（Mark of the Web），双击 `Start.bat` 可能弹出“打开文件-安全警告”。任选其一解除：
  - 解压前：右键 zip → 属性 → 勾选「解除锁定」→ 确定，再解压；
  - 解压后：在解压目录执行一次 PowerShell 命令批量解除（无需管理员）：
    ```powershell
    Get-ChildItem -Recurse -File | Unblock-File
    ```
  - 或右键单个 `Start.bat` → 属性 → 勾选「解除锁定」。
  - 说明：`.bat` 批处理本身无法数字签名，该提示与程序是否可信无关，仅是 Windows 对“来自网络文件”的通用确认；也可以在命令行里运行 `cmd /c Start.bat`，不会弹此提示。

## 环境要求与安装（系统 Python 开发模式）

> 说明：使用内置运行时（`runtime\python`）的发布包用户可跳过本节；本节面向直接用系统 Python 运行/开发的场景。

### 需要安装的环境

| 项目 | 要求 | 本机已验证版本 |
| --- | --- | --- |
| 操作系统 | Windows 10 / 11 x64（Win11 效果最佳，需 Windows 注册表 / 资源管理器 / UAC） | Windows 11 |
| Python | 3.11 x64（建议 3.11 或更新；需同时带 `python`、`pythonw` 和 `pip`） | 3.11.9 |
| PySide6 | Qt6 界面运行时（`requirements.txt` 已列出） | 6.11.1 |
| PySide6-Fluent-Widgets | Win11/Fluent 风格组件库（`requirements.txt` 已列出） | 1.11.2 |
| Pillow | 仅 `tools/make_icon.py` 生成图标时需要，运行主程序不依赖 | 11.1.0 |

> 未安装 Python 时：到 python.org 下载 Python 3.11 x64 安装包，安装界面勾选 **Add python.exe to PATH**；或执行 `winget install Python.Python.3.11`。

### 安装依赖的命令

在项目目录下打开命令提示符 / PowerShell 执行：

```bat
:: 1. 确认 Python 与 pip 可用
python --version
python -m pip --version

:: 2. 安装 requirements.txt 中的全部依赖
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

:: 3. 检查依赖是否就绪（打印 deps OK 即可；qfluentwidgets 若打印一行推广提示属正常）
python -c "import PySide6, qfluentwidgets; print('deps OK')"

:: 4. 启动（也可直接双击 Start.bat）
python app.py
```

### 配置 pip 镜像源（可选）

如果国内网络下载 PyPI 较慢，可以配置镜像源。**本机当前实际配置的是阿里云镜像**（`https://mirrors.aliyun.com/pypi/simple/`，`trusted-host = mirrors.aliyun.com`，写在 `C:\Users\<用户名>\AppData\Roaming\pip\pip.ini`）。常用镜像地址如下，任选其一：

| 镜像 | index-url | trusted-host |
| --- | --- | --- |
| 阿里云（本机当前使用） | `https://mirrors.aliyun.com/pypi/simple/` | `mirrors.aliyun.com` |
| 清华大学 | `https://pypi.tuna.tsinghua.edu.cn/simple` | `pypi.tuna.tsinghua.edu.cn` |
| 中国科学技术大学 | `https://pypi.mirrors.ustc.edu.cn/simple/` | `pypi.mirrors.ustc.edu.cn` |
| 腾讯云 | `https://mirrors.cloud.tencent.com/pypi/simple` | `mirrors.cloud.tencent.com` |
| 华为云 | `https://repo.huaweicloud.com/repository/pypi/simple/` | `repo.huaweicloud.com` |

**方式一：仅本次安装临时使用**（把地址换成上表任一镜像即可）：

```bat
python -m pip install -r requirements.txt -i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com
```

**方式二：永久写入用户配置**（写入 `%APPDATA%\pip\pip.ini`，之后所有 `pip install` 自动走该镜像；本机即使用这种方式）：

```bat
python -m pip config set global.index-url https://mirrors.aliyun.com/pypi/simple/
python -m pip config set global.trusted-host mirrors.aliyun.com

:: 查看当前生效的镜像与配置文件位置
python -m pip config list -v

:: 如要恢复官方源（可选）
python -m pip config unset global.index-url
python -m pip config unset global.trusted-host
```

也可以直接编辑 `%APPDATA%\pip\pip.ini`（没有就新建）：

```ini
[global]
index-url = https://mirrors.aliyun.com/pypi/simple/
trusted-host = mirrors.aliyun.com
```

离线机器：先在有网环境执行 `python -m pip download -r requirements.txt -d wheels`，把 `wheels` 文件夹拷过去后执行 `python -m pip install --no-index --find-links wheels -r requirements.txt`。

### 日常运行

双击 `Start.bat`（纯 ASCII 批处理，通过 `pythonw` 启动、无控制台窗口），或命令行执行 `python app.py`。

## 数据保存位置

全部保存在**程序所在目录下的 `data\` 文件夹**，不写入 `C:\Users\...` 系统用户目录：

- `data\settings.json`：主题、默认作用域、窗口位置与尺寸
- `data\history.json`：修改记录（可撤销日志，含键树快照）
- `data\backups\`：手动导出的备份文件
- `data\profiles\`：配置方案（`.json`）
- `data\exports\`：手动导出的 `.reg` 与方案文件

`data\` 会在首次运行或保存时自动创建。

## 安全说明

- 默认只写入当前用户（HKCU），免管理员；「所有用户」作用域或系统级经典项需要管理员权限（UAC）。
- 屏蔽以 CLSID 为单位，会同时影响同一提供程序 / 扩展的全部注册位置，界面与详情栏均有提示，随时可恢复。
- 写入前记录原值（自定义项/范围迁移额外记录完整键树快照），中途失败自动回滚；不删除系统原有注册表键或文件；仅自定义项删除其自身创建的键（可撤销恢复）。

## 验证与说明

- 本机实测扫描到：18 个 Win11 新式上下文菜单项（含 ChatGPT `OpenProjectInCodex`）、44 个经典上下文菜单项、103 个 Shell 扩展处理器。
- 31 项核心逻辑单测通过（扫描解析、开关回滚、撤销/删除/清空、全局搜索、提权参数、打开注册表提权、自定义项键树增删改与撤销、作用域复制与占位符转换、配置方案采集/校验/应用、诊断规则等）：`python -m unittest discover -s tests`（使用内存假注册表；测试临时目录只创建在项目内 `tests\_runtime\`，不使用系统临时目录）。
- 界面自测脚本 `tools/_ui_mvp_check.py`、`tools/_ui_search_check.py`：测试数据与截图只写入当前项目目录下的 `tests\_runtime\`（已被 `.gitignore` 忽略），不写系统临时目录、不触碰真实注册表。
- 参考并致谢两个 MIT 开源项目：[BluePointLilac/ContextMenuManager](https://github.com/BluePointLilac/ContextMenuManager)、[branhill/windows-11-context-menu-manager](https://github.com/branhill/windows-11-context-menu-manager)。
- 已知范围：经典菜单扫描覆盖七类主要位置（自定义项额外支持指定扩展名，但内置扫描仍不按 ProgID 逐一列出）；暂不含「发送到」与「新建」菜单管理；Shell 扩展作用域迁移暂未支持；Win11 新式菜单范围写死在 MSIX 清单中，无法通过本工具修改/新增（需 MSIX + COM 签名，属远期计划）；当前以源码方式运行，不打包 exe。
