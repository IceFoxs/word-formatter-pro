# Word Formatter Pro

Word文档智能排版工具 —— 基于 **Python 3.12+ + python-docx + PySide6** 开发的 macOS / Windows 桌面应用。
按中国公文排版习惯自动处理：

- **页面**：页边距、页脚距、A4 强制、页码域（居中 / 奇偶分页，左右对齐）
- **标题体系**：自动识别主标题 / 副标题、一至四级标题、大纲级别（`outlineLvl`）
- **正文**：字体 / 字号 / 固定行距 / 首行缩进 2 字符 / 两端对齐 / 保留加粗·斜体·下划线·颜色
- **二级标题**：半角括号自动统一；`（一）标题。正文…` 同段智能拆分（标题与正文分别应用格式）
- **图 / 表标题**：查找图片或表格上/下方最近的居中 `图*` / `表*` 段落
- **附件**：识别 `附件1` / `附件：` 等独立段落，段前分页并按主副标题规则识别其标题
- **表格自动调整**（实验开关）：宽度、行高、列宽（按内容权重）、边框、单元格边距、表头加粗、智能对齐
- **文本预处理**：TXT/MD 编码探测、Markdown 清理、三种空行处理模式、符号标准化（实验开关）
- **输入格式**：`.docx` `.doc` `.wps` `.txt` `.md`；批处理 + 直接输入文本
- **安全**：排版与转换全程离线、不修改源文件，所有修改都在系统临时副本上进行；仅更新检查/下载会访问 GitHub Releases（可在设置中关闭）

核心排版引擎与 GUI 完全解耦，可同时被界面、命令行和测试复用。

## 界面预览

![主界面预览](docs/preview.png)

