"""Suivi de la calibration — module SÉPARÉ, hors amont Zendure. LECTURE SEULE.

Expose, pour CHAQUE appareil de l'intégration (même éteint) et pour le parc, le nombre de jours
avant la prochaine calibration de la jauge. N'écrit RIEN sur les appareils, ne commande rien.

D'où vient la date : `nextCalibration` (device.py) n'est PAS une valeur du firmware. L'intégration
la pose à « maintenant + 30 j » quand `socStatus` retombe à 0 ou quand le SoC atteint 100 %.
MESURÉ sur simulation.csv (oct.-déc. 2026) :
  • SolarFlow : 100 % le 23/10 et le 25/10 ; calibration suivante le 24/11 = 30 j après le 25/10 ;
  • `up` : date annoncée 23/10 14:16 UTC, calibration réelle démarrée 16:15 UTC (+2 h).
Elle est donc fiable pour un appareil ACTIF dont l'historique est connu — et FAUSSE dans deux cas
observés le 27/12/2026 : un appareil resté absent (les Hypers affichaient le 23/10 et le 24/10,
jamais remises à jour) et un appareil actif dont l'échéance est dépassée sans calibration (`up`,
actif en décembre à 15 % sans calibrer). On ne doit alors PAS afficher un nombre négatif absurde :
l'état dit pourquoi, et le nombre de jours reste vide.

Une calibration = charge complète autonome du firmware, qu'on ne peut ni lancer ni arrêter ; seule
une charge à 100 % la REPOUSSE (cf. 1.4.5.18, aucun pilotage ici).

CONCEPTION : entités créées et mises à jour depuis ce module ; le Manager n'a que 4 lignes
d'accroche, identiques à celles de `reserve.py`.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from homeassistant.util import dt as dt_util

from .sensor import ZendureSensor

_LOGGER = logging.getLogger(__name__)

# Échéance dépassée de plus de cette durée, appareil actif, pas en calibration : l'estimation locale
# n'est plus crédible. Mesuré : le firmware démarre ~2 h après la date annoncée (`up`, 23/10).
PERIME_APRES = timedelta(hours=12)

ETAT_OK = "ok"
ETAT_IMMINENTE = "imminente"  # date atteinte depuis moins de PERIME_APRES, calibration pas encore vue
ETAT_EN_COURS = "en_calibration"
ETAT_PERIMEE = "estimation_perimee"
ETAT_HORS_LIGNE = "hors_ligne"
ETAT_INCONNUE = "inconnue"

# états dont la date est exploitable pour classer le parc
ETATS_UTILES = (ETAT_OK, ETAT_IMMINENTE, ETAT_EN_COURS)


def evaluer(online: bool, soc_status: int, prochaine: Any, now: datetime) -> tuple[str, float | None]:
    """(état, jours avant calibration). Fonction PURE, testée hors Home Assistant.

    Ordre voulu : hors ligne d'abord (une valeur restaurée d'un appareil muet est périmée par
    construction), puis calibration en cours (la date n'a plus de sens : elle se repose à la fin),
    puis la date elle-même.
    """
    if not online:
        return ETAT_HORS_LIGNE, None
    if soc_status == 1:
        return ETAT_EN_COURS, 0.0
    if not isinstance(prochaine, datetime):
        return ETAT_INCONNUE, None
    if prochaine.tzinfo is None:
        prochaine = prochaine.replace(tzinfo=dt_util.UTC)
    reste = prochaine - now
    if reste >= timedelta(0):
        return ETAT_OK, round(reste.total_seconds() / 86400, 1)
    if -reste <= PERIME_APRES:
        return ETAT_IMMINENTE, 0.0
    return ETAT_PERIMEE, None


class CalibrationWatch:
    """Capteurs de calibration par onduleur + pour le parc. Instanciée par le Manager."""

    def __init__(self, manager: Any) -> None:
        self.manager = manager
        self._ent: dict[str, dict[str, ZendureSensor]] = {}

    # ------------------------------------------------------------------ entités
    def createManagerEntities(self) -> None:
        """Les 2 capteurs du PARC, sur le device Manager."""
        m = self.manager
        self.joursParc = ZendureSensor(m, "calibrationDaysParc", None, "d", "duration", "measurement", 1)
        self.prochainParc = ZendureSensor(m, "calibrationNextDevice", None, None, None, None, None)

    def createDeviceEntities(self) -> None:
        """Les 2 capteurs par onduleur. À appeler APRÈS le chargement des devices."""
        for d in self.manager.devices:
            if d.deviceId in self._ent:
                continue
            self._ent[d.deviceId] = {
                "jours": ZendureSensor(d, "calibrationDays", None, "d", "duration", "measurement", 1),
                "etat": ZendureSensor(d, "calibrationEtat", None, None, None, None, None),
            }

    # ------------------------------------------------------------------ calcul
    def update(self) -> None:
        """Met à jour les capteurs par device ET ceux du parc. Appelé par le Manager à chaque cycle."""
        now = dt_util.now()
        meilleur: tuple[float, str] | None = None
        for d in self.manager.devices:
            try:
                etat, jours = evaluer(d.online, d.socStatus.asInt, d.nextCalibration._attr_native_value, now)
                if (ent := self._ent.get(d.deviceId)) is not None:
                    ent["jours"].update_value(jours)
                    ent["etat"].update_value(etat)
                if etat in ETATS_UTILES and jours is not None and (meilleur is None or jours < meilleur[0]):
                    meilleur = (jours, d.name)
            except Exception as err:
                _LOGGER.debug("CalibrationWatch %s: %s", getattr(d, "name", "?"), err)

        if hasattr(self, "joursParc"):
            self.joursParc.update_value(meilleur[0] if meilleur else None)
            self.prochainParc.update_value(meilleur[1] if meilleur else "aucun")
