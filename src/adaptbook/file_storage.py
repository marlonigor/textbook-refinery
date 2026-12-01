"""Escrita atômica de artefatos locais do Adaptbook."""

from pathlib import Path


def write_text_atomically(path: Path, contents: str) -> None:
    """Substitui texto completo sem expor arquivos parcialmente escritos.

    Exemplo: ``write_text_atomically(Path("mapa.json"), "{}\n")``.
    """

    temporary_path = path.with_suffix(f"{path.suffix}.tmp")
    temporary_path.write_text(contents, encoding="utf-8")
    temporary_path.replace(path)
