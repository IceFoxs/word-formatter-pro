# GitHub 同类开源项目与开源协议调研报告

> 调研日期：2027-01-01　｜　调研对象：Word 文档自动排版 / 公文格式处理 / 文档格式化工具
> 数据来自公开网页与 GitHub 页面快照（约 2026-10 至 2026-12 底），星标数、功能与许可证随时可能变动，**正式借鉴或集成前请以仓库当前 `LICENSE` 文件与官方文档为准**。

## 1. 调研目的与范围

本项目（Word Formatter Pro，下称"本项目"）是跨平台 Word 文档排版桌面工具。本次调研希望回答三个问题：

1. GitHub 上是否有功能相近的开源软件？它们分别做到什么程度？
2. 这些项目的开源协议是什么？哪些可以安全参考，哪些必须回避？
3. 有哪些产品方向、功能点或体验可以独立借鉴，同时不产生版权风险？

调研范围限定为**公开 GitHub（及 Gitee 镜像）项目**，不含闭源商业插件（如部分商业"排版助手"软件）。

## 2. 同类项目一览

### 2.1 桌面 / 图形界面工具（与本项目最接近）

| 项目 | 仓库 | 形态 / 语言 | 许可证 | 规模（快照） | 定位 |
|---|---|---|---|---|---|
| Word-Formatter-Pro | github.com/cwyalpha/Word-Formatter-Pro | 桌面 APP / Python | **MIT** | ~1013★，111 fork，持续活跃 | 批量把混乱 Word / WPS / TXT 转规范 .docx；参数可调；默认按公文规范 |
| docformat-gui（公文格式处理助手） | github.com/KaguraNanaga/docformat-gui | 桌面 GUI + 网页版 / Python | **MIT**（部分聚合站标 Other，仓库 README 声明 MIT） | ~840★ | 一键修复 Word 格式（标点、页边距、字体字号、缩进、行距、编号、背景色），支持修订标记、批量、.doc/.wps |
| 小恐龙公文排版助手（gw） | github.com/xkonglong/gw | Word / WPS 插件（C# / VBA） | **MIT**（2026-10-21 起开源；此前为免费闭源分发） | ~317★，33 commits | 严格按 GB/T 9704—2012 一键设版式、标题样式、红头红线和版记、页码；VBA 扩展 |
| Gov Doc Formatter | github.com/BrucejiY/gov-doc-formatter | Python 脚本 + AI 校对流程 | **MIT** | 2★，1 commit | 清洗 Markdown/PDF 转换噪音，统一单位/时间用词，套国标格式，生成排版报告 |
| Gov-Doc | github.com/Joshua9689/gov-doc | CLI / python-docx | 未确认（Gitee README 显示 WTFPL，GitHub 版 LICENSE 需自查） | 小项目 | 15 种文种、AI 自然语言驱动、格式检查、Word/PDF 输出 |

### 2.2 Agent Skill / CLI 形态的公文排版工具包

| 项目 | 仓库 | 许可证 | 规模（快照） | 要点 |
|---|---|---|---|---|
| dyz-gongwen-skills | github.com/duyunzhoudyz/dyz-gongwen-skills | 未确认（需自查） | ~1.1k★ | 26 个 AI 公文套件，含 GB/T 9704 版式 Word / HTML 输出、OFD 体检；偏"公文写作"流程 |
| document-format-skills | github.com/KaguraNanaga/document-format-skills | **MIT** | ~245★ | 基于 Claude Skill 的公文/学术/法律预设排版工具包，含诊断、标点混用、页码表格格式化 |
| gongwen-skill | github.com/linhut/gongwen-skill | **PolyForm Noncommercial 1.0.0**（当前版本；作者说明 v2.40.1 及更早为 MIT） | ~146★，活跃 | 33 个子命令：格式检查修复、Word 原生修订+批注润色、模板、版头版记注入等 |
| gbt9704-format | github.com/shuzhao1133/gbt9704-format | **MIT** | 7★ | 按 GB/T 9704-2012 统一版式，产出"批注版 + clean 版"，可作为 CLI / Agent Skill |
| chinese-formal-document-format | github.com/ianlinkstudy/chinese-formal-document-format | **MIT** | ~36★ | 只改格式不改文字；处理 DOCX 并核验正文/表格/页眉页脚完整性 |
| official-document-template | github.com/Ann-L1/official-document-template | **MIT** | 2★，4 commits | SKILL.md 规则 + `generate_docx.py`；公文与普通报告区分、表头跨页重复、奇偶页页码、缺字体回退 |

### 2.3 相关但非同类

- **WordCraft**（github.com/storytold/wordcraft）：Rust 编写的开源文字处理软件（~1.96 万★，**Apache-2.0**），原生读写 .docx，定位是"编辑器"而非"一键排版"。
- **python-docx**：本项目当前使用的底层库，许可证 **MIT**（需保留其版权与许可声明）。
- **LibreOffice**：**MPL-2.0**（文件级弱 copyleft），文档转换/渲染类工具常调用。
- **Pandoc**：**GPL-2.0-or-later**，如将其作为独立可执行程序调用通常可行，但**不能把其代码并入本项目**。