- **左侧导航栏**：主界面左侧为可收起/展开的导航侧栏（展开 188px，收起时完全隐藏不保留图标窄条，状态记忆于 `ui.json`），顶栏按钮一键收展；导航项用于切换各功能模块页面（现有主界面已独立为「文档排版」模块页面）；底部固定「设置」入口（与顶栏齿轮等效）；侧栏收展与窗口尺寸变化通过复用定时器合并布局，避免连续操作堆积回调。主界面采用「左灰侧栏 + 右白色圆角内容卡」格局，页面内卡片融入整页大卡，调试日志框跟随主题配色（浅色浅底 / 深色深底）
- **主界面模块页**：顶部标题栏 + 左侧导航栏 + 双栏布局：左侧文件/文本输入、开始处理、进度与操作日志；右侧可滚动的参数设置面板（六个分区 + `?` 规则说明）
- 浅色现代风格：白色卡片、圆角输入框、渐变主按钮、自定义复选框/滚动条、应用图标
- 支持文件与文件夹拖拽；参数修改后自动保存到用户配置目录（无需另存为），底部提供“恢复内置默认”
- **可折叠参数分区**：页面设置 / 标题样式 / 正文与层级 / 表格内容 / 其他元素 / 通用开关，点击分区标题即可折叠展开，`?` 规则徽标仍可单独点击；「参数设置」标题行最右侧提供一键全部折叠/展开的图标按钮；底部自动保存路径提示与「恢复内置默认」固定在面板底部，不随参数滚动
- **分平台标题栏**：macOS 保留系统原生标题栏与左上角红黄绿按钮（原生 hover 与按压行为），标题文字隐藏、标题栏与顶栏融为一体；Windows / Linux 使用无边框窗口，右上角自绘 Windows 风格窗口按钮（最小化、最大化/还原、关闭，悬停灰色、关闭悬停红色），顶栏空白处可拖动窗口、双击最大化/还原、拖动窗口边缘缩放。顶栏仅保留功能入口：左侧为侧边栏开关，右侧为「主题切换图标 → GitHub 仓库图标 → 设置齿轮」，不显示应用 Logo、产品名称与版本号；macOS 系统菜单栏提供「主题」菜单与标准应用菜单（关于、检查更新…、偏好设置… ⌘,、隐藏/隐藏其他/全部显示、退出 ⌘Q，系统标准项已中文化）
- **列表行内操作**：每个文件行提供「处理 / 预览 / 详情 / 移除」按钮（右键菜单同样可用）。「预览」由「设置 → 预览配置」开关控制，**默认关闭，开启后列表才显示「预览」按钮**；在软件内高保真查看 `.docx`（内置 docx-preview + jszip 离线生成自包含预览页，用系统默认浏览器或指定浏览器打开，不联网、不打包 Chromium）：按纸张尺寸自动分页、跨页表格按行拆分并保留列宽，缺失字体按公文字体回退链还原观感；启动时探测系统能力（预览资源、临时目录可写、系统存在可用浏览器/文件打开程序），不具备时按钮自动禁用并在提示中说明原因。「预览配置」还会自动检测本机已安装的浏览器（macOS 扫描 `/Applications`、`~/Applications`；Windows 查注册表 App Paths 与常见安装目录；Linux 查 PATH），可指定用某个浏览器打开预览页，或保持「系统默认浏览器」。
- **配置模板**：右侧“配置模板”栏选择模板一键套用；选中模板后修改参数并点击“保存模板”即可更新该模板；未选模板时按钮为“新建模板”，点击直接以唯一名称（`我的模板` / `我的模板 2`…）保存并选中，不弹命名框；模板项右键可重命名。模板默认存于 `~/.icewords/template/` 目录（Windows：`C:\Users\<用户名>\.icewords\template\`）
- **设置页面**：右上角齿轮图标打开左侧导航 + 右侧设置卡片布局（含“搜索设置项”过滤）——「常规」（语言：English / 简体中文 / 繁體中文 分段选择并保存到 `ui.json`、外观主题、输出目录、使用说明、重置界面布局）、「预览配置」（启用文档预览开关——开启后列表才显示「预览」按钮；自动检测本机已安装浏览器并可选择预览浏览器；显示系统预览能力）、「配置模板」（左侧模板列表 + 右侧完整参数编辑区，可修改所选模板的全部 48 项参数后“保存模板”/“应用此模板”，支持另存为新模板、删除，模板项右键重命名）、「模板与迁移」（默认模板目录 `~/.icewords/template`、自定义目录、恢复默认、打开目录、迁移已有配置）、「外观」（14 套主题预览网格，即点即换）、「更新管理」（自动检查/自动下载开关、立即检查、后台下载与进度、更新日志折叠展开与分页加载）、「关于」（版本、平台、构建信息、许可）
- **版本更新**：更新源为 GitHub Releases——检查时优先调用 GitHub API，遇到限流（HTTP 403）或接口不可达时自动回退到 Release 页面 / Atom 源获取版本号、更新日志与安装包下载链接，直接从 `github.com/.../releases/download/...` 下载。发现新版本后确认即可在后台下载并自动安装（macOS 挂载 DMG 替换应用并重启，Windows 静默运行安装程序后自动重启），主界面不阻塞；支持启动 5 秒后及每小时自动检查、发现新版本自动后台下载（均可关闭）
- **输出目录**：默认保存到当前平台的下载目录（macOS/Linux：`~/Downloads`，Windows：系统“下载”Known Folder，Linux 支持 XDG 配置），可在「设置 → 常规 → 输出目录」更改/恢复默认/打开（写入 `ui.json`）；主界面「输出目录」栏可临时更改本次运行的输出目录（显示“（临时）”）。点击“开始处理”后文件直接输出到该目录，不再弹出文件/文件夹选择框；批量文件输出为 `<原文件名>_formatted.docx`（已带 `_formatted` 后缀的输入不会重复追加），文本模式输出为 `formatted_document.docx`，目标已存在时自动追加数字后缀（`_1`、`_2`…），不覆盖已有文件（CLI 同样生效）
- **14 套主题与「外观」设置**：内置 7 套浅色主题（宣纸 / 素雪 / 青岚 / 丁香 / 胭脂 / 豆青 / 素笺）与 7 套深色主题（墨夜 / 沧海 / 雾凇 / 暮山 / 松烟 / 玄漆 / 灯下），设置 →「外观」以缩略预览网格选择、即点即换并自动记住；新增主题只需在 `theme_presets.py` 追加一条种子色配置，画廊与调色板自动生效。点击顶栏设置齿轮左侧的月亮/太阳图标在浅色/深色模式间切换（记住各模式上次选用的主题）。样式表 14 套主题共用一份，切换只替换 QPalette 并轻量 re-polish（实测主题切换 ~210ms，禁止重建样式表）；macOS / Windows 原生标题栏随主题同步配色；下拉选择框弹出列表随主题样式，且不响应滚轮误改（滚轮继续滚动页面）
- **配置迁移**：支持从已有配置目录（`config.json` / `templates.json`）及默认模板目录迁移到当前目录，不覆盖已有文件

## 工程结构

```
word-formatter-pro/
├─ pyproject.toml
├─ src/wfp/
│  ├─ version.py                # 单一版本来源 (1.0.3)
│  ├─ config.py                 # 48 键配置 Schema、默认值、字号表、预设字体
│  ├─ cli.py                    # 命令行：wfp format ... / wfp gui
│  ├─ engine/
│  │  ├─ core.py                # WordProcessor：排版引擎（无 GUI 依赖）
│  │  ├─ docx_preprocess.py     # 纯 Python 预处理：接受修订、自动编号转文本
│  │  └─ legacy.py              # Windows WPS/Word COM（仅 .doc/.wps 旧格式转换）
│  ├─ platform/
│  │  ├─ config_store.py        # ~/.icewords 配置/主题/下载目录解析/输出目录设置，配置迁移
│  │  ├─ paths.py               # 输出文件命名（重名自动追加 _1/_2 后缀，不覆盖已有文件）
│  │  ├─ templates.py           # 模板文件存储（~/.icewords/template 或自定义目录）与迁移
│  │  ├─ updater.py             # 检查更新（GitHub API + Release 页面回退）、下载、平台安装
│  │  └─ fonts.py               # 字体探测与跨平台回退映射
│  └─ ui/
│     ├─ app.py                 # QApplication 引导、明暗主题与字体
│     ├─ theme.py               # 调色板驱动的共用 QSS、明暗主题切换、原生标题栏与 SVG 渲染
│     ├─ main_window.py         # 主窗口
│     ├─ params_panel.py        # 可折叠参数面板 + 配置模板栏 + 自动保存
│     ├─ template_dialog.py     # 设置对话框（常规/配置模板/模板与迁移/更新管理/关于）
│     ├─ update_manager.py      # 后台更新控制器（定时检查、异步下载/安装、更新日志分页）
│     ├─ widgets.py             # 占位列表、拖拽、帮助徽标、分区标题、开关、禁滚轮下拉
│     ├─ worker.py              # 后台排版线程（Qt 信号回报）
│     ├─ help_text.py           # 帮助与提示文案
│     └─ assets/                # 应用图标（含矢量 app_icon.svg）与控件图标（由 tools/make_icons.py 生成）
├─ tests/                       # 205 项测试：规则/端到端/OOXML/结构/配置/模板/主题/输出目录/更新/CLI/GUI（离屏）
├─ tools/
│  ├─ make_icons.py             # 生成 png/ico/icns 图标资源
│  ├─ set_version.py            # 按发布版本号同步 version.py / pyproject / Windows 版本资源 / Inno / README
│  └─ screenshot_ui.py          # 离屏渲染界面截图（开发自检）
└─ packaging/
   ├─ pyinstaller/              # wfp_gui.spec、wfp_cli.spec
   ├─ macos/build_macos.sh      # 生成 .app、dist/wfp-cli、.dmg（可选签名与公证）
   ├─ windows/build_windows.ps1 # 生成 onedir 可执行文件、portable zip、Inno 安装包
   ├─ windows/installer.iss     # Inno Setup 安装脚本
   ├─ windows/version_info.txt  # Windows 版本资源
   └─ icons/                    # app.ico / WordFormatterPro.icns / app_icon.png
