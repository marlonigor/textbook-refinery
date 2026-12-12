"""Palavras e padrões que denunciam recursos externos nos seis idiomas do MVP.

Tudo está em minúsculas e sem acento, como o texto normalizado da página.
"""

import re

from adaptbook.audit.models import DependencyKind

# Verbos de instrução e substantivos que, sozinhos, já indicam o recurso.
_AUDIO_BY_LANGUAGE = {
    "en": "listen hear audio audioscript podcast",
    "es": "escucha escuchad escuche escuchen escuchar oye",
    "fr": "ecoutez ecoute ecouter",
    "it": "ascolta ascoltate ascolti ascoltare",
    "de": "hor hort horen hortext",
    "pt": "ouca oucam ouvir escute escutem escuta escutar",
}
# "Mira", "Regardez" e "Guarda" também pedem para olhar fotos; só "vídeo" decide.
_VIDEO = "video videos watch dvd clip"
_APP = "app apps aplicativo aplicacion application applicazione download baixe descarga scarica"
INSTRUCTION_WORDS: dict[DependencyKind, frozenset[str]] = {
    DependencyKind.AUDIO: frozenset(" ".join(_AUDIO_BY_LANGUAGE.values()).split()),
    DependencyKind.VIDEO: frozenset(_VIDEO.split()),
    DependencyKind.APP: frozenset((_APP + " herunterladen").split()),
}
# Palavra que antecede o número de faixa: "Track 12", "CD 2", "Faixa 3".
TRACK_WORDS = frozenset(
    {"track", "tracks", "cd", "faixa", "pista", "piste", "traccia", "tracce", "spur"}
)
TRACK_NUMBER = re.compile(r"^\d{1,3}(?:\.\d{1,3})?$")
# "CD1" ou "CD2.05" chegam grudados numa palavra só.
GLUED_TRACK = re.compile(r"^(?:cd|track)\d{1,3}(?:\.\d{1,3})?$")
# Número de faixa solto, como "1.05". Também lembra preço, então pesa pouco.
# Final ".00" fica de fora: é hora ou preço redondo ("15.00"), não faixa.
BARE_TRACK = re.compile(r"^\d{1,2}\.(?!00)\d{2}$")
_DOMAIN = r"\S+\.(?:com|org|net|edu|de|es|fr|it|pt|br|uk|eu|info)"
# Endereço completo: protocolo, "www." ou domínio seguido de caminho.
URL = re.compile(rf"^(?:https?://|www\.)\S+|^{_DOMAIN}/\S*$")
# Domínio solto, como "editora.com". Também aparece em "verbs.It" sem espaço, então pesa pouco.
BARE_DOMAIN = re.compile(rf"^{_DOMAIN}$")
QR_WORDS = frozenset({"qr", "qr-code", "qrcode"})
