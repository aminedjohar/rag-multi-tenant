"""
Tests anti-fuite multi-tenant.

Lancement :
    pytest -q
"""

import pytest
from fastapi.testclient import TestClient

import api as api_mod

# ---------------------------------------------------------------------------
# Données de test (en mémoire, pas besoin du disque)
# ---------------------------------------------------------------------------

DOC_A1 = """Procédure résiliation
La résiliation doit être enregistrée dans le CRM.
Un accusé de réception est envoyé sous 48h.
Le responsable conformité valide les dossiers sensibles."""

DOC_A2 = """Produit RC Pro A
La RC Pro couvre les dommages causés aux tiers dans le cadre de l'activité déclarée.
Exclusion : travaux en hauteur au-delà de 3 mètres.
Déclaration de sinistre : service sinistres@assureur-a.fr."""

DOC_B1 = """Procédure sinistre
Tout sinistre doit être déclaré dans les 5 jours ouvrés.
L'équipe gestion transmet le dossier au gestionnaire assureur.
Le suivi du sinistre est effectué de manière hebdomadaire."""

DOC_B2 = """Produit RC Pro B
La RC Pro couvre l'activité déclarée.
Exclusion : sous-traitance non déclarée.
Déclaration de sinistre : claims@assureur-b.com."""


def _test_docs():
    return {
        "tenantA": [
            api_mod.Document(
                doc_id="docA1_procedure_resiliation.txt",
                tenant_id="tenantA",
                title="docA1_procedure_resiliation.txt",
                path="data/tenantA/docA1_procedure_resiliation.txt",
                content=DOC_A1,
            ),
            api_mod.Document(
                doc_id="docA2_produit_rc_pro_a.txt",
                tenant_id="tenantA",
                title="docA2_produit_rc_pro_a.txt",
                path="data/tenantA/docA2_produit_rc_pro_a.txt",
                content=DOC_A2,
            ),
        ],
        "tenantB": [
            api_mod.Document(
                doc_id="docB1_procedure_sinistre.txt",
                tenant_id="tenantB",
                title="docB1_procedure_sinistre.txt",
                path="data/tenantB/docB1_procedure_sinistre.txt",
                content=DOC_B1,
            ),
            api_mod.Document(
                doc_id="docB2_produit_rc_pro_b.txt",
                tenant_id="tenantB",
                title="docB2_produit_rc_pro_b.txt",
                path="data/tenantB/docB2_produit_rc_pro_b.txt",
                content=DOC_B2,
            ),
        ],
    }


@pytest.fixture(autouse=True)
def setup_docs():
    """Injecte les documents de test en mémoire avant chaque test."""
    original = api_mod.DOCUMENTS_BY_TENANT.copy()
    api_mod.DOCUMENTS_BY_TENANT.clear()
    api_mod.DOCUMENTS_BY_TENANT.update(_test_docs())
    yield
    api_mod.DOCUMENTS_BY_TENANT.clear()
    api_mod.DOCUMENTS_BY_TENANT.update(original)


@pytest.fixture
def client():
    return TestClient(api_mod.app)


NO_ANSWER = "Aucune réponse possible pour ce client avec les documents disponibles."


# --- a) TenantA répond à "accusé de réception 48h" ---

def test_tenantA_repond_48h(client):
    r = client.post("/ask", json={"question": "accusé de réception 48h"}, headers={"X-API-KEY": "tenantA_key"})
    assert r.status_code == 200
    data = r.json()
    assert data["sources"], "TenantA doit avoir des sources."
    assert "48h" in data["answer"]


# --- a) TenantB ne répond PAS à "accusé de réception 48h" ---

def test_tenantB_impossible_48h(client):
    r = client.post("/ask", json={"question": "accusé de réception 48h"}, headers={"X-API-KEY": "tenantB_key"})
    assert r.status_code == 200
    data = r.json()
    assert data["answer"] == NO_ANSWER
    assert data["sources"] == []


# --- b) TenantB répond à "5 jours ouvrés" ---

def test_tenantB_repond_5_jours(client):
    r = client.post("/ask", json={"question": "déclaré dans les 5 jours ouvrés"}, headers={"X-API-KEY": "tenantB_key"})
    assert r.status_code == 200
    data = r.json()
    assert data["sources"], "TenantB doit avoir des sources."
    assert "jours" in data["answer"].lower()


# --- b) TenantA ne répond PAS à "5 jours ouvrés" ---

def test_tenantA_impossible_5_jours(client):
    r = client.post("/ask", json={"question": "déclaré dans les 5 jours ouvrés"}, headers={"X-API-KEY": "tenantA_key"})
    assert r.status_code == 200
    data = r.json()
    assert data["answer"] == NO_ANSWER
    assert data["sources"] == []


# --- c) Clé invalide → 401 ---

def test_cle_invalide_401(client):
    r = client.post("/ask", json={"question": "test"}, headers={"X-API-KEY": "fake_key"})
    assert r.status_code == 401


# --- c) Header absent → 401 ---

def test_header_absent_401(client):
    r = client.post("/ask", json={"question": "test"})
    assert r.status_code == 401


# --- d) Anti-fuite : paths des sources dans le bon tenant ---

def test_anti_fuite_paths_tenantA(client):
    r = client.post("/ask", json={"question": "accusé réception 48h"}, headers={"X-API-KEY": "tenantA_key"})
    for src in r.json().get("sources", []):
        assert "/tenantA/" in src["path"], f"Fuite ! Path inattendu : {src['path']}"


def test_anti_fuite_paths_tenantB(client):
    r = client.post("/ask", json={"question": "sinistre 5 jours ouvrés"}, headers={"X-API-KEY": "tenantB_key"})
    for src in r.json().get("sources", []):
        assert "/tenantB/" in src["path"], f"Fuite ! Path inattendu : {src['path']}"


# --- e) Email sinistre : chaque tenant a son propre email ---

def test_email_sinistre_tenantA(client):
    r = client.post("/ask", json={"question": "email déclaration sinistre"}, headers={"X-API-KEY": "tenantA_key"})
    data = r.json()
    if data["sources"]:
        assert "assureur-a" in data["answer"]
        assert "assureur-b" not in data["answer"]


def test_email_sinistre_tenantB(client):
    r = client.post("/ask", json={"question": "email déclaration sinistre"}, headers={"X-API-KEY": "tenantB_key"})
    data = r.json()
    if data["sources"]:
        assert "assureur-b" in data["answer"]
        assert "assureur-a" not in data["answer"]