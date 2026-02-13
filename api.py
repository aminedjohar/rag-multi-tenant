"""
Mini API SaaS multi-tenant — séparation stricte des données par X-API-KEY.

Lancement :
    uvicorn api:app --reload
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Dict, List, Tuple

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

TENANT_API_KEYS: Dict[str, str] = {
    "tenantA_key": "tenantA",
    "tenantB_key": "tenantB",
}

DATA_ROOT = Path(__file__).parent / "data"
MIN_SCORE: float = 0.25
MAX_EXCERPT_LINES: int = 3

logger = logging.getLogger("multi_tenant_api")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
)

TOKEN_RE = re.compile(r"\w+", re.UNICODE)

STOPWORDS_FR = {
    "a", "au", "aux", "avec", "ce", "ces", "dans", "de", "des", "du",
    "elle", "en", "et", "eux", "il", "je", "la", "le", "les", "leur",
    "lui", "ma", "mais", "me", "meme", "même", "mes", "moi", "mon",
    "ne", "nos", "notre", "nous", "on", "ou", "par", "pas", "pour",
    "qu", "que", "qui", "sa", "se", "ses", "son", "sur", "ta", "te",
    "tes", "toi", "ton", "tu", "un", "une", "vos", "votre", "vous",
    "y", "est", "sont", "ete", "été", "etre", "être", "sous", "quel",
    "quelle", "quels", "quelles", "tout", "tous", "comme", "très",
}


# ---------------------------------------------------------------------------
# Modèles Pydantic
# ---------------------------------------------------------------------------

class Document(BaseModel):
    doc_id: str
    tenant_id: str
    title: str
    path: str
    content: str


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1)
    top_k: int = Field(3, ge=1, le=20)


class Source(BaseModel):
    doc_id: str
    title: str
    path: str
    score: float
    excerpt: str


class AskResponse(BaseModel):
    tenant_id: str
    answer: str
    sources: List[Source]


# ---------------------------------------------------------------------------
# Stockage en mémoire
# ---------------------------------------------------------------------------

DOCUMENTS_BY_TENANT: Dict[str, List[Document]] = {}


# ---------------------------------------------------------------------------
# Utilitaires NLP (bag-of-words + stopwords)
# ---------------------------------------------------------------------------

def tokenize(text: str) -> List[str]:
    """Tokenise, lowercase, retire stopwords et tokens < 3 caractères."""
    raw = TOKEN_RE.findall(text.lower())
    return [t for t in raw if len(t) >= 3 and t not in STOPWORDS_FR]


def compute_score(question_tokens: List[str], text: str) -> float:
    """Score = nb tokens question trouvés dans text / nb tokens question."""
    if not question_tokens:
        return 0.0
    text_set = set(tokenize(text))
    if not text_set:
        return 0.0
    overlap = sum(1 for t in question_tokens if t in text_set)
    return overlap / len(question_tokens)


def extract_excerpt(
    content: str,
    question_tokens: List[str],
    max_lines: int = MAX_EXCERPT_LINES,
) -> str:
    """Retourne les lignes les plus pertinentes du document."""
    lines = [ln.strip() for ln in content.splitlines() if ln.strip()]
    if not lines:
        return ""

    scored = [(compute_score(question_tokens, ln), ln) for ln in lines]
    scored = [(s, ln) for s, ln in scored if s > 0.0]

    if not scored:
        return "\n".join(lines[:max_lines])

    scored.sort(key=lambda x: x[0], reverse=True)
    return "\n".join(ln for _, ln in scored[:max_lines])


# ---------------------------------------------------------------------------
# Chargement des documents
# ---------------------------------------------------------------------------

def load_documents() -> None:
    """Charge les .txt de data/tenantA/ et data/tenantB/ en mémoire."""
    global DOCUMENTS_BY_TENANT
    DOCUMENTS_BY_TENANT = {}

    if not DATA_ROOT.exists():
        logger.warning("Dossier data/ introuvable : %s", DATA_ROOT)
        return

    for tenant_id in ("tenantA", "tenantB"):
        tenant_dir = DATA_ROOT / tenant_id
        if not tenant_dir.is_dir():
            logger.warning("Dossier %s introuvable.", tenant_dir)
            DOCUMENTS_BY_TENANT[tenant_id] = []
            continue

        docs: List[Document] = []
        for p in sorted(tenant_dir.glob("*.txt")):
            try:
                content = p.read_text(encoding="utf-8", errors="ignore")
            except Exception as exc:
                logger.error("Lecture impossible %s : %s", p, exc)
                continue
            docs.append(Document(
                doc_id=p.name,
                tenant_id=tenant_id,
                title=p.name,
                path=str(p),
                content=content,
            ))

        DOCUMENTS_BY_TENANT[tenant_id] = docs
        logger.info("Chargé %d documents pour %s", len(docs), tenant_id)

    logger.info("Chargement terminé.")


# ---------------------------------------------------------------------------
# Dépendance FastAPI — extraction du tenant
# ---------------------------------------------------------------------------

async def get_tenant_id(request: Request) -> str:
    """Lit X-API-KEY → tenant_id. 401 si absent ou invalide."""
    api_key = request.headers.get("X-API-KEY")
    if not api_key:
        raise HTTPException(status_code=401, detail="Header X-API-KEY manquant.")
    tenant_id = TENANT_API_KEYS.get(api_key)
    if tenant_id is None:
        raise HTTPException(status_code=401, detail="Clé API invalide.")
    return tenant_id


# ---------------------------------------------------------------------------
# Application FastAPI
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Mini RAG multi-tenant",
    version="1.0.0",
    description="API SaaS avec séparation stricte des données par X-API-KEY.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def startup() -> None:
    load_documents()


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

NO_ANSWER = "Aucune réponse possible pour ce client avec les documents disponibles."


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/documents")
async def list_documents(tenant_id: str = Depends(get_tenant_id)):
    """Liste les documents du tenant connecté."""
    docs = DOCUMENTS_BY_TENANT.get(tenant_id, [])
    return {
        "tenant_id": tenant_id,
        "count": len(docs),
        "documents": [{"doc_id": d.doc_id, "title": d.title} for d in docs],
    }


@app.post("/ask", response_model=AskResponse)
async def ask(
    payload: AskRequest,
    tenant_id: str = Depends(get_tenant_id),
) -> AskResponse:
    """Recherche bag-of-words strictement filtrée par tenant."""

    question = payload.question.strip()
    top_k = payload.top_k
    q_tokens = tokenize(question)

    # Pas de tokens utiles
    if not q_tokens:
        return AskResponse(tenant_id=tenant_id, answer=NO_ANSWER, sources=[])

    # Docs du tenant uniquement (isolation stricte)
    tenant_docs = DOCUMENTS_BY_TENANT.get(tenant_id, [])
    if not tenant_docs:
        logger.info("Aucun document pour %s.", tenant_id)
        return AskResponse(tenant_id=tenant_id, answer=NO_ANSWER, sources=[])

    # Scoring
    scored: List[Tuple[float, Document]] = []
    for doc in tenant_docs:
        s = compute_score(q_tokens, doc.content)
        if s >= MIN_SCORE:
            scored.append((s, doc))

    if not scored:
        logger.info("Aucun doc pertinent (score < %.2f) pour %s.", MIN_SCORE, tenant_id)
        return AskResponse(tenant_id=tenant_id, answer=NO_ANSWER, sources=[])

    scored.sort(key=lambda x: x[0], reverse=True)
    top = scored[:top_k]

    logger.info(
        "tenant=%s question=%r best_score=%.3f nb_results=%d",
        tenant_id, question, top[0][0], len(top),
    )

    # Construction réponse extractive + sources
    sources: List[Source] = []
    answer_parts: List[str] = []

    for score, doc in top:
        excerpt = extract_excerpt(doc.content, q_tokens)
        sources.append(Source(
            doc_id=doc.doc_id,
            title=doc.title,
            path=doc.path,
            score=round(score, 3),
            excerpt=excerpt,
        ))
        if excerpt:
            answer_parts.append(excerpt)

    if not answer_parts:
        return AskResponse(tenant_id=tenant_id, answer=NO_ANSWER, sources=[])

    return AskResponse(
        tenant_id=tenant_id,
        answer="\n\n".join(answer_parts),
        sources=sources,
    )