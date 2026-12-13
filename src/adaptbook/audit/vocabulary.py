"""Padrões de número, endereço e faixa que valem para qualquer idioma.

As palavras de cada idioma ficam em ``adaptbook/vocabulario.yaml``.
"""

import re

TRACK_NUMBER = re.compile(r"^\d{1,3}(?:\.\d{1,3})?$")
# "CD1" ou "CD2.05" chegam grudados numa palavra só.
GLUED_TRACK = re.compile(r"^(?:cd|track)\d{1,3}(?:\.\d{1,3})?$")
# Número de faixa solto, como "1.05". Também lembra preço, então pesa pouco.
# Final ".00" fica de fora: é hora ou preço redondo ("15.00"), não faixa.
BARE_TRACK = re.compile(r"^\d{1,2}\.(?!00)\d{2}$")
_DOMAIN = r"\S+\.(?:com|org|net|edu|de|es|fr|it|pt|br|uk|eu|info)"
# Endereço completo: protocolo, "www." ou domínio seguido de caminho.
URL = re.compile(rf"^(?:https?://|www\.)\S+|^{_DOMAIN}/\S*$")
# Endereço colado a outro texto, como "here:(Part 1)\">https://...". Busca, não começo.
EMBEDDED_URL = re.compile(r"(?:https?://|www\.)\S+")
# Âncora ou arquivo de mídia no endereço: "#audio-7711-2", "faixa3.mp3", "#video-12".
AUDIO_URL = re.compile(r"#audio-|\.(?:mp3|m4a|wav|ogg)\b")
VIDEO_URL = re.compile(r"#video-|youtu\.?be|vimeo\.com|\.mp4\b")
# Domínio solto, como "editora.com". Também aparece em "verbs.It" sem espaço, então pesa pouco.
BARE_DOMAIN = re.compile(rf"^{_DOMAIN}$")