## 3. 功能对比（与本项目重叠度）

| 能力 | 本项目（WFP）现状 | 同类代表项目 |
|---|---|---|
| 多级标题识别、主标题/图表标题 | ✅ | Word-Formatter-Pro、docformat-gui |
| 公文默认参数（页边距/字体/字号/行距/缩进） | ✅ | 全部同类 |
| 参数模板 / 配置方案 | ✅ 内置 + 自定义模板 + 配置模板目录 | Word-Formatter-Pro（配置方案）、docformat-gui（自定义预设） |
| 文件批量 + 文本直接输入 | ✅ | Word-Formatter-Pro、docformat-gui |
| .doc / .wps 自动转换 | ✅（依赖 Office/WPS 等外部工具，本项目当前走 python-docx + 转换逻辑） | Word-Formatter-Pro、docformat-gui |
| 字体缺失检测与回退提示 | ✅ | official-document-template（缺字体回退） |
| 图形界面 + 主题 / 外观 | ✅ 14 套浅/深主题、左侧导航、设置页 | docformat-gui（现代化 UI） |
| 自动更新（GitHub Release） | ✅ | —（同类少见） |
| 格式诊断 / 检查报告 | 部分（调试日志） | docformat-gui 诊断模式、Gov-Doc/gbt9704-format 检查清单、gongwen-skill verify |
| 保留/输出 Word 修订标记 | ❌ | docformat-gui、gongwen-skill |
| 标点全半角修复、序号统一清理 | ❌ | docformat-gui、Gov Doc Formatter |
| 表格自动优化（列宽/行高/表头） | 部分（表格开关） | docformat-gui |
| 红头/红线/版记/页码/版头版记注入 | 部分（参数面板含页脚距等，无红头元素插入） | 小恐龙 gw、gongwen-skill |
| AI 自然语言驱动生成 | ❌ | Gov-Doc、gongwen-skill、dyz-gongwen-skills |
| 一键"全部折叠"、进度与日志 | ✅ | 少见 |

**差异与机会**：
- 本项目优势在于**完整桌面体验**：多主题、可收起导航、模板管理、自动更新、后台线程下载安装、跨平台打包；
- 典型的补充功能方向（仅借鉴产品概念、独立实现）：**格式诊断报告**（检查项清单 + 一键修复）、**保留修订标记**（track changes 输出）、**标点/序号规范清理**、**表格自动适配**、部分元素（红头/版记/页码）自动生成。

## 4. 开源协议与合规风险清单

| 许可证 | 类型 | 能否参考思路 | 能否复用代码（并入本项目） | 必须遵守 |
|---|---|---|---|---|
| **MIT** | 宽松 | ✅ | ✅ 可，但须保留原版权声明与许可文本；不可用作者名义背书 | 保留 copyright & permission notice；注明来源 |
| **Apache-2.0** | 宽松 + 专利授权 | ✅ | ✅ 可，需附 NOTICE（如有）并标明修改 | 保留 LICENSE、NOTICE、修改说明；商标不授权 |
| **BSD-2/3-Clause** | 宽松 | ✅ | ✅ 可（3-Clause 禁止用作者名背书） | 保留声明 |
| **MPL-2.0** | 文件级弱 copyleft | ✅ | ⚠️ 仅可独立文件修改并保持 MPL；不能把其文件改成 MIT | 被修改文件必须继续 MPL 并公开源码 |
| **LGPL-2.1/3.0** | 弱 copyleft | ✅ | ⚠️ 仅动态链接/独立进程调用可，不宜静态并入 | 允许用户替换该库 |
| **GPL-2.0/3.0** | 强 copyleft | ✅（只读公开资料） | ❌ 不可把代码并入 MIT 项目（会导致整体须 GPL 发布） | 独立进程调用需谨慎评估 |
| **AGPL-3.0** | 网络强 copyleft | ✅ | ❌ 不可（本项目 MIT），网络服务场景也触发 | 同上 |
| **PolyForm Noncommercial 1.0.0** | 源码公开但禁止商业使用 | ✅（只读功能说明） | ❌ 不可（尤其商业用途）；只能当竞品阅读了解 | 个人/非商业才可使用 |
| **WTFPL** | 极宽松但无担保 | ✅ | ✅/⚠️ 可用但注意无专利保障 | 无 |
| **无 LICENSE / 未声明** | 默认保留所有权利 | ⚠️ 只看公开描述 | ❌ 不得复制代码、资源、文档 | 必须先联系作者授权 |

**本报告涉及项目的许可证速查（需复核）**：

