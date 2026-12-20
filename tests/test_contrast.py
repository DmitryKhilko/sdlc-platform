"""Тесты гейта контраста. Без внешних файлов — все данные внутри."""

from pathlib import Path

from sdlc_platform.gates.contrast import contrast, load_tokens, luminance


def test_luminance_black_is_zero():
    assert luminance("#000000") == 0.0


def test_luminance_white_is_one():
    assert luminance("#ffffff") == 1.0


def test_contrast_black_white_is_21():
    assert round(contrast("#000000", "#ffffff"), 1) == 21.0


def test_contrast_symmetric():
    assert contrast("#2146e6", "#ffffff") == contrast("#ffffff", "#2146e6")


def test_load_tokens_dtcg(tmp_path: Path):
    """DTCG-формат: $value внутри вложенных словарей."""
    p = tmp_path / "tokens.json"
    p.write_text(
        '{"color": {"text": {"$type": "color", "$value": "#212529"},'
        ' "bg": {"$type": "color", "$value": "#ffffff"}}}',
        encoding="utf-8",
    )
    tokens = load_tokens(p)
    assert tokens["color.text"] == "#212529"
    assert tokens["color.bg"] == "#ffffff"


def test_load_tokens_asor(tmp_path: Path):
    """Формат АСОР ГИПН: список {name, value} + ссылки {name}."""
    p = tmp_path / "tokens.json"
    p.write_text(
        '{"color": {"tokens": ['
        '{"name": "white", "value": "#ffffff"},'
        '{"name": "bg-surface", "value": "{white}"}]}}',
        encoding="utf-8",
    )
    tokens = load_tokens(p)
    assert tokens["white"] == "#ffffff"
    assert tokens["bg-surface"] == "#ffffff"  # ссылка раскрыта
    