```

## 开发环境

需要 Python 3.10+（推荐 3.12/3.13）。

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"         # Windows: .venv\Scripts\pip install -e ".[dev,win]"
```

运行：

```bash
.venv/bin/wfp-gui                         # 启动图形界面（等价于 .venv/bin/python -m wfp）
.venv/bin/python -m wfp --version
.venv/bin/python -m wfp format a.docx b.txt -o out/          # 命令行排版
.venv/bin/python -m wfp format ./docs -o out/ -r             # 递归处理目录
```

## 测试

```bash
# 图形界面测试使用 offscreen 平台，无需显示器
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q
```

测试全部基于**自造数据**：测试代码通过 `python-docx` 动态生成标题/副标题/各级标题/表格/图题/附件等文档，并生成 TXT（含 GBK 编码）、Markdown、参数 JSON；覆盖：

- 文本规则：符号标准化（小数保护、引号、省略号、括号、英文相邻保护）、Markdown 清理、三种空行模式与边界
- 端到端 DOCX：标题/副标题识别、大纲级别、字体字号、行距、缩进分支、二级标题括号统一与段内拆分、图表标题、附件（段前分页 + 标题/副标题）、页边距、A4、奇偶页码域、表格（列宽/边框/行高/对齐优先级）
- 引擎细节：run 重分配、字段/图片 OOXML 保护、临时文件命名与清理、旧格式缺失转换器时跳过、源文件哈希不变
- 配置：兼容历史配置键（`use_times_new_roman` / `remove_blank_lines` / 空行别名）、用户配置保存与首次迁移、48 键完整性
- 结构兼容：目录（TOC 样式/域）原样跳过、原生 Heading 1–4 样式与本地化样式名、副标题空行阈值
- 命令行：`format` 单文件、`--version`、非法文件返回非零
- GUI（离屏）：配置回显/采集/联动禁用、字体下拉分隔符保护、参数修改自动保存与恢复内置默认、文件去重/移除/清空、大文件夹确认、直接文本完整排版流程、批量文件完整排版流程、进度与按钮恢复

