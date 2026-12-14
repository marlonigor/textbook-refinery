"""Seleção das atividades a adaptar a partir da revisão da etapa 3."""

from adaptation_fixtures import activity

from adaptbook.adaptation.selection import select_activities
from adaptbook.audit.models import AuditDocument
from adaptbook.audit.review import ReviewDocument


def _audit() -> AuditDocument:
    return AuditDocument.model_validate(
        {
            "arquivo_origem": "livro.pdf",
            "atividades": [
                activity().model_dump(),
                activity(id="p012-a02", status="revisar").model_dump(),
                activity(id="p012-a03", status="resolvivel", dependencias=[]).model_dump(),
                activity(id="p012-a04").model_dump(),
            ],
        }
    )


def test_blank_decisions_follow_spreadsheet_defaults() -> None:
    """Sem decisão, dependente entra, resolvível fica e "revisar" espera a pessoa."""

    selection = select_activities(_audit(), ReviewDocument())

    assert [item.id for item in selection.to_adapt] == ["p012-a01", "p012-a04"]
    assert selection.undecided == ("p012-a02",)


def test_explicit_decisions_win() -> None:
    """A decisão da planilha manda sobre o status da auditoria."""

    review = ReviewDocument.model_validate(
        {
            "atividades": {
                "p012-a01": {"decisao": "manter"},
                "p012-a02": {"decisao": "adaptar"},
                "p012-a03": {"decisao": "adaptar"},
                "p012-a04": {"decisao": "ignorar"},
            }
        }
    )

    selection = select_activities(_audit(), review)

    assert [item.id for item in selection.to_adapt] == ["p012-a02", "p012-a03"]
    assert selection.undecided == ()
