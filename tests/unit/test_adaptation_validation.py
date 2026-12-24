"""Validador pedagógico da folha adaptada."""

from typing import Any

import pytest
from adaptation_fixtures import page, words_line

from adaptbook.adaptation.language import guess_language, language_mismatch
from adaptbook.adaptation.models import AdaptedSheet, TextSource
from adaptbook.adaptation.request import AdaptationRequest, BookExcerpt
from adaptbook.adaptation.validation import figure_warning, final_text_source, validate_sheet
from adaptbook.audit.models import BoundingBox, DependencyKind
from adaptbook.page_map.models import MappedPage, PageBox, PageImage
from adaptbook.vocabulary import TermCategory, load_vocabulary

_FRENCH = (
    "Marie est à la gare et elle cherche le train pour Lyon. Le guichetier dit que le train "
    "part à dix heures et que le billet coûte vingt euros. Marie ne veut pas attendre."
)


def _sheet(**overrides: Any) -> AdaptedSheet:
    data: dict[str, Any] = {
        "titulo": "Exercice 3 : à la gare",
        "instrucoes": "Lisez le dialogue et répondez aux questions.",
        "texto_base": _FRENCH,
        "itens": [{"numero": 1, "enunciado": "Où va Marie ?"}],
        "gabarito": [{"item": 1, "resposta": "À Lyon."}],
        "mudanca_habilidade": {"de": "audicao", "para": "leitura"},
    }
    data.update(overrides)
    return AdaptedSheet.model_validate(data)


def _request(
    source: TextSource = TextSource.CREATED,
    dependencies: tuple[DependencyKind, ...] = (DependencyKind.AUDIO,),
    transcript: str | None = None,
) -> AdaptationRequest:
    excerpts = [BookExcerpt(12, "atividade", "Écoutez et répondez.")]
    if transcript is not None:
        excerpts.append(BookExcerpt(140, "transcricao", transcript))
    return AdaptationRequest(
        activity_id="p012-a01",
        page=12,
        label="Exercice 3",
        target_language="fr",
        level="A1",
        instruction_language="igual_ao_livro",
        dependencies=dependencies,
        text_source=source,
        excerpts=tuple(excerpts),
    )


def test_good_sheet_passes() -> None:
    """Folha em francês, sem recurso externo e com mudança de habilidade passa."""

    result = validate_sheet(_sheet(), _request())

    assert result.passed
    assert result.warnings == ()


@pytest.mark.parametrize(
    ("overrides", "problem"),
    [
        ({"instrucoes": "Écoutez le dialogue et répondez."}, "instrucoes: 'ecoutez'"),
        ({"titulo": "Piste 12"}, "titulo: 'piste'"),
        ({"instrucoes": "Faites l'exercice H5P."}, "'h5p'"),
        ({"itens": [{"numero": 1, "enunciado": "Voir www.editions.fr/u1"}]}, "item 1"),
        ({"itens": [{"numero": 1, "enunciado": "Allez sur editions-exemple.fr"}]}, "item 1"),
        ({"texto_base": None}, "Falta o texto_base"),
        ({"mudanca_habilidade": None}, "Falta mudanca_habilidade"),
        ({"mudanca_habilidade": {"de": "leitura", "para": "audicao"}}, "não pode terminar"),
        (
            {"texto_base": "The station is busy and the train to Lyon is late. " * 3},
            "parece estar em 'en'",
        ),
    ],
)
def test_reproves_sheet_with_problem(overrides: dict[str, Any], problem: str) -> None:
    """Cada regra quebrada vira um motivo que volta ao modelo."""

    result = validate_sheet(_sheet(**overrides), _request())

    assert not result.passed
    assert problem in result.feedback()
    assert result.feedback().startswith("1) ")


def test_external_terms_follow_book_vocabulary() -> None:
    """Termos extras do livro também contam como recurso externo."""

    vocabulary = load_vocabulary(["fr"], {TermCategory.APP: ["Babbelix"]})

    result = validate_sheet(_sheet(instrucoes="Ouvrez Babbelix."), _request(), vocabulary)

    assert "'babbelix'" in result.feedback()


def test_link_activity_without_base_text_passes() -> None:
    """Exercício H5P recriado sem texto-base e sem mudança declarada passa."""

    sheet = _sheet(texto_base=None, mudanca_habilidade=None, itens_criados=True)

    result = validate_sheet(sheet, _request(TextSource.NONE, (DependencyKind.LINK,)))

    assert result.passed


def test_warns_when_base_text_drifts_from_transcript() -> None:
    """Texto-base muito diferente da transcrição vira aviso, não reprovação."""

    far = validate_sheet(
        _sheet(), _request(TextSource.ORIGINAL, transcript="Bonjour Paul, ça va ?")
    )
    close = validate_sheet(_sheet(), _request(TextSource.ORIGINAL, transcript=_FRENCH))

    assert far.passed
    assert "se afasta da transcrição" in far.warnings[0]
    assert close.warnings == ()


@pytest.mark.parametrize(
    ("source", "base_text", "expected"),
    [
        (TextSource.NONE, None, TextSource.NONE),
        (TextSource.NONE, _FRENCH, TextSource.CREATED),
        (TextSource.ORIGINAL, _FRENCH, TextSource.ORIGINAL),
    ],
)
def test_final_text_source(source: TextSource, base_text: str | None, expected: TextSource) -> None:
    """Texto escrito pelo modelo numa atividade de link é gravado como criado."""

    sheet = _sheet(texto_base=base_text)

    assert final_text_source(sheet, _request(source)) is expected


def _page_with_image(box: PageBox) -> MappedPage:
    base = page(12, words_line(120, "Écoutez."))
    return MappedPage(12, 595, 842, base.text_origin, base.words, (), (PageImage(box, "0" * 64),))


def test_warns_about_figure_but_not_icon() -> None:
    """Figura grande dentro da atividade gera aviso, ícone pequeno não."""

    box = BoundingBox(x0=30, y0=100, x1=560, y1=300)

    figure = figure_warning(_page_with_image(PageBox(100, 150, 300, 280)), box)
    icon = figure_warning(_page_with_image(PageBox(40, 110, 54, 124)), box)
    outside = figure_warning(_page_with_image(PageBox(100, 400, 300, 500)), box)

    assert figure is not None
    assert "figura" in figure
    assert (icon, outside) == (None, None)


def test_speaker_letters_are_not_portuguese() -> None:
    """Diálogo curto com "A:" e "E:" em espanhol não é português."""

    dialogue = (
        "A: ¡Hola! ¿Cómo estás? E: Muy bien, gracias. ¿Y tú? A: Bien. ¿Dónde vives? "
        "E: Vivo en Madrid. A: ¿Tienes hermanos? E: Tengo dos hermanas. A: ¡Qué bien!"
    )

    assert language_mismatch(dialogue, "es") is None


def test_language_guess_needs_enough_text() -> None:
    """Texto curto ou de idioma fora da lista não gera palpite nem reprovação."""

    assert guess_language("Bonjour.") is None
    assert guess_language(_FRENCH) == "fr"
    assert language_mismatch(_FRENCH, "ja") is None
    assert language_mismatch(_FRENCH, "fr") is None