## 配置与字体

- **配置位置**：用户家目录下的固定目录 `<home>/.icewords/`（macOS/Linux 取 `$HOME`，Windows 取 `%USERPROFILE%`/`%HOMEDRIVE%%HOMEPATH%`）：
  - `<home>/.icewords/config.json`：当前参数（自动保存）；
  - `<home>/.icewords/ui.json`：界面语言、主题模式、输出目录、自定义模板目录、自动检查/自动下载更新开关、预览配置；
  - `<home>/.icewords/template/*.json`：配置模板（默认目录，可在设置中更改并迁移）；
  - 默认输出目录：系统下载目录（macOS/Linux `~/Downloads`，Windows 系统下载文件夹；可在设置中更改）。
- **旧配置目录迁移**：旧版使用的 `<home>/hs-words/` 会在启动时自动**逐文件复制**到 `<home>/.icewords/`（不覆盖已有文件、不删除旧目录）；也可在「设置 → 模板与迁移 → 立即迁移」手动触发并查看迁移结果。
- **首次启动**：若无用户配置，会读取可执行文件同目录或当前目录的 `default_config.json`；都不存在则使用随附默认值（`use_custom_english_font=true`）。
- **自动保存**：任意参数修改（含恢复默认）在停顿约 0.45 秒后自动写入上述用户配置目录的 `config.json`，关闭窗口时立即落盘。
- **字体回退**：默认配置的中文字体（方正小标宋简体、仿宋_GB2312、楷体_GB2312 等）在 macOS 上通常缺失。程序启动时用 `QFontDatabase` 枚举系统字体，按 `wfp/platform/fonts.py` 的映射表自动回退（如 方正小标宋简体 → Songti SC、仿宋_GB2312 → STFangsong、楷体_GB2312 → Kaiti SC），并在日志中列出替换结果。**不捆绑任何商业字体**。命令行（`wfp format`）不启用字体回退，直接写入配置字体名。
- **文档预处理（不调用外部程序）**：`.docx` 的接受修订、自动编号转文本（含多级编号、样式编号、中文/罗马/字母等编号格式）由 `docx_preprocess.py` 用 python-docx/lxml 自行完成；`.txt/.md` 直接由 python-docx 生成。任何情况下都不会启动 Word/WPS/LibreOffice 处理 `.docx`。
- **旧格式 `.doc/.wps`**：
  - Windows：尝试 WPS/Word COM（`KWPS.Application` → `Word.Application`）转换为 `.docx`；若转换失败或未安装，计入"跳过"（不调用 LibreOffice）。
  - macOS/Kylin/Linux：无法自行解析旧格式且不调用外部程序，直接计入"跳过"，`.docx/.txt/.md` 正常处理。
  - 处理前确认弹窗仅在 Windows 且本次任务真正会调用 WPS/Word（列表含 `.doc/.wps`）时出现；纯 `.docx/.txt/.md` 或文本处理不弹出。
