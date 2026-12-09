"""Charge automatique d'un agent de calcul (extrait réécrit pour ce dépôt).

L'agent ne doit jamais faire tomber la machine qui l'héberge. Il mesure légèrement la mémoire
disponible, en tenant compte du plafond du cgroup s'il tourne dans un conteneur (sinon il lit la
mémoire de l'hôte et ne voit jamais sa propre saturation), puis ajuste le nombre de travaux en
parallèle : il descend vite, il remonte lentement.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

KO = 1024


def memoire_hote_ko(meminfo: Path = Path("/proc/meminfo")) -> tuple[int, int]:
    """(total, disponible) en ko d'après /proc/meminfo."""
    valeurs: dict[str, int] = {}
    for ligne in meminfo.read_text().splitlines():
        cle, _, reste = ligne.partition(":")
        if reste.strip():
            valeurs[cle] = int(reste.split()[0])
    return valeurs["MemTotal"], valeurs["MemAvailable"]


def plafond_cgroup_ko(racine: Path = Path("/sys/fs/cgroup")) -> tuple[int, int] | None:
    """(plafond, disponible) en ko du cgroup courant, ou None sans plafond. Gère cgroup v2 et v1."""
    if (racine / "cgroup.controllers").exists():  # v2
        brut = (racine / "memory.max").read_text().strip() if (racine / "memory.max").exists() else "max"
        if brut == "max":
            return None
        plafond = int(brut) // KO
        utilise = int((racine / "memory.current").read_text()) // KO
        return plafond, max(0, plafond - utilise)
    v1 = racine / "memory"
    if (v1 / "memory.limit_in_bytes").exists():
        plafond = int((v1 / "memory.limit_in_bytes").read_text()) // KO
        if plafond >= 1 << 50:  # « pas de limite » en v1 : une valeur énorme
            return None
        utilise = int((v1 / "memory.usage_in_bytes").read_text()) // KO
        return plafond, max(0, plafond - utilise)
    return None


def memoire_disponible_go() -> float:
    """La plus petite des deux : mémoire de l'hôte ou reste du plafond cgroup."""
    _, dispo = memoire_hote_ko()
    cg = plafond_cgroup_ko()
    if cg is not None:
        dispo = min(dispo, cg[1])
    return dispo / KO / KO


@dataclass
class Regulateur:
    """Nombre de travaux simultanés, borné par les cœurs et par une marge de mémoire."""

    min_libre_go: float = 8.0     # en dessous : on réduit
    reprise_go: float = 8.5       # au-dessus : on peut remonter (hystérésis)
    go_par_travail: float = 1.0
    plafond: int | None = None    # plafond facultatif fixé par l'opérateur
    actuel: int = 1

    def maximum(self) -> int:
        coeurs = max(1, (os.cpu_count() or 2) - 1)
        return min(coeurs, self.plafond) if self.plafond else coeurs

    def ajuster(self, libre_go: float) -> int:
        if libre_go < self.min_libre_go:
            # descente rapide : on libère tout de suite ce qui manque
            manque = self.min_libre_go - libre_go
            self.actuel = max(0, self.actuel - max(1, int(manque / self.go_par_travail) + 1))
        elif libre_go > self.reprise_go + self.go_par_travail and self.actuel < self.maximum():
            self.actuel += 1  # remontée prudente : un travail de plus par mesure
        return self.actuel
