# 更新日志

本文件记录 PortableConverterMD 的版本变更。版本号写在 [setup.iss](setup.iss) 的 `AppVersion`
（安装包文件名同步使用）；应用界面内暂不显示版本号。

版本号约定：`主版本.次版本` —— 主版本表示架构/打包层面的重做，次版本表示功能与界面更新。

---

## 未发布

### 修复

- TSV 按制表符分列，字段里的逗号原样保留。
- Word 和 Excel 表格补上 Markdown 表头分隔行。CSV、TSV 和这两种表格中的竖线、单元格内换行不再导致错列或断行。

## [2.2] — 2026-12-08

### 新增

- **OCR 模式设置**：设置面板新增「速度优先 / 质量优先」，默认质量优先。
  质量优先使用 3.0 倍渲染、3000 px 目标长边；速度优先回到 2.0 倍 / 2000 px。
  GUI、命令行与右键转换共用同一设置。

### 性能

- **文件级并行**：批量转换由逐个串行改为线程池并行（`MAX_WORKERS`，最多 4 个）。
  本机实测 12 个混合文件（含 4 张图片 OCR）总耗时 **0.63 s → 0.24 s**。
- **扫描件 PDF 流水线**：主线程渲染与线程池 OCR 双缓冲重叠（pdfium 不支持多线程并发渲染），
  6 页扫描件单本约 0.59 s（渲染 3.0 倍率，质量优先）。
- **OCR 跳过 PNG 编解码**：直接把 BGRA 像素交给 `SoftwareBitmap`；
  单张 1200×1700 图片实测与旧路径持平（OCR 本身占主导）。
- **PDF 渲染倍率自适应**：扫描页倍率提升到 3.0（A4 约 2376 px 长边），
  超大页面按长边 3000 px 自动降低倍率，避免渲染出巨图。
- **图片预缩放**：长边超过 4000 px 的图片先缩到 3000 px 再 OCR。
- **并行写盘保护**：`unique_path` 与写入原子化，并行转换同名文件不会互相覆盖。
- **OCR 并发上限**：文件并行与页并行叠加时，实际识别并发由 `MAX_OCR_CONCURRENCY` 封顶，
  避免每线程各建一个 `OcrEngine` 导致内存上涨。

### 修复

- **OCR 行顺序**：Windows OCR 不保证 `result.lines` 是阅读顺序，同一视觉行的片段会被整批排到后面。
  现在按 `bounding_rect` 的 y/x 坐标重排并合并同一行（实测一张 40 行长文：93 行错乱 → 52 行顺序正确）。
- **扫描页漏正文**：`PDF_TEXT_MIN` 40 → 100，避免只有页码/页眉的隐藏文本层被误判为「有文本层」而跳过 OCR。
- **完成弹窗样式**：改为与主界面一致的无边框 + DWM 圆角，去掉系统原生标题栏与边框，并手动居中到主窗口。

### 变更

- **应用图标**：更换为「格式汇聚」logo 的圆角卡片版，包含 16 / 24 / 32 / 48 / 64 / 128 / 256 px 多尺寸 ico。

---

## [2.1] — 2026-09-25

> 首个 v2 系列版本（规划中的 v2.0 未单独发布，架构重做与界面重做在同一天完成并合并为此版本）。
> 这是一次**架构 + 界面 + 打包**的整体重做，包含若干破坏性变更，升级前请阅读「破坏性变更」一节。
> 设计与测量依据见 [架构复核文档](docs/architecture-review-v2-2026-09-25.md)。

### 性能（本机实测，2026-09）

| 指标 | v1.0 | v2.1 |
|---|---|---|
| 安装体积 / 文件数 | 717.4 MB / 8884 | **87.3 MB / 156** |
| 首次转换的固定导入开销 | 8.10 s（冷）/ 1.81 s（温） | **≈ 0**（按格式懒加载） |
| txt → md（含启动） | 2.72 s | **0.40 s** |
| docx / xlsx / pptx | 2.62 / 2.81 / 2.58 s | **0.52 / 0.62 / 0.48 s** |
| 5 页文本 PDF | 2.74 s | **0.45 s** |
| 2 页扫描件 PDF（OCR） | 5.79 s | **0.86 s** |
| 图片 OCR | 2.55 s，且输出**空文件** | **0.69 s**，输出真实文字 |
| 批量 10 个文件（含 3 个 OCR、1 个 zip） | — | **1.61 s 总计** |
| 启动到窗口 | 1.43 s（冷）/ 0.62 s（温） | 1.07–1.20 s（自绘界面） |

