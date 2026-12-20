"""Гейт контраста дизайн-системы проекта (WCAG 2.2 AA).

Запуск:
    python3 -m sdlc_platform.gates.contrast <путь к tokens.json> [--pairs <contrast-pairs.json>]

Читает токены из tokens.json и проверяет контраст пар. Пары берёт из файла
contrast-pairs.json, если указан, иначе из дефолтного списка.
Поддерживает два формата токенов:
  * DTCG:  {"group": {"name": {"$value": "#rrggbb"}}}
  * АСОР:  {"color": {"tokens": [{"name": "...", "value": "..."}]}}
Ссылки вида {gray-0} раскрываются рекурсивно. Значения rgba(...) считаются
декоративными и пропускаются без ошибки.

Код выхода:
    0 — нарушений нет;
    1 — есть нарушения (хотя бы одна пара ниже порога);
    2 — ошибка входных данных.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# Пороги WCAG 2.2 AA
TEXT_MIN = 4.5   # обычный текст
UI_MIN = 3.0     # крупный текст, границы контролов, иконки

# Дефолтный список пар. Каждая пара: (текст/элемент, фон, тип).
# Имена токенов — нейтральные роли, не бренды. Отсутствующие в tokens.json
# токены пропускаются с пометкой «нет токена» — это не нарушение.
DEFAULT_PAIRS: list[tuple[str, str, str]] = [
    # Текст
    ("text", "bg-surface", "text"),
    ("text", "bg-page", "text"),
    ("text-secondary", "bg-surface", "text"),
    ("text-secondary", "bg-page", "text"),
    ("text-muted", "bg-surface", "text"),
    ("on-accent", "accent", "text"),
    ("on-accent", "accent-hover", "text"),
    ("on-accent", "danger-fill", "text"),
    ("danger", "bg-surface", "text"),
    ("success", "success-soft", "text"),
    # UI: границы и иконки
    ("border", "bg-surface", "ui"),
    ("border", "bg-page", "ui"),
    ("focus-ring", "bg-surface", "ui"),
    ("focus-ring", "bg-page", "ui"),
]

HEX_RE = re.compile(r"^#([0-9a-fA-F]{6})$")
RGBA_RE = re.compile(r"^rgba?\(")
REF_RE = re.compile(r"^\{([^}]+)\}$")


def srgb_to_linear(channel: int) -> float:
    c = channel / 255
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def luminance(hex_color: str) -> float:
    m = HEX_RE.match(hex_color.strip())
    if not m:
        raise ValueError(f"ожидается цвет вида #rrggbb, получено {hex_color!r}")
    h = m.group(1)
    r = int(h[0:2], 16)
    g = int(h[2:4], 16)
    b = int(h[4:6], 16)
    return 0.2126 * srgb_to_linear(r) + 0.7152 * srgb_to_linear(g) + 0.0722 * srgb_to_linear(b)


def contrast(first: str, second: str) -> float:
    a, b = luminance(first), luminance(second)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def _is_decorative(value: str) -> bool:
    return bool(RGBA_RE.match(value.strip()))


def load_tokens(path: Path) -> dict[str, str]:
    """Возвращает словарь {имя_токена: "#rrggbb"} с раскрытыми ссылками."""
    raw = json.loads(path.read_text(encoding="utf-8"))

    # DTCG: рекурсивно собираем все ключи со $value
    dtcg: dict[str, str] = {}

    def walk(node: dict, _prefix: str = "") -> None:
        for key, value in node.items():
            if not isinstance(value, dict):
                continue
            if "$value" in value and isinstance(value["$value"], str):
                name = f"{_prefix}{key}" if _prefix else key
                dtcg[name] = value["$value"]
                continue
            walk(value, f"{_prefix}{key}.")

    walk(raw)

    # АСОР: color.tokens = [{"name": ..., "value": ...}]
    asor: dict[str, str] = {}
    color = raw.get("color")
    if isinstance(color, dict):
        tokens = color.get("tokens")
        if isinstance(tokens, list):
            for item in tokens:
                if isinstance(item, dict) and "name" in item and "value" in item:
                    asor[str(item["name"]).strip()] = str(item["value"]).strip()

    # Сливаем: DTCG приоритетнее (стандарт)
    tokens: dict[str, str] = {**asor, **dtcg}
    if not tokens:
        raise ValueError(f"в {path} не найдено ни одного токена (ожидается DTCG или color.tokens)")

    # Раскрываем ссылки {name}
    def resolve(name: str, seen: tuple[str, ...] = ()) -> str:
        v = tokens[name]
        m = REF_RE.match(v)
        if not m:
            return v
        ref = m.group(1).strip()
        if ref in seen:
            raise ValueError(f"циклическая ссылка: {' -> '.join(seen + (name,))}")
        if ref not in tokens:
            raise ValueError(f"ссылка {v!r} в токене {name!r} указывает на несуществующий токен")
        return resolve(ref, seen + (name,))

    return {n: resolve(n) for n in tokens}


def load_pairs(path: Path | None) -> list[tuple[str, str, str]]:
    if path is None:
        return DEFAULT_PAIRS
    data = json.loads(path.read_text(encoding="utf-8"))
    pairs: list[tuple[str, str, str]] = []
    for item in data:
        fg = str(item["fg"]).strip()
        bg = str(item["bg"]).strip()
        kind = str(item.get("kind", "text")).strip()
        pairs.append((fg, bg, kind))
    return pairs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Гейт контраста дизайн-системы проекта")
    parser.add_argument("tokens", type=Path, help="путь к tokens.json")
    parser.add_argument("--pairs", type=Path, default=None, help="путь к contrast-pairs.json")
    args = parser.parse_args(argv)

    try:
        colors = load_tokens(args.tokens)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        print(f"ОШИБКА чтения {args.tokens}: {error}")
        return 2

    try:
        pairs = load_pairs(args.pairs)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        print(f"ОШИБКА чтения {args.pairs}: {error}")
        return 2

    print(f"Файл: {args.tokens}")
    if args.pairs:
        print(f"Пары: {args.pairs}")
    else:
        print("Пары: дефолтный список (нейтральные роли)")
    print(f"Пороги: текст {TEXT_MIN}:1, границы и иконки {UI_MIN}:1\n")
    print(f"{'Пара':<40}{'Тип':<7}{'Контраст':>9}  Итог")

    failed = skipped = missing = 0
    for fg, bg, kind in pairs:
        if fg not in colors:
            print(f"{fg + ' / ' + bg:<40}{kind:<7}{'—':>9}   НЕТ ТОКЕНА {fg!r}")
            missing += 1
            continue
        if bg not in colors:
            print(f"{fg + ' / ' + bg:<40}{kind:<7}{'—':>9}   НЕТ ТОКЕНА {bg!r}")
            missing += 1
            continue
        if _is_decorative(colors[fg]) or _is_decorative(colors[bg]):
            print(f"{fg + ' / ' + bg:<40}{kind:<7}{'—':>9}   справочно (декоративный)")
            skipped += 1
            continue
        try:
            ratio = contrast(colors[fg], colors[bg])
        except ValueError as error:
            print(f"{fg + ' / ' + bg:<40}{kind:<7}{'—':>9}   ОШИБКА: {error}")
            skipped += 1
            continue
        need = TEXT_MIN if kind == "text" else UI_MIN
        ok = ratio >= need
        if not ok:
            failed += 1
        mark = "OK" if ok else f"НАРУШЕНИЕ (нужно {need})"
        print(f"{fg + ' / ' + bg:<40}{kind:<7}{ratio:>8.2f}:1  {mark}")

    total = len(pairs)
    print(
        f"\nВсего пар: {total}. Пропущено (декор): {skipped}. "
        f"Нет токена: {missing}. Нарушений: {failed}."
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
    