- **拖拽**：PySide6 原生拖拽，macOS 与 Windows 均可拖入文件/文件夹。

## 打包发布

### 版本号管理

版本号的唯一来源是 `src/wfp/version.py` 的 `__version__`。发布新版本时只需执行一次：

```bash
python tools/set_version.py 3.0.1        # 也可写 v3.0.1
python tools/set_version.py --check      # 校验所有派生位置是否与 version.py 一致（CI 用）
python tools/set_version.py --show       # 打印当前版本号
```

工具会自动同步以下位置，构建产物（窗口标题/版本胶囊、`wfp-cli --version`、macOS Info.plist 与 DMG 文件名、Windows 文件属性与文件名、Inno Setup 安装包版本与 Setup 文件名）都从这些位置取值：

- `src/wfp/version.py`：`__version__`（如 `3.0.1`，支持 `3.1.0-rc.1` 预发布后缀）
- `pyproject.toml`：`version`（PEP 440，如 `3.1.0rc1`）
- `packaging/windows/version_info.txt`：Windows 文件版本资源（数值四元组 + 版本字符串）
- `packaging/windows/installer.iss`：Inno Setup `MyAppVersion`（纯数值 `X.Y.Z`）
- `README.md`：文档中已有的版本号字样

CI 在发布 GitHub Release 时自动读取 Release 的标签版本号，或手动运行 `workflow_dispatch` 并填写 `version` 时，会自动执行 `python tools/set_version.py <版本号>` 后再构建，无需手动改文件。

### macOS（在 macOS 上执行）

```bash
bash packaging/macos/build_macos.sh
```

产物：

- `dist/WordFormatterPro.app`（`LSMinimumSystemVersion 11.0`，含图标与 Info.plist）
- `dist/wfp-cli`（独立命令行可执行文件）
- `dist/WordFormatterPro-1.0.3-macOS-<arch>.dmg`（含 Applications 快捷方式）
- 默认做 ad-hoc 签名；设置 `SIGN_IDENTITY="Developer ID Application: ..."` 后使用 hardened runtime 签名，再设置 `NOTARY_PROFILE="<keychain profile>"` 可自动 `notarytool submit` + `stapler staple`。

### Windows（在 Windows 10/11 x64 上执行）

```powershell
powershell -ExecutionPolicy Bypass -File packaging\windows\build_windows.ps1
# 或双击 packaging\windows\build_windows.bat
```

产物：

