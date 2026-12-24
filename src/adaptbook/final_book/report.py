"""Relatório ``05_livro/relatorio.json``: o que entrou no livro final e o que falta (RF-18)."""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveInt

from adaptbook.file_storage import write_text_atomically

BOOK_FOLDER = "05_livro"
REPORT_FILE = "relatorio.json"
_CONTRACT = ConfigDict(
    extra="forbid",
    frozen=True,
    validate_by_name=True,
    validate_by_alias=True,
    serialize_by_alias=True,
)


class PlacedSheet(BaseModel):
    """Folha adaptada e onde ela ficou no PDF final.

    Exemplo: ``PlacedSheet(atividade="p012-a01", pagina_original=12, pagina_final=14, ...)``.
    """

    model_config = _CONTRACT

    activity_id: str = Field(alias="atividade")
    source_page: PositiveInt = Field(alias="pagina_original")
    final_page: PositiveInt = Field(alias="pagina_final")
    draft: bool = Field(alias="rascunho")


class FinalBookReport(BaseModel):
    """Resumo da montagem do livro.

    Exemplo: ``read_report(workspace.root).message()``.
    """

    model_config = _CONTRACT

    schema_version: Literal[1] = Field(default=1, alias="versao_esquema")
    file_name: str = Field(alias="arquivo")
    source_pages: PositiveInt = Field(alias="paginas_originais")
    final_pages: PositiveInt = Field(alias="paginas_finais")
    sheets: tuple[PlacedSheet, ...] = Field(alias="folhas")
    missing: tuple[str, ...] = Field(default=(), alias="sem_folha")
    undecided: tuple[str, ...] = Field(default=(), alias="em_duvida")
    missing_characters: str = Field(default="", alias="caracteres_sem_fonte")

    def message(self) -> str:
        """Conta em frases o que a pessoa recebeu e o que falta.

        Exemplo: ``report.message()``.
        """

        parts = (
            f"Livro adaptado pronto: as {self.source_pages} páginas originais "
            f"e {counted(len(self.sheets), 'atividade adaptada', 'atividades adaptadas')}.",
            self._drafts_message(),
            f"Sem folha adaptada: {', '.join(self.missing)}." if self.missing else "",
            undecided_message(len(self.undecided)) if self.undecided else "",
            f"Caracteres sem fonte nas folhas: {self.missing_characters}"
            if self.missing_characters
            else "",
        )
        return " ".join(part for part in parts if part)

    def _drafts_message(self) -> str:
        drafts = sum(sheet.draft for sheet in self.sheets)
        if not drafts:
            return ""
        return (
            f"{counted(drafts, 'folha está', 'folhas estão')} como rascunho. Marque aprovar ou "
            "refazer na planilha de adaptações, salve e clique em Continuar livro."
        )


def counted(count: int, one: str, many: str) -> str:
    """Número com o nome no singular ou no plural.

    Exemplo: ``counted(1, "folha pronta", "folhas prontas")``.
    """

    return f"{count} {one if count == 1 else many}"


def undecided_message(count: int) -> str:
    """Diz quantas atividades ficaram em dúvida e onde decidir.

    Exemplo: ``undecided_message(3)``.
    """

    return (
        f"{counted(count, 'atividade', 'atividades')} em dúvida: escolha adaptar ou manter na "
        "planilha da auditoria, salve e clique em Continuar livro."
    )


def report_path(workspace_root: Path) -> Path:
    """Caminho do relatório da etapa 5.

    Exemplo: ``report_path(workspace.root).is_file()``.
    """

    return workspace_root / BOOK_FOLDER / REPORT_FILE


def read_report(workspace_root: Path) -> FinalBookReport:
    """Lê o relatório da última montagem.

    Exemplo: ``read_report(workspace.root).final_pages``.
    """

    contents = report_path(workspace_root).read_text(encoding="utf-8")
    return FinalBookReport.model_validate_json(contents)


def write_report(workspace_root: Path, report: FinalBookReport) -> None:
    """Grava o relatório de uma vez.

    Exemplo: ``write_report(workspace.root, report)``.
    """

    write_text_atomically(report_path(workspace_root), report.model_dump_json(indent=2) + "\n")
