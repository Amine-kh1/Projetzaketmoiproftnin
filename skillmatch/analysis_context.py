"""Instantané chiffré pour recalculer un bilan sans relire le CV."""

import json
import zlib

from .documents import DocumentError

MAX_CONTEXT_TOKEN = 1_500_000
_MAX_SNAPSHOT_BYTES = 8_000_000


class AnalysisContextExpired(DocumentError):
    """Le client peut relancer l'analyse à partir de ses documents."""


class AnalysisContextCodec:
    """La clé appartient au processus et les instantanés restent côté client."""

    def __init__(self, ttl: int = 30 * 60):
        from cryptography.fernet import Fernet, InvalidToken

        self._fernet = Fernet(Fernet.generate_key())
        self._invalid_token = InvalidToken
        self._ttl = ttl

    def encode(self, cv: str, analysis: dict, warnings: list[str]) -> str | None:
        snapshot = json.dumps([cv, analysis, warnings], ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        if len(snapshot) > _MAX_SNAPSHOT_BYTES:
            return None
        token = self._fernet.encrypt(zlib.compress(snapshot, level=3)).decode('ascii')
        return token if len(token) <= MAX_CONTEXT_TOKEN else None

    def decode(self, token: str) -> tuple[str, dict, list[str]]:
        if not isinstance(token, str) or not 1 <= len(token) <= MAX_CONTEXT_TOKEN:
            raise AnalysisContextExpired('Le contexte est invalide. Relancez l’analyse des documents.')
        try:
            compressed = self._fernet.decrypt(token.encode('ascii'), ttl=self._ttl)
            cv, analysis, warnings = json.loads(zlib.decompress(compressed))
        except (self._invalid_token, ValueError, zlib.error) as exc:
            raise AnalysisContextExpired('Le contexte a expiré. Relancez l’analyse des documents.') from exc
        return cv, analysis, warnings
