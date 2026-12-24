"""Erros esperados das etapas: a janela mostra a mensagem deles sem "Erro inesperado"."""

from adaptbook.adaptation.estimate import UnknownModelPriceError
from adaptbook.adaptation.model_port import ModelUnavailableError
from adaptbook.adaptation.review_sheet import AdaptationReviewError
from adaptbook.adaptation.storage import AdaptationStorageError
from adaptbook.audit.review import ReviewError
from adaptbook.final_book.verification import FinalBookError
from adaptbook.page_map.extraction import PageMapExtractionError
from adaptbook.page_map.reading import PageMapReadError
from adaptbook.providers.credentials import CredentialError
from adaptbook.workspace import WorkspaceValidationError

EXPECTED_ERRORS = (
    AdaptationReviewError,
    AdaptationStorageError,
    CredentialError,
    FinalBookError,
    ModelUnavailableError,
    OSError,
    PageMapExtractionError,
    PageMapReadError,
    ReviewError,
    UnknownModelPriceError,
    WorkspaceValidationError,
)
