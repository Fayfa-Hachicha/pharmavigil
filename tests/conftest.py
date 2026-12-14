"""Réglages communs : les tests n'utilisent jamais un classifieur de gravité installé sur la machine."""
import pytest

from classifier.predire import charger_classifieur


@pytest.fixture(autouse=True)
def sans_classifieur_local(monkeypatch):
    monkeypatch.setenv("PHARMAVIGIL_CLASSIFIEUR", "0")
    charger_classifieur.cache_clear()
    yield
    charger_classifieur.cache_clear()