> 启动时间说明：本机「空白窗口」地板值约 0.45 s（Qt + DWM 初始化），自绘界面树再占约 0.5 s，
> 打包解包约 0.25 s。这部分是为视觉质量付出的刻意取舍。

### 新增

- **设置面板**（标题栏左上角齿轮，下拉浮层，改动即时生效并持久化）
  - 输出位置：`与源文件同目录` / `源文件旁的 output 文件夹`（默认）/ 自定义目录
  - 开机启动（写 `HKCU\...\CurrentVersion\Run`，写入失败会回滚开关并提示）
  - 关闭窗口后继续运行（系统托盘常驻，托盘菜单：显示主窗口 / 设置 / 退出；后台完成转换时发系统通知）
  - 记录转换日志开关 + 「打开日志文件夹」
- **自绘标题栏**：设置按钮在最左、最小化/最大化/关闭在最右（同一水平线）；
  拖动/缩放交给系统（`startSystemMove`/`startSystemResize`），保留贴靠、双击最大化、八向缩放
- **深色主题**：跟随系统「应用模式」，含原生暗色标题栏
- **图片 OCR**：图片不再输出空文件，改用 Windows OCR 真正识别
- **拖入文件夹**：自动展开一层，只收支持的文件类型
- **列表交互**：`Delete` 移除选中行、空格切换勾选、失败行悬停显示错误原因
- **输出安全**：先转换成功再原子落盘（失败不留 0 字节文件、不截断旧结果）；同名输出自动加序号
- **多选右键转换**：一次调用转换多个文件
- **测试体系**：51 个用例（引擎全格式、OCR、设置、界面/线程集成、安装脚本一致性）

### 变更

- **转换引擎重写**：移除 MarkItDown，改为按扩展名分发 + 每格式懒加载的自研引擎
  （txt/csv/json/xml/html/docx/xlsx/pptx/pdf/图片/zip）
