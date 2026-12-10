"""Erros de domínio compartilhados pelas etapas do Adaptbook."""


class WorkspaceValidationError(ValueError):
    """Indica que uma área de trabalho não pode ser criada ou retomada com segurança.

    Exemplo: ``raise WorkspaceValidationError("arquivo inválido")``.
    """
