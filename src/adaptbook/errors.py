"""Erros de domínio compartilhados pelas etapas do Adaptbook."""

from pathlib import Path


class WorkspaceValidationError(ValueError):
    """Indica que uma área de trabalho não pode ser criada ou retomada com segurança.

    Exemplo: ``raise WorkspaceValidationError("arquivo inválido")``.
    """


class WorkspaceAlreadyExistsError(WorkspaceValidationError):
    """Indica que o livro já tem área de trabalho; a interface pode reabri-la.

    Exemplo: ``WorkspaceAlreadyExistsError("já existe", Path("trabalho/livro"))``.
    """

    def __init__(self, message: str, workspace_root: Path) -> None:
        super().__init__(message)
        self.workspace_root = workspace_root


class PageMapExtractionError(RuntimeError):
    """Indica que uma página não pôde ser lida para compor o mapa.

    Exemplo: ``raise PageMapExtractionError("PDF indisponível")``.
    """
