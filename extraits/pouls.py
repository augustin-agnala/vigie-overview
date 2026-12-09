"""Pouls des services (extrait réécrit pour ce dépôt).

Chaque service écrit un battement toutes les 15 s ; chaque tâche périodique publie sa propre cadence.
Un service est « muet » quand son dernier battement a plus de deux périodes et une minute : une tâche
horaire n'est donc pas déclarée muette au bout de 60 s, et un service de 15 s l'est vite.

Le stockage est abstrait (`Stockage`) : en production c'est une table PostgreSQL avec un upsert.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

INTERVALLE_S = 15.0
SEUIL_MIN_S = 60.0
log = logging.getLogger(__name__)


class Stockage(Protocol):
    async def ecrire(self, nom: str, etat: str, info: dict[str, Any]) -> None: ...
    async def lire_tout(self) -> list[tuple[str, str, datetime | None, dict[str, Any]]]: ...


async def boucle_pouls(
    stockage: Stockage, nom: str, info: Callable[[], dict[str, Any]] | None = None
) -> None:
    """À lancer en tâche de fond. Ne s'arrête jamais sur une erreur : la base peut redémarrer."""
    while True:
        try:
            await stockage.ecrire(nom, "ok", info() if info else {})
        except Exception as exc:  # noqa: BLE001 : on réessaie au tour suivant
            log.warning("pouls.echec service=%s erreur=%s", nom, exc)
        await asyncio.sleep(INTERVALLE_S)


def seuil_muet_s(periode_s: float | None) -> float:
    """Deux périodes et une minute de marge, jamais moins de 60 s."""
    return max(SEUIL_MIN_S, 2 * periode_s + 60) if periode_s else SEUIL_MIN_S


def etat(statut: str, age_s: float, periode_s: float | None) -> str:
    if statut == "arrete":
        return "arrete"
    if statut != "ok":
        return "erreur"
    return "ok" if age_s <= seuil_muet_s(periode_s) else "muet"


@dataclass(frozen=True)
class EtatService:
    nom: str
    etat: str
    age_s: float


async def etats(stockage: Stockage, maintenant: datetime | None = None) -> list[EtatService]:
    maintenant = maintenant or datetime.now(UTC)
    out = []
    for nom, statut, vu_le, info in await stockage.lire_tout():
        age = (maintenant - vu_le).total_seconds() if vu_le else float("inf")
        periode = info.get("periode_s")
        periode = float(periode) if isinstance(periode, int | float) and periode > 0 else None
        if periode is None and "." not in nom:  # un service (et non une tâche) bat toutes les 15 s
            periode = INTERVALLE_S
        out.append(EtatService(nom, etat(statut, age, periode), age))
    return out


def code_sante(service: EtatService | None) -> int:
    """Code de sortie du HEALTHCHECK Docker (`app health <service>`) : 0 sain, 1 sinon."""
    return 0 if service is not None and service.etat == "ok" else 1
