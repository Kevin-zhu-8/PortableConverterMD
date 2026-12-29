"""格式引擎：扩展名分发 + 每格式懒加载

相对旧实现（markitdown）的差别：
- 不做 ML 文件类型嗅探，按扩展名分发，去掉 magika/onnxruntime
- 每个格式的第三方库都在函数内部 import：用到哪个格式才付哪个格式的导入成本
- PDF 先取文本层，只对无文本页渲染 + OCR，并按块并行，内存可控
- 图片走 OCR（旧实现输出空文件）
- 输出同名不覆盖，自动加序号

引擎层不依赖 PySide6，可被 GUI / CLI / 测试直接复用。
"""
from __future__ import annotations

import csv as _csv
import json as _json
import os
import threading
import zipfile
from collections.abc import Iterable
from pathlib import Path

import ocr

# ------------------------------------------------------------ 基础格式

PDF_TEXT_MIN = 100         # 判定“该页有文本层”的最小字符数（过低会让带页码的扫描页漏正文）
PDF_RENDER_SCALE = 3.0     # 扫描页渲染倍率（质量优先，A4 约 2376px 长边）
PDF_RENDER_SCALE_MIN = 0.5 # 超大页面（图纸）的下限，避免渲染出巨图
OCR_TARGET_LONG_EDGE = 3000  # 送入 OCR 的图像目标长边（像素）
OCR_MAX_LONG_EDGE = 4000     # 超过此长边才缩放，普通图片不重采样
MAX_WORKERS = max(1, min(4, os.cpu_count() or 2))  # 文件级并行度

OCR_QUALITY = "quality"
OCR_SPEED = "speed"

# 两套 OCR 参数，由调用方在转换前通过 set_ocr_profile() 选择
_OCR_PROFILES = {
    OCR_QUALITY: {"render_scale": PDF_RENDER_SCALE,
                  "target_long_edge": OCR_TARGET_LONG_EDGE,
                  "max_long_edge": OCR_MAX_LONG_EDGE},
    OCR_SPEED: {"render_scale": 2.0,
                "target_long_edge": 2000,
                "max_long_edge": 2600},
}
_active_profile = _OCR_PROFILES[OCR_QUALITY]


def set_ocr_profile(name: str) -> None:
    """选择 OCR 档位；未知值回退到质量优先。"""
    global _active_profile
    _active_profile = _OCR_PROFILES.get(name, _OCR_PROFILES[OCR_QUALITY])
ZIP_MAX_ENTRIES = 500
ZIP_MAX_ENTRY_BYTES = 50 * 1024 * 1024

# unique_path 检查与写入之间必须原子，否则并行转换同名文件会互相覆盖
_OUTPUT_LOCK = threading.Lock()


def _txt(path: str) -> str:
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


def _table_cell(value: object) -> str:
    """保持一个单元格占一列，单元格里的换行不拆成新行。"""
    text = "" if value is None else str(value)
    text = text.replace("\\", "\\\\").replace("|", "\\|")
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "<br>")


def _table_md(rows: Iterable[Iterable[object]]) -> str:
    """按最宽的行补齐列数，避免表头较短时末尾的数据被截掉。"""
    lines: list[tuple[str, int]] = []
    width = 0
    for row in rows:
        cells = [_table_cell(value) for value in row]
        if cells:
            lines.append(("| " + " | ".join(cells) + " |", len(cells)))
            width = max(width, len(cells))
    if not lines:
        return ""
    out = [line + "  |" * (width - size) for line, size in lines]
    out.insert(1, "|" + " --- |" * width)
    return "\n".join(out)


def _csv_md(path: str) -> str:
    delimiter = "\t" if Path(path).suffix.lower() == ".tsv" else ","
    with open(path, "r", encoding="utf-8-sig", errors="replace", newline="") as f:
        return _table_md(_csv.reader(f, delimiter=delimiter))


def _json_md(path: str) -> str:
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        data = _json.load(f)
    return "```json\n" + _json.dumps(data, ensure_ascii=False, indent=2) + "\n```"


