"""Leitura validada de ``02_mapa/mapa_paginas.json`` para as etapas seguintes."""

import json
from collections.abc import Mapping
from pathlib import Path

from adaptbook.page_map.models import (
    PAGE_MAP_SCHEMA_VERSION,
    MappedPage,
    MarkerType,
    PageBox,
    PageImage,
    PageMapDocument,
    PageMarker,
    PositionedWord,
    TextOrigin,
)


class PageMapReadError(ValueError):
    """Indica que o mapa não existe, está corrompido ou veio de outra versão.

    Exemplo: ``raise PageMapReadError("mapa ausente")``.
    """


def load_page_map(path: Path) -> PageMapDocument:
    """Lê o mapa e recusa versões antigas com uma orientação acionável.

    Exemplo: ``load_page_map(workspace.root / "02_mapa" / "mapa_paginas.json")``.
    """

    contents = _json_object(path)
    version = contents.get("versao_esquema")
    if version != PAGE_MAP_SCHEMA_VERSION:
        raise PageMapReadError(
            f"O mapa de páginas usa a versão {version!r}, anterior à auditoria; "
            "gere o mapa de novo antes de auditar."
        )
    try:
        pages = tuple(_page(page) for page in _items(contents, "paginas"))
        return PageMapDocument(_text(contents, "arquivo_origem"), pages)
    except (KeyError, TypeError, ValueError) as error:
        raise PageMapReadError(f"Mapa de páginas inválido em {path}: {error}") from error


def _json_object(path: Path) -> Mapping[str, object]:
    try:
        contents = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise PageMapReadError(f"Mapa de páginas não encontrado: {path}. Gere o mapa.") from error
    except (OSError, ValueError) as error:
        raise PageMapReadError(f"Mapa de páginas ilegível em {path}: {error}") from error
    if not isinstance(contents, dict):
        raise PageMapReadError(f"Mapa de páginas inválido em {path}: esperado objeto JSON.")
    return contents


def _page(raw: Mapping[str, object]) -> MappedPage:
    return MappedPage(
        int(_number(raw, "numero")),
        _number(raw, "largura"),
        _number(raw, "altura"),
        TextOrigin(_text(raw, "origem_texto")),
        tuple(_word(word) for word in _items(raw, "palavras")),
        tuple(_marker(marker) for marker in _items(raw, "marcacoes")),
        tuple(_image(image) for image in _items(raw, "imagens")),
    )


def _word(raw: Mapping[str, object]) -> PositionedWord:
    confidence = raw.get("confianca")
    if confidence is not None and not isinstance(confidence, int | float):
        raise TypeError(f"confianca inválida: {confidence!r}")
    box, bold = _box(raw), raw.get("negrito") is True
    return PositionedWord(_text(raw, "texto"), box.x0, box.y0, box.x1, box.y1, confidence, bold)


def _marker(raw: Mapping[str, object]) -> PageMarker:
    return PageMarker(MarkerType(_text(raw, "tipo")), _text(raw, "rotulo"), _box(_child(raw)))


def _image(raw: Mapping[str, object]) -> PageImage:
    return PageImage(_box(_child(raw)), _text(raw, "sha256"))


def _child(raw: Mapping[str, object]) -> Mapping[str, object]:
    value = raw["caixa"]
    if not isinstance(value, dict):
        raise TypeError(f"caixa inválida: {value!r}")
    return value


def _box(raw: Mapping[str, object]) -> PageBox:
    return PageBox(*(_number(raw, name) for name in ("x0", "y0", "x1", "y1")))


def _items(raw: Mapping[str, object], key: str) -> list[Mapping[str, object]]:
    value = raw[key]
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise TypeError(f"{key} precisa ser uma lista de objetos")
    return value


def _text(raw: Mapping[str, object], key: str) -> str:
    value = raw[key]
    if not isinstance(value, str):
        raise TypeError(f"{key} precisa ser texto, recebido {value!r}")
    return value


def _number(raw: Mapping[str, object], key: str) -> float:
    value = raw[key]
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(f"{key} precisa ser número, recebido {value!r}")
    return float(value)
