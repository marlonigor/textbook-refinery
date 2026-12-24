"""Palpite de idioma por palavras funcionais, só para conferir o texto-base.

Cobre os idiomas do MVP. Para outro idioma, ou texto curto, devolve ``None``
e a conferência fica de fora: o validador nunca reprova por falta de dados.
"""

import re
import unicodedata

_STOPWORDS: dict[str, frozenset[str]] = {
    "de": frozenset("der die das und ist nicht ich du wir sie ein eine mit auf zu den von".split()),
    "en": frozenset("the and is are not you we they with this that of to in it".split()),
    "es": frozenset("el la los las y es no yo tu nosotros con que de en un una por para".split()),
    "fr": frozenset("le la les et est ne pas je tu nous vous avec que de en un une pour".split()),
    "it": frozenset("il lo la gli le e non io tu noi con che di in un una per sono".split()),
    "pt": frozenset("o a os as e nao eu voce nos com que de em um uma para".split()),
}
_NAMES = {
    "de": "alemão",
    "en": "inglês",
    "es": "espanhol",
    "fr": "francês",
    "it": "italiano",
    "pt": "português",
}
MIN_WORDS = 15
# Menos que isso de palavras funcionais não é sinal claro de idioma nenhum.
MIN_HITS = 3
# "A:" e "E:" marcam quem fala no diálogo; não são o artigo "a" nem o "e" do português.
_SPEAKER = re.compile(r"(?<!\w)\w{1,2}\s*[:.)]")
# Diferença mínima para reprovar: poucas palavras a mais são coincidência entre línguas vizinhas.
_CLEAR_LEAD = 4
_WORD = re.compile(r"[^\W\d_]+")


def guess_language(text: str) -> str | None:
    """Idioma com mais palavras funcionais no texto, ou ``None`` sem sinal claro.

    Exemplo: ``guess_language("Je ne sais pas où est la gare et je cherche le train.")``.
    """

    words = _words(text)
    if len(words) < MIN_WORDS:
        return None
    scores = {
        language: sum(word in stops for word in words) for language, stops in _STOPWORDS.items()
    }
    best = max(scores, key=scores.__getitem__)
    return best if scores[best] >= MIN_HITS else None


def language_mismatch(text: str, expected: str) -> str | None:
    """Idioma encontrado quando ele claramente não é o esperado; senão ``None``.

    Só reprova quando o esperado marca menos da metade do vencedor e fica bem atrás dele.

    Exemplo: ``language_mismatch(folha.base_text, "fr")``.
    """

    if expected not in _STOPWORDS:
        return None
    found = guess_language(text)
    if found is None or found == expected:
        return None
    words = _words(text)
    expected_score = sum(word in _STOPWORDS[expected] for word in words)
    found_score = sum(word in _STOPWORDS[found] for word in words)
    clear = expected_score * 2 < found_score and found_score - expected_score >= _CLEAR_LEAD
    return found if clear else None


def language_name(code: str) -> str:
    """Nome em português do idioma, para o pedido não depender só da sigla.

    Exemplo: ``language_name("es") == "espanhol"``.
    """

    return _NAMES.get(code, code)


def _words(text: str) -> list[str]:
    return [_plain(word) for word in _WORD.findall(_SPEAKER.sub(" ", text))]


def _plain(word: str) -> str:
    decomposed = unicodedata.normalize("NFKD", word.casefold())
    return "".join(character for character in decomposed if unicodedata.category(character) != "Mn")
