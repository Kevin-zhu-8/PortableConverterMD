"""OCR 模块测试：文本清理 + Windows OCR 集成（无可用后端时自动跳过）"""
import os

import pytest

import ocr


# ------------------------------------------------------------ 纯函数

def test_clean_text_removes_spaces_between_cjk():
    """Windows OCR 会在汉字间插空格，必须还原（实测 "扫 描 件" -> "扫描件"）。"""
    assert ocr.clean_text("扫 描 件 中 文 识 别") == "扫描件中文识别"


def test_clean_text_keeps_latin_spacing_and_lines():
    raw = "Page 1 line 1: hello world\r\n\r\nPage 2 line 1: hello"
    out = ocr.clean_text(raw)
    assert out.splitlines()[0] == "Page 1 line 1: hello world"
    assert "Page 2 line 1: hello" in out
    assert "\r" not in out


def test_clean_text_collapses_repeated_spaces_and_blank_lines():
    assert ocr.clean_text("a    b\n\n\n   \nc") == "a b\nc"


def test_backend_label_is_readable():
    label = ocr.backend_label()
    assert label in ("不可用",) or "OCR" in label or "Tesseract" in label


# ------------------------------------------------------------ 行排序

def _line(text, y, x, h=30):
    from types import SimpleNamespace

    rect = SimpleNamespace(x=x, y=y, width=10, height=h)
    return SimpleNamespace(text=text, words=[SimpleNamespace(bounding_rect=rect)])


def test_lines_to_text_restores_reading_order():
    """Windows OCR 不保证 lines 是阅读顺序，必须按坐标重排。"""
    lines = [_line("第三段", 60, 0), _line("第一段", 0, 0), _line("第二段", 30, 0)]
    assert ocr._lines_to_text(lines) == "第一段\n第二段\n第三段"


def test_lines_to_text_merges_split_visual_line():
    """同一视觉行被拆成两段时，应按 x 顺序合并为一行。"""
    lines = [_line("第 1 行", 0, 80), _line("正文一", 1, 166),
             _line("第 2 行", 30, 80), _line("正文二", 31, 166)]
    assert ocr._lines_to_text(lines) == "第 1 行 正文一\n第 2 行 正文二"


def test_lines_to_text_handles_empty():
    assert ocr._lines_to_text([]) == ""


# ------------------------------------------------------------ 集成（需要系统 OCR）

needs_ocr = pytest.mark.skipif(ocr.backend() == "", reason="本机没有可用的 OCR 后端")


@needs_ocr
def test_ocr_reads_english_text(tmp_path):
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (900, 200), "white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 36)
    draw.text((30, 60), "Hello OCR engine 12345", fill="black", font=font)
    path = tmp_path / "en.png"
    img.save(path)

    text = ocr.recognize(Image.open(path))
    assert "Hello" in text and "12345" in text


@needs_ocr
def test_ocr_reads_chinese_without_inner_spaces(tmp_path):
    from PIL import Image, ImageDraw, ImageFont

    if not os.path.exists(r"C:\Windows\Fonts\msyh.ttc"):
        pytest.skip("缺少中文字体")
    img = Image.new("RGB", (1000, 200), "white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 40)
    draw.text((30, 60), "扫描件中文识别测试", fill="black", font=font)
    path = tmp_path / "cn.png"
    img.save(path)

    text = ocr.recognize(Image.open(path))
    assert "扫描件中文识别测试" in text          # 中间不应有空格