- **OCR 引擎更换**：Tesseract → **Windows 内置 OCR**（`Windows.Media.Ocr`）
  - 英文 A4 页 0.27 s、中文小图 0.03 s（Tesseract 对照：0.53 s / 0.99 s）
  - PDF 改为「文本层优先，只对无文本页 OCR」，且多页并行
  - Tesseract 保留为**可选回退**：把 `tesseract\` 放在 exe 同级即可（用 subprocess 调用）
- **默认输出目录**：`md_output` → `output`（可在设置里改为与源文件同目录）
- **日志位置**：安装目录 → `%LOCALAPPDATA%\PortableConverterMD\logs`
  （旧位置在 Program Files 下普通用户无写权限，会导致后台线程静默失败、界面卡死）
- **界面重做**：自绘文件行（复选框/状态字形/等宽数字列/发丝分隔线）、空态大投放区与
  有文件时收成 44px 细条的自适应布局、进度条缓动、完成弹窗 160 ms 淡入
- **窗口边框**：不使用系统扩展边框、不画 QSS 边框、并用 `DWMWA_BORDER_COLOR=NONE`
  关闭 Win11 自带边框，窗口四周无任何线条
- **文字层级**：不再使用 > 500 的字重（中文族只有 Regular/Bold 两档，600 会变粗体并粘连笔画），
  层级改由字号与颜色表达；纯拉丁标题使用 `Segoe UI Variable Text Semibold` 真字面

### 修复

- 安装版在 `{autopf}` 下写日志失败导致后台线程静默死亡、按钮永久禁用
- 图片转换输出空文件
- 转换失败会留下 0 字节文件并覆盖同名旧结果
- 同名文件在列表中互相串状态（信号改为携带行号）
- 混合目录批量时输出位置与文档描述不符
- 扫描件 OCR 在「未内置 Tesseract」分支下的 `UnboundLocalError`
- 设置面板曾出现的三处边框问题（透明窗口 + `QGraphicsDropShadowEffect` 的黑色外圈、
  DWM 扩展边框、DWM 自带边框）
- 中文界面文字过粗、笔画粘连（字重映射问题）
- 转换完成信号在槽函数中释放 sender 导致其余监听收不到（界面「转换完但没反应」）
- 64 位安装与 `{autopf}` 路径、非管理员安装支持

### 移除

- **MarkItDown** 及其 40+ 传递依赖（magika / onnxruntime / pandas / numpy / azure /
  speech_recognition / boto3 / IPython / jedi / sqlalchemy / psycopg2 …）
  这些依赖中约 190 MB、7400 多个文件（jedi 类型存根、AWS SDK 等）永远不会被执行，
  并造成 8 s 级的首次转换延迟
- **音频转写**（依赖 ffmpeg，实际不可用）与 **Azure 云文档智能**（需要联网与密钥）
- 内置 Tesseract 运行时（216 MB + 因打包机制重复的 160 MB DLL）
- 旧版对所有文件都出现的 `*\shell` 通配右键项

### 打包与安装

- 新增 `requirements.txt` 白名单依赖；构建必须在项目自带 venv 内进行
- `portable_converter_md.spec` 重写：白名单 + 激进 `excludes`、Qt 二进制裁剪
  （去掉 opengl32sw/QML 栈/QtPdf/QtNetwork 等约 39 MB）、`upx=False`、
  `winrt` 命名空间包显式收集、`PIL._avif` 与 `ssl` 排除
- `setup.iss` 重写
  - 右键菜单**按文件类型注册**（`SystemFileAssociations\<.ext>`，28 个扩展名），
    不支持的类型不会出现该项；`MultiSelectModel=Player` 支持多选
  - `HKA` 根键 + `PrivilegesRequiredOverridesAllowed=dialog`：非管理员可安装到用户目录
  - `ChangesAssociations=yes` 安装后立即刷新外壳关联；`MinVersion=10.0.17763`（Windows OCR 要求）
  - `[Code]` 清理 v1 遗留的通配右键项；`lzma2/max`；附带 README/LICENSE/NOTICE
- 扩展名列表与 `engine.SUPPORTED_EXT` 的一致性由测试守护

### 破坏性变更

1. **默认输出目录改名**：`md_output` → `output`（老目录不会被自动迁移；可在设置中改为「与源文件同目录」）
2. **支持格式收敛**：不再支持音频文件；`.doc/.xls/.ppt`（97-2003 二进制格式）不在支持范围
3. **右键菜单范围收窄**：只在支持的文件类型上出现（旧版对所有文件都出现）
4. **日志位置变更**：从安装目录迁到 `%LOCALAPPDATA%\PortableConverterMD\logs`
5. **系统要求**：Windows 10 1809 及以上（Windows OCR 依赖 `Windows.Media.Ocr`）

### 已知问题 / 待办

- **安装包未重新编译**：本机未安装 Inno Setup，`installer/PortableConverterMD-Setup.exe`
  仍是 v1.0 的 226.9 MB 包；按体积比例预计新包约 40 MB。请在装有 Inno Setup 的机器上编译
  [setup.iss](setup.iss)
- Tesseract 回退路径未在**冻结版**做端到端验证（源码模式可用）
- 应用界面内不显示版本号（仅安装包文件名体现）
- 启动约 1.1 s，其中约 0.5 s 为自绘界面的首帧成本；如需更快可精简控件回到约 0.7 s

---

## [1.0] — 2026-07-03

首个对外发布版本：基于 Microsoft MarkItDown 的 Windows 桌面转换工具。

- PySide6 界面：拖拽/选择文件、勾选列表、进度条、完成弹窗、自定义输出目录
- 支持 MarkItDown 全部格式（Office / PDF / 图片 / HTML / CSV / JSON / XML / 音频 / ZIP）
- 扫描件 PDF 通过内置 Tesseract 做 OCR 回退（中英双语）；Tesseract 运行时随包分发
- 右键菜单「转换为 Markdown」与命令行（headless）模式
- PyInstaller onedir 打包 + Inno Setup 安装包（717.4 MB / 8884 文件，安装包 226.9 MB）
- 期间修复：magika 模型未打包导致打包版无法转换、`sys._MEIPASS` 目录判断、
  Tesseract 目录未递归打包、任务栏图标需 .ico 且 AppUserModelID 需在 QApplication 之前设置、
  Inno Setup 资源路径需带 `_internal\` 前缀

## [0.1] — 2026-06-23

项目骨架：`requirements.txt`、PyInstaller spec、核心转换模块与单元测试、基础 GUI、
后台转换线程（`QThread`）、拖拽区与文件列表。