- `dist\WordFormatterPro\WordFormatterPro.exe`（onedir，含图标与版本资源，启动快、便于签名）
- `dist\wfp-cli.exe`（命令行）
- `dist\WordFormatterPro-1.0.3-win64-portable.zip`（绿色便携版）
- `dist\WordFormatterPro-Setup-1.0.3-win64.exe`（Inno Setup 安装包，需本机安装 Inno Setup 6；脚本会自动探测 `ISCC.exe`）

### 冒烟验证

```bash
# 打包后的 GUI 可执行文件支持无界面冒烟：启动窗口 + 用内置引擎排版一份自造文本后自动退出
QT_QPA_PLATFORM=offscreen WFP_SMOKE_TEST=1 WFP_SMOKE_OUTPUT=/tmp/smoke_gui.txt \
  dist/WordFormatterPro.app/Contents/MacOS/WordFormatterPro
cat /tmp/smoke_gui.txt        # 期望输出 OK

dist/wfp-cli format sample.txt -o out/
```

日常测试见 `.github/workflows/test.yml`：每次 `push` / `pull_request`（以及手动 `workflow_dispatch`）都会在 `macos-15-intel`、`macos-15`、`windows-latest` 上执行版本号一致性校验 + 全量测试，不构建安装包；提交阶段就能拦住会卡住打包的问题。

CI 工作流见 `.github/workflows/build.yml`：

- 触发：**仅在发布 GitHub Release（`release: published`）时自动执行**；普通 `push` / PR 不再触发构建。另保留手动 `workflow_dispatch`（可填版本号）用于补打或重跑。
- 版本号：发布 Release 时自动取 Release 标签（如 `v1.0.0` → `1.0.0`）并写入 `version.py` / `pyproject.toml` / Windows 版本资源 / Inno Setup / README；手动触发未填版本时执行 `--check` 校验版本号一致性。
- 矩阵：`macos-15-intel`（Intel x86_64）、`macos-15`（Apple Silicon arm64）、`windows-latest`（x64）。
- 每个平台依次执行：安装依赖 → 跑全量测试（离屏 Qt）→ 构建安装包（macOS：`.app` / `wfp-cli` / `.dmg`；Windows：`WordFormatterPro.exe` / `wfp-cli.exe` / 便携 zip / Inno Setup 安装包）→ 成品冒烟测试（CLI 排版 + 打包 App 自检输出 `OK`）→ 上传构建产物（Actions Artifacts）。
- Windows 构建自动通过 Chocolatey 安装 Inno Setup；简体中文安装界面语言包随仓库提供（`packaging/windows/ChineseSimplified.isl`）。
- 发布 Release 时，**每个平台构建并冒烟通过后立即上传本平台安装包到该 Release**（不等待其他平台完成；已有 Release 只追加/覆盖产物文件、不改已有说明）。手动运行 `workflow_dispatch` 并填写 `version` 时同样上传到对应 `v<version>` 的 Release（用于补打历史版本）。
- 注意：Release 触发时工作流与构建代码取自该 Release 对应标签的提交，因此发布前请确保标签指向包含最新工作流/打包脚本的提交。

### 单独构建 macOS Apple Silicon（arm64）

`.github/workflows/build-macos-arm64.yml` 是独立的手动工作流：

- 在 Actions 页面选择 **Build macOS arm64** → **Run workflow**，填写 `version`（如 `1.0.0`，也可填 `v1.0.0`），可选填 `release_tag` 覆盖目标 Release 标签（默认 `v<version>`）。
- 在 `macos-15`（Apple Silicon）上执行测试 → 构建 `.app` / `wfp-cli` / arm64 `.dmg` → 冒烟测试，完成后立即把 DMG 上传到对应 Release（不等待也不影响主工作流）。

## 依赖与许可

`python-docx` (MIT)、`lxml` (BSD-3-Clause)、`PySide6` (LGPLv3，动态链接)、`platformdirs` (MIT)、`mistune` (BSD-3-Clause，更新说明 Markdown 渲染)、`pyinstaller` (GPLv2 with bootloader exception，仅构建期)。