def _xml_md(path: str) -> str:
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return "```xml\n" + f.read().strip() + "\n```"


def _html_md(path: str) -> str:
    import markdownify

    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return markdownify.markdownify(f.read(), heading_style="ATX").strip()


# ------------------------------------------------------------ Office

def _docx_md(path: str) -> str:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(path)
    parts: list[str] = []
    for child in doc.element.body.iterchildren():
        if child.tag.endswith("}p"):
            parts.append(Paragraph(child, doc).text)
        elif child.tag.endswith("}tbl"):
            table = Table(child, doc)
            parts.append(_table_md((c.text for c in row.cells) for row in table.rows))
    return "\n\n".join(parts).strip()


def _xlsx_md(path: str) -> str:
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        parts: list[str] = []
        for ws in wb.worksheets:
            parts.append(f"# {ws.title}")
            rows = ws.iter_rows(values_only=True)
            parts.append(_table_md(
                row for row in rows if any(c is not None and c != "" for c in row)
            ))
            parts.append("")
        return "\n".join(parts).strip()
    finally:
        wb.close()


def _pptx_md(path: str) -> str:
    from pptx import Presentation

    pr = Presentation(path)
    parts: list[str] = []
    for i, slide in enumerate(pr.slides, 1):
        parts.append(f"## Slide {i}")
        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False) and shape.text_frame.text.strip():
                parts.append(shape.text_frame.text)
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame.text.strip():
            parts.append(f"> 备注：{slide.notes_slide.notes_text_frame.text.strip()}")
    return "\n\n".join(parts).strip()


# ------------------------------------------------------------ PDF / 图片

def _scale_for_size(width_pt: float, height_pt: float) -> float:
    """按当前 OCR 档位与页面点尺寸算渲染倍率：超大页面自动缩小。"""
    longest = max(width_pt, height_pt) or 1.0
    profile = _active_profile
    return max(PDF_RENDER_SCALE_MIN, min(profile["render_scale"],
                                         profile["target_long_edge"] / longest))


def _fit_image(img):
    """超大图片先缩到当前档位的目标长边，避免识别过慢。"""
    from PIL import Image

    longest = max(img.size) or 1
    profile = _active_profile
    if longest <= profile["max_long_edge"]:
        return img
    r = profile["target_long_edge"] / longest
    return img.resize((max(1, int(img.width * r)), max(1, int(img.height * r))),
                      Image.Resampling.LANCZOS)


def _pdf_md(path: str) -> str:
    """文本层优先；只对无文本页渲染 + OCR。

    pdfium 的文档对象不能跨线程并发使用（实测多线程各开文档并发渲染会原生崩溃），
    所以渲染固定在当前线程；OCR 交给线程池，并让「渲染下一块」与「识别上一块」重叠。
    """
    from concurrent.futures import ThreadPoolExecutor

    import pypdfium2 as pdfium

    workers = MAX_WORKERS
    doc = pdfium.PdfDocument(path)
    try:
        texts: dict[int, str] = {}
        todo: list[int] = []
        for i in range(len(doc)):
            tp = doc[i].get_textpage()
            try:
                page_text = (tp.get_text_range() or "").strip()
            finally:
                tp.close()
            if len(page_text) >= PDF_TEXT_MIN:
                texts[i] = page_text
            else:
                todo.append(i)

        def _render(index: int):
            page = doc[index]
            w, h = page.get_size()
            return page.render(scale=_scale_for_size(w, h)).to_pil()

        chunk = max(1, workers)
        with ThreadPoolExecutor(max_workers=workers) as ocr_pool:
            pending: list[tuple[int, object]] = []
            for start in range(0, len(todo), chunk):
                images = {i: _render(i) for i in todo[start:start + chunk]}
                prev, pending = pending, [
                    (i, ocr_pool.submit(ocr.recognize, img)) for i, img in images.items()
                ]
                for i, fut in prev:          # 渲染当前块时，上一块正在 OCR
                    texts[i] = (fut.result() or "").strip()
            for i, fut in pending:
                texts[i] = (fut.result() or "").strip()

        if not any(texts.values()):
            raise RuntimeError("未能从该 PDF 中提取到文字（空白页、加密文档或图片无法识别）")
        return "\n\n---\n\n".join(texts[i] for i in sorted(texts) if texts[i])
    finally:
        doc.close()


