import pytest

from jobwatch.pipeline.classify import TAXONOMY_PATH, classify, load_taxonomy

pytestmark = pytest.mark.skipif(not TAXONOMY_PATH.exists(), reason="data/taxonomy.json yok")


@pytest.fixture(scope="module")
def taxonomy():
    return load_taxonomy()


def test_senior_backend_developer_is_core_backend(taxonomy):
    result = classify("Senior Backend Developer", "", taxonomy=taxonomy)
    assert result.is_software
    assert result.ring == "core"
    assert result.category == "backend"
    assert result.seniority == "senior"
    assert result.confidence >= taxonomy.accept


def test_gise_yetkilisi_is_not_software(taxonomy):
    result = classify("Gişe Yetkilisi", "", taxonomy=taxonomy)
    assert not result.is_software
    assert result.ring == "none"
    assert result.confidence < taxonomy.review


def test_software_intern_is_young_talent(taxonomy):
    result = classify("Yazılım Geliştirme Stajyeri", "", taxonomy=taxonomy)
    assert result.is_software
    assert result.category == "young_talent"
    assert result.ring == "core"
    assert result.seniority in ("intern", "junior")


def test_confidence_cap_for_aggregators(taxonomy):
    result = classify("Senior Backend Developer", "", taxonomy=taxonomy, confidence_cap=0.75)
    assert result.confidence <= 0.75


def test_team_lead_needs_software_context(taxonomy):
    invoice = classify("Team Leader of Provider Invoice Management - TR",
                       "Leadership and stakeholder management for the provider invoice team, budget and KPI tracking.", taxonomy=taxonomy)
    assert not invoice.is_software
    assert classify("Yazılım Geliştirme Takım Lideri", taxonomy=taxonomy).category == "architect_techlead"
    assert classify("Java Team Lead", taxonomy=taxonomy).is_software
    assert classify("Team Lead", "Kurumsal yazılım ekibine liderlik", taxonomy=taxonomy).is_software
