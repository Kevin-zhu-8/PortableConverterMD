# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 项目概述

PortableConverterMD 是 Windows 桌面工具，把 Office 文档、PDF、图片、网页等批量转为 Markdown。扫描件走 Windows 内置 OCR（`Windows.Media.Ocr`），Tesseract 仅作可选回退。技术栈：Python 3.11+ / PySide6 / PyInstaller + Inno Setup。运行要求 Windows 10 1809+。

## 常用命令

所有命令都使用项目自带 venv，避免全局环境的杂包被 PyInstaller 扫进去。

```bash
# 安装依赖
.venv/Scripts/python.exe -m pip install -r requirements.txt

# 源码运行
.venv/Scripts/python.exe main.py

# 命令行/右键模式（传入文件路径即 headless 转换）
.venv/Scripts/python.exe main.py "C:\path\to\file.pdf" "a.docx"

# 全部测试
.venv/Scripts/python.exe -m pytest -q

# 单个测试文件 / 单个用例
.venv/Scripts/python.exe -m pytest test_converter.py -q
.venv/Scripts/python.exe -m pytest test_converter.py::test_csv_becomes_table -q

# 绿色免安装版（onedir）
.venv/Scripts/python.exe -m PyInstaller --noconfirm portable_converter_md.spec

# 安装包：用 Inno Setup 打开 setup.iss 编译，产物在 installer/
```

测试没有配置 lint/format 工具（无 pyproject.toml / ruff / black 配置）。

## 架构

调用链（自外向内）：

```
main.py          入口：判定 GUI / 命令行(右键)
  └─ ui.py       MainWindow：自绘文件行、自适应拖放区、完成弹窗、系统托盘
       └─ worker.py   ConvertWorker(QThread)：后台批量转换，信号带列表行号
            └─ converter.py   门面：应用路径、日志、convert_file()
                 ├─ engine.py 格式引擎：扩展名分发 + 每格式懒加载
                 └─ ocr.py    OCR 后端：Windows OCR（主）/ Tesseract（可选回退）
```

关键设计：

- **engine.py 不依赖 PySide6**，可被 GUI / CLI / 测试直接复用。新增格式只需在 `_HANDLERS` 注册 handler；handler 内部 import 第三方库，保证只用到的格式才付导入成本。
- **PDF 策略**：逐页取文本层，字符数 ≥ `PDF_TEXT_MIN` 直接使用；仅对无文本页渲染（scale=2.0）后 OCR，按块并行、限制内存。
- **OCR**：`Windows.Media.Ocr` 的 `OcrEngine` 实例不能并发调用，`ocr.py` 用 `threading.local` 每线程一份。Windows OCR 会在汉字间插空格，`clean_text()` 负责 CJK 去空格。
- **输出安全**：先转换成功再原子落盘（写 `.part` 后 `os.replace`），失败不留 0 字节文件；`unique_path()` 保证同名输出加 `(2)(3)…` 不覆盖。
- **输出位置**：`settings.output_dir_for()` 计算，优先级为 `output/custom_dir` > `output/mode`（`same_dir` / `subfolder`，默认 `output` 子文件夹）。
- **设置**：统一走 QSettings（`HKCU\Software\PortableConverterMD\PortableConverterMD`），GUI 与命令行共用。

## 必须遵守的约束

- **新增/删除支持格式时同步三处**：`engine._HANDLERS`、`setup.iss` 的右键菜单注册（每个扩展名 3 个注册表项，`SystemFileAssociations\<.ext>\shell\{#VerbKey}`）、必要时的 `requirements.txt` 与 `portable_converter_md.spec`（`hiddenimports` / `excludes`）。`test_settings.py` 会断言 setup.iss 覆盖 `engine.SUPPORTED_EXT` 的每个扩展名。
- **打包必须在项目 venv 内进行**；spec 使用白名单 + 激进 `excludes` + Qt 二进制裁剪（只保留 QWidgets 所需）。
- **冻结路径**：`get_app_dir()` 在 frozen 模式下返回 `sys._MEIPASS`（onedir 的数据在 `_internal/`），不要用 `os.path.dirname(sys.executable)`。
- **日志必须写用户可写目录**：`%LOCALAPPDATA%\PortableConverterMD\logs`。写入安装目录会导致后台线程静默死亡。
- **测试导入顺序**：`conftest.py` 必须先加载 Qt 再加载 winrt（顺序反了会触发 access violation），并强制 `QT_QPA_PLATFORM=offscreen`、把 QSettings 隔离到临时 INI。
- **无 OCR 后端的机器**：`test_ocr.py` 的集成用例会自动跳过，不代表功能损坏。
- **字体字重**：中文界面不要使用 > 500 的字重（中文族只有 Regular/Bold，600 会粘连笔画）；层级用字号与颜色表达。
- **版本号**写在 `setup.iss` 的 `AppVersion`，变更记录写入 CHANGELOG.md（版本约定：主版本=架构/打包重做，次版本=功能与界面更新）。

## 设计文档与历史

- `docs/architecture-review-v2-2026-09-25.md`：v2 架构重做的取舍与实测数据（该目录被 .gitignore 忽略，但存在于工作区）。
- `.learnings/`：历史踩坑记录（PyInstaller、Qt、Windows OCR 等），排查打包/运行时问题时可参考。
- 旧版 `.doc/.xls/.ppt`、音频转写、markitdown 与内置 Tesseract 已在 v2 移除，不要重新引入。