def _image_md(path: str) -> str:
    from PIL import Image

    with Image.open(path) as img:
        return ocr.recognize(_fit_image(img))


def _zip_md(path: str) -> str:
    import tempfile

    parts: list[str] = []
    with zipfile.ZipFile(path) as z, tempfile.TemporaryDirectory() as td:
        root = os.path.realpath(td)
        entries = [i for i in z.infolist() if not i.is_dir()][:ZIP_MAX_ENTRIES]
        for info in entries:
            ext = Path(info.filename).suffix.lower()
            if ext not in _HANDLERS or info.file_size > ZIP_MAX_ENTRY_BYTES:
                continue
            target = os.path.realpath(os.path.join(td, info.filename))
            if not target.startswith(root):        # 防 zip slip
                continue
            try:
                z.extract(info, td)
                parts.append(f"## {info.filename}\n\n{_HANDLERS[ext](target)}")
            except Exception as e:                 # 单条目失败不影响整体
                parts.append(f"## {info.filename}\n\n> 转换失败：{type(e).__name__}: {e}")
    return "\n\n".join(parts).strip()


# ------------------------------------------------------------ 注册表

_HANDLERS = {
    ".txt": _txt, ".log": _txt, ".md": _txt, ".py": _txt, ".ini": _txt,
    ".yaml": _txt, ".yml": _txt, ".cfg": _txt, ".conf": _txt,
    ".csv": _csv_md, ".tsv": _csv_md,
    ".json": _json_md,
    ".xml": _xml_md, ".html": _html_md, ".htm": _html_md,
    ".docx": _docx_md, ".xlsx": _xlsx_md, ".pptx": _pptx_md,
    ".pdf": _pdf_md,
    ".png": _image_md, ".jpg": _image_md, ".jpeg": _image_md, ".bmp": _image_md,
    ".tif": _image_md, ".tiff": _image_md, ".webp": _image_md, ".gif": _image_md,
    ".zip": _zip_md,
}

_OCR_REQUIRED = {".pdf", ".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp", ".gif"}

SUPPORTED_EXT = tuple(sorted(_HANDLERS))


def supports(path: str) -> bool:
    return Path(path).suffix.lower() in _HANDLERS


def convert_to_text(file_path: str) -> str:
    """把文件转成 Markdown 文本（不落盘）。"""
    ext = Path(file_path).suffix.lower()
    handler = _HANDLERS.get(ext)
    if handler is None:
        raise RuntimeError(f"暂不支持的文件类型：{ext or '(无扩展名)'}")

    text = handler(str(file_path)) or ""
    if not text.strip() and ext in _OCR_REQUIRED:
        raise RuntimeError("未能识别出文字（可能是空白页、加密或纯图形内容）")
    return text


def unique_path(path: str) -> str:
    """同名输出不覆盖已有文件，自动加 (2)(3)…"""
    if not os.path.exists(path):
        return path
    stem, ext = os.path.splitext(path)
    i = 2
    while os.path.exists(f"{stem} ({i}){ext}"):
        i += 1
    return f"{stem} ({i}){ext}"


def convert_file(file_path: str, output_dir: str) -> str:
    """转换单个文件并写出 .md，返回输出路径。

    先转换、再原子落盘：转换失败不会留下 0 字节文件，
    也不会把同名旧结果截断成空文件。
    """
    file_path, output_dir = str(file_path), str(output_dir)
    os.makedirs(output_dir, exist_ok=True)

    text = convert_to_text(file_path)          # 失败在此抛出，磁盘上不产生任何文件

    with _OUTPUT_LOCK:                         # 并行转换时保证同名输出不互相覆盖
        out_path = unique_path(os.path.join(output_dir, f"{Path(file_path).stem}.md"))
        tmp_path = out_path + ".part"
        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp_path, out_path)
        except Exception:
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except OSError:
                pass
            raise
    return out_path
