"""1.4.5.19 - recharge du plancher : un producteur sous son minSoc garde son PV pour sa batterie.

`_maj_recup` ne touche qu'a `self.recup` et `self._has_pv` : on lie la vraie methode sur un
harnais minimal plutot que de construire le moteur complet (meme approche que test_manager_dispatch).
"""

from __future__ import annotations

from types import SimpleNamespace

from custom_components.zendure_ha.fondation import RECUP_MARGE, FondationEngine


def _moteur(*has_pv: str) -> SimpleNamespace:
    return SimpleNamespace(recup={}, _has_pv=lambda d: d.deviceId in has_pv)


def _dev(did: str, niveau: int, min_soc: float = 15.0) -> SimpleNamespace:
    return SimpleNamespace(
        deviceId=did,
        name=did,
        electricLevel=SimpleNamespace(asInt=niveau),
        minSoc=SimpleNamespace(asNumber=min_soc),
    )


def _cycle(m: SimpleNamespace, d: SimpleNamespace, niveau: int) -> bool:
    d.electricLevel.asInt = niveau
    FondationEngine._maj_recup(m, [d])
    return bool(m.recup.get(d.deviceId))


def test_marge_demandee_par_l_utilisateur() -> None:
    assert RECUP_MARGE == 1.0  # « jusqu'a son SoC min + 1 % »


def test_entre_sous_le_plancher_et_sort_a_min_plus_un() -> None:
    m, d = _moteur("sf"), _dev("sf", 15)
    assert _cycle(m, d, 15) is False  # PILE au plancher : pas de recharge (strictement sous)
    assert _cycle(m, d, 14) is True  # sous le plancher : entre
    assert _cycle(m, d, 15) is True  # hysterese : reste tant que < minSoc + 1
    assert _cycle(m, d, 16) is False  # minSoc + 1 : sort
    assert _cycle(m, d, 15) is False  # et ne rentre pas tout de suite au plancher
    assert _cycle(m, d, 14) is True  # nouvelle descente : il rentre


def test_un_appareil_sans_panneaux_n_entre_jamais() -> None:
    m, d = _moteur(), _dev("up", 5)
    assert _cycle(m, d, 5) is False
    assert "up" not in m.recup


def test_suit_le_minsoc_reel_de_l_appareil() -> None:
    m, d = _moteur("sf"), _dev("sf", 19, min_soc=20.0)
    assert _cycle(m, d, 19) is True
    assert _cycle(m, d, 20) is True
    assert _cycle(m, d, 21) is False
