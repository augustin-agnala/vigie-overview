"""Écriture du journal par lots (extrait réécrit pour ce dépôt).

Un handler `logging` pose chaque ligne dans une file bornée ; une tâche de fond vide la file par lots
(COPY en production). Deux règles : journaliser ne bloque jamais le service, et un lot n'est retiré de
la file qu'une fois écrit (une base qui redémarre ne fait pas perdre les lignes en attente).
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from collections import deque
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

Ligne = tuple[datetime, str, str, str, str, str, dict[str, Any]]
_CHIFFRES = re.compile(r"\d+")


def empreinte(service: str, evenement: str, message: str) -> str:
    """Même empreinte pour « délai 12 s » et « délai 30 s » : on regroupe les répétitions."""
    gabarit = _CHIFFRES.sub("#", message)
    return hashlib.sha1(f"{service}|{evenement}|{gabarit}".encode()).hexdigest()[:16]


class FileJournal(logging.Handler):
    def __init__(self, service: str, taille_max: int = 20_000) -> None:
        super().__init__()
        self.service = service
        self.file: deque[Ligne] = deque(maxlen=taille_max)  # pleine : les plus anciennes tombent
        self.perdues = 0

    def emit(self, record: logging.LogRecord) -> None:
        try:
            if len(self.file) == self.file.maxlen:
                self.perdues += 1
            message = record.getMessage()
            evenement = getattr(record, "evenement", record.name)
            self.file.append((
                datetime.fromtimestamp(record.created, UTC),
                record.levelname.lower(),
                self.service,
                evenement,
                message,
                empreinte(self.service, evenement, message),
                getattr(record, "contexte", {}),
            ))
        except Exception:  # noqa: BLE001 : un journal ne doit jamais casser le service
            self.handleError(record)


async def vider(
    file: FileJournal,
    ecrire_lot: Callable[[list[Ligne]], Awaitable[None]],
    taille_lot: int = 500,
    pause_s: float = 1.0,
) -> None:
    """Boucle de fond : écrit par lots, ne retire un lot qu'après succès."""
    while True:
        if not file.file:
            await asyncio.sleep(pause_s)
            continue
        lot = [file.file[i] for i in range(min(taille_lot, len(file.file)))]
        try:
            await ecrire_lot(lot)
        except Exception:  # noqa: BLE001 : base indisponible, on garde le lot et on réessaie
            await asyncio.sleep(pause_s * 5)
            continue
        for _ in lot:
            file.file.popleft()