- **MIT（可参考、复用时保留声明）**：Word-Formatter-Pro、docformat-gui（仓库声明 MIT，第三方聚合站有不一致标注，务必以仓库 LICENSE 为准）、小恐龙 gw（**注意：仅 2026-10-21 开源之后的代码为 MIT**，此前闭源分发的二进制/源码授权不明，不要复用旧版）、Gov Doc Formatter、document-format-skills、gbt9704-format、chinese-formal-document-format、official-document-template。
- **PolyForm Noncommercial（不可复用，仅可了解）**：gongwen-skill（当前版本；作者说明 v2.40.1 及更早版本为 MIT，但如无特别需要建议整体回避）。
- **许可证未确认（**不可复用，需先自查仓库 LICENSE）**：Gov-Doc（Gitee 标 WTFPL、GitHub 版未确认）、dyz-gongwen-skills。
- **其他相关依赖**：python-docx（MIT ✅）、Pandoc（GPL ❌ 不可内嵌代码）、LibreOffice（MPL-2.0 ⚠️ 仅可独立调用）。

## 5. 风险提示与建议

### 5.1 名称风险：已有同名开源项目

GitHub 上存在 **`cwyalpha/Word-Formatter-Pro`**（MIT，~1013★，2025 年创建，活跃）。本项目英文名同为 "Word Formatter Pro"，容易造成：

- 用户混淆、搜索混淆；
- 若对外发布（Release、PyPI、域名、商标），可能被认定为同名/近似名称，存在商标与权益争议。

**建议**：评估重命名（例如改一个带独特前缀/后缀的名，或使用中文名"公文智能排版"作为主品牌），至少在 README 与发布页明确声明"与本项目无关联的独立项目"；**不要**使用对方仓库的 logo、截图、文案。

### 5.2 代码与素材合规红线

1. **只借鉴产品思路与功能概念，不复制代码**：任何来自同类项目的源码片段、注释、资源（图标/字体/截图/提示文案）均需独立重写或授权；
2. **字体版权**：同类项目普遍提示不随包分发方正小标宋、仿宋_GB2312 等商业字体（已有先例与共识）；本项目继续"只做缺失检测与回退提示、不捆绑字体"；
3. **保留第三方声明**：本项目依赖 python-docx（MIT）、PySide6（LGPL-3.0，Qt for Python 有商业/开源双授权）等，发行包应附 `THIRD-PARTY-NOTICES` / 对应许可证文本；PySide6 属 LGPL，需以动态链接方式使用（本项目通过 PyInstaller 打包时应注意遵循其许可要求）；
4. **不使用他人商标与作者名义背书**：不在宣传材料中写"基于 X 项目"除非已确认其许可允许且如实说明；
5. **版本时间差**：项目若中途改协议（如 gongwen-skill 从 MIT 改成 PolyForm NC），**旧版本仍按旧协议**，但新增代码与新版本只能按新协议使用，不要误用。

### 5.3 建议的独立实现方向（无版权风险）

- 自行编写"格式诊断"：遍历段落/表格，列出与当前配置不符的检查项，输出可读报告 + 一键修复（思路来自同类产品，代码完全自研）；
- 自研"修订标记"输出：利用 python-docx / OOXML 生成 `<w:ins>`/`<w:del>`（如要做，需自行实现，勿参考 GPL/NC 代码）;
- 继续强化本项目差异化：14 套主题外观、可收起导航、模板管理、跨平台安装包与自动更新、配置模板迁移。

## 6. 参考来源

- KaguraNanaga/docformat-gui — https://github.com/KaguraNanaga/docformat-gui（MIT，README 声明）
- cwyalpha/Word-Formatter-Pro — https://github.com/cwyalpha/Word-Formatter-Pro（MIT；Gitee 镜像 README 附 License 全文）
- xkonglong/gw（小恐龙公文排版助手）— https://github.com/xkonglong/gw（MIT，自 2026-10-21）
- BrucejiY/gov-doc-formatter — https://github.com/BrucejiY/gov-doc-formatter（MIT）
- Joshua9689/gov-doc — https://github.com/Joshua9689/gov-doc（许可证需自查）
- shuzhao1133/gbt9704-format — https://github.com/shuzhao1133/gbt9704-format（MIT）
- KaguraNanaga/document-format-skills — https://github.com/KaguraNanaga/document-format-skills（MIT）
- linhut/gongwen-skill — https://github.com/linhut/gongwen-skill（PolyForm Noncommercial 1.0.0）
- ianlinkstudy/chinese-formal-document-format — https://github.com/ianlinkstudy/chinese-formal-document-format（MIT）
- Ann-L1/official-document-template — https://github.com/Ann-L1/official-document-template（MIT）
- storytold/wordcraft — https://github.com/storytold/wordcraft（Apache-2.0）
- duyunzhoudyz/dyz-gongwen-skills — https://github.com/duyunzhoudyz/dyz-gongwen-skills（许可证未确认）

> 说明：星标、更新时间等为网页快照数据（2026-12 底—2027-01 初），仅供参考。**引用或借鉴任何项目前，请先核对仓库根目录 LICENSE 与 NOTICE 文件原文**。
