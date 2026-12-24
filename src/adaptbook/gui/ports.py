"""Contratos que isolam a janela das integrações com o sistema e com as etapas."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from adaptbook.adaptation.automatic import AutomaticResult
from adaptbook.adaptation.planning import AdaptationPlan
from adaptbook.adaptation.runner import ProgressReporter, RunSummary
from adaptbook.page_map.generation import CancellationCheck, PageMapProgressReporter
from adaptbook.workspace import BookWorkspace, BookWorkspaceInitializer, BookWorkspaceLoader

BackgroundWork = Callable[[PageMapProgressReporter], Path]


class PdfPathSelector(Protocol):
    """Define a seleção de PDF para tornar a interface testável.

    Exemplo: ``selector.select_pdf()``.
    """

    def select_pdf(self) -> Path | None:
        """Retorna o PDF escolhido ou ``None`` em caso de cancelamento."""


class WorkspaceFolderSelector(Protocol):
    """Define a escolha de uma área de trabalho já criada.

    Exemplo: ``selector.select_workspace()``.
    """

    def select_workspace(self) -> Path | None:
        """Retorna a pasta escolhida ou ``None`` em caso de cancelamento."""


class UserNotifier(Protocol):
    """Define a notificação de erros mostrada à pessoa usuária.

    Exemplo: ``notifier.show_error("Adaptbook", "erro")``.
    """

    def show_error(self, title: str, message: str) -> None:
        """Exibe um erro sem acoplar a regra de negócio ao Tkinter."""


class WorkspaceOpener(Protocol):
    """Define a abertura da área de trabalho no sistema operacional.

    Exemplo: ``opener.open_workspace(Path("trabalho/livro"))``.
    """

    def open_workspace(self, workspace_path: Path) -> None:
        """Abre a pasta de trabalho criada pela aplicação."""

    def open_file(self, file_path: Path) -> None:
        """Abre um arquivo gerado, como a planilha, no programa padrão."""


class PageMapCreator(Protocol):
    """Define a geração de mapa para isolar a regra de negócio da tela.

    Exemplo: ``creator.generate(workspace, report_progress, cancel_event.is_set)``.
    """

    def generate(
        self,
        workspace: BookWorkspace,
        progress: PageMapProgressReporter | None = None,
        cancel_requested: CancellationCheck | None = None,
    ) -> Path:
        """Gera o artefato estruturado e informa o progresso por página."""


class BackgroundRunner(Protocol):
    """Executa uma etapa longa sem travar a janela e devolve os eventos na thread da tela.

    Exemplo: ``runner.run(work, on_progress, on_success, on_error)``.
    """

    def run(
        self,
        work: BackgroundWork,
        on_progress: PageMapProgressReporter,
        on_success: Callable[[Path], None],
        on_error: Callable[[Exception], None],
    ) -> None:
        """Inicia o trabalho e retorna logo; os callbacks rodam depois, na thread da tela."""


class KeyStore(Protocol):
    """Define o acesso à chave do provedor no cofre do sistema.

    Exemplo: ``keys.has_key()``.
    """

    def has_key(self) -> bool:
        """Diz se há chave gravada (ou na variável de ambiente)."""

    def save_key(self, key: str) -> None:
        """Grava a chave; levanta ``CredentialError`` se o cofre falhar."""


class AdaptationDialogs(Protocol):
    """Define as perguntas da etapa 4: a chave e a confirmação do envio.

    Exemplo: ``dialogs.confirm("Adaptbook", "Enviar 9 atividades?")``.
    """

    def ask_key(self) -> str | None:
        """Pede a chave sem mostrá-la; ``None`` se a pessoa cancelar."""

    def confirm(self, title: str, message: str) -> bool:
        """Pergunta sim ou não e devolve a resposta."""


class AdaptationWork(Protocol):
    """Define o plano e a rodada da etapa 4 para a janela.

    Exemplo: ``work.run(work.plan(workspace), progress, cancel_event.is_set)``.
    """

    def plan(self, workspace: BookWorkspace, redo_only: bool = False) -> AdaptationPlan:
        """Monta a rodada sem chamar o modelo."""

    def run(
        self,
        plan: AdaptationPlan,
        progress: ProgressReporter | None = None,
        cancel_requested: CancellationCheck | None = None,
    ) -> RunSummary:
        """Envia as atividades ao modelo e grava o estado de cada uma."""

    def import_answers(
        self,
        plan: AdaptationPlan,
        progress: ProgressReporter | None = None,
        cancel_requested: CancellationCheck | None = None,
    ) -> RunSummary:
        """Valida as folhas escritas por uma sessão do Claude, sem chamar a API."""


class AutomaticWork(Protocol):
    """Define a etapa 4 sem perguntas, pela assinatura do Claude.

    Exemplo: ``work.run(workspace, progress, cancel_event.is_set)``.
    """

    def run(
        self,
        workspace: BookWorkspace,
        progress: ProgressReporter | None = None,
        cancel_requested: CancellationCheck | None = None,
    ) -> AutomaticResult:
        """Importa o que já existe e adapta o que falta."""

    def import_answers(
        self,
        workspace: BookWorkspace,
        progress: ProgressReporter | None = None,
        cancel_requested: CancellationCheck | None = None,
    ) -> AutomaticResult:
        """Confere só as folhas novas da pasta ``respostas``."""

    def login(self, cancel_requested: CancellationCheck) -> bool:
        """Abre o login do Claude e espera; ``False`` se a pessoa cancelar."""


class BookLearning(Protocol):
    """Define o aprendizado de como o livro marca as atividades.

    Exemplo: ``if learner.needed(workspace): learner.learn(workspace)``.
    """

    def needed(self, workspace: BookWorkspace) -> bool:
        """Diz se o livro ainda não foi lido e nenhum trabalho depende do mapa atual."""

    def learn(
        self, workspace: BookWorkspace, cancel_requested: CancellationCheck | None = None
    ) -> Path:
        """Lê a amostra, ajusta o mapa e devolve o caminho do perfil."""


class RecentBookStore(Protocol):
    """Define a lista de livros abertos há pouco.

    Exemplo: ``recent.books()``.
    """

    def books(self) -> tuple[Path, ...]:
        """Livros que ainda existem, do mais novo para o mais antigo."""

    def add(self, workspace_root: Path) -> None:
        """Põe o livro no topo da lista."""


@dataclass(frozen=True, slots=True)
class AdaptationDependencies:
    """Integrações da etapa 4 na janela.

    Exemplo: ``AdaptationDependencies(AdaptationService(create_model), keys, dialogs)``.
    """

    work: AdaptationWork
    keys: KeyStore
    dialogs: AdaptationDialogs


@dataclass(frozen=True, slots=True)
class LongStep:
    """Textos e retornos de uma etapa que roda em segundo plano.

    Exemplo: ``LongStep(creator, "Etapa 2 de 5", "Lendo", progresso, sucesso, erro)``.
    """

    creator: PageMapCreator
    step_message: str
    status: str
    on_progress: PageMapProgressReporter
    on_success: Callable[[Path], None]
    on_error: Callable[[Exception], None]


@dataclass(frozen=True, slots=True)
class DesktopApplicationDependencies:
    """Agrupa as integrações injetadas na janela principal.

    Exemplo: ``DesktopApplicationDependencies(initializer, loader, ...)``.
    """

    initializer: BookWorkspaceInitializer
    loader: BookWorkspaceLoader
    pdf_selector: PdfPathSelector
    folder_selector: WorkspaceFolderSelector
    notifier: UserNotifier
    opener: WorkspaceOpener
    page_map_creator: PageMapCreator
    audit_creator: PageMapCreator
    runner: BackgroundRunner
    automatic: AutomaticWork
    learner: BookLearning
    book_creator: PageMapCreator
    recent_books: RecentBookStore
    adaptation: AdaptationDependencies | None = None
