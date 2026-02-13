# 🔐 Mini RAG Multi-Tenant

API SaaS avec **séparation stricte des données** par client via header HTTP `X-API-KEY`.

---

## 📁 Structure du projet

```
├── api.py                     # Backend FastAPI
├── ui.py                      # Interface Gradio
├── tests/
│   ├── __init__.py
│   └── test_api.py            # Tests anti-fuite (pytest)
├── data/
│   ├── tenantA/               # Documents client A
│   └── tenantB/               # Documents client B
├── requirements.txt
└── README.md
```

---

## ⚙️ Installation

```bash
python -m venv .venv
source .venv/bin/activate       # macOS/Linux
# .venv\Scripts\activate        # Windows

pip install -r requirements.txt
```

---

## 🚀 Lancer le backend

```bash
uvicorn api:app --reload
```

L'API est disponible sur :
- http://127.0.0.1:8000/docs (Swagger UI)
- http://127.0.0.1:8000/health

---

## 🎨 Lancer l'interface

Dans un **second terminal** :

```bash
python ui.py
```

Ouvre http://127.0.0.1:7860 dans le navigateur.

L'interface permet de :
- Choisir Client A ou Client B (détermine le header `X-API-KEY`)
- Poser une question
- Voir la réponse + les sources
- Constater "Aucune réponse possible" quand les docs du client ne contiennent pas l'info

---

## 🧪 Tester la séparation client A / client B

### Via curl

**Client A** — question sur la résiliation (réponse attendue : oui, avec sources) :

```bash
curl -s -X POST http://127.0.0.1:8000/ask \
  -H "Content-Type: application/json" \
  -H "X-API-KEY: tenantA_key" \
  -d '{"question": "Quel est le délai pour l accusé de réception ?", "top_k": 3}' | python -m json.tool
```

**Client B** — même question (réponse attendue : "Aucune réponse possible…") :

```bash
curl -s -X POST http://127.0.0.1:8000/ask \
  -H "Content-Type: application/json" \
  -H "X-API-KEY: tenantB_key" \
  -d '{"question": "Quel est le délai pour l accusé de réception ?", "top_k": 3}' | python -m json.tool
```

**Clé invalide** (réponse attendue : 401) :

```bash
curl -i -X POST http://127.0.0.1:8000/ask \
  -H "Content-Type: application/json" \
  -H "X-API-KEY: fake_key" \
  -d '{"question": "test"}'
```

### Via pytest

```bash
pytest -q
```

---

## 🏗️ Approche technique

### Séparation des données (anti-fuite)
- Chaque requête passe par une **dépendance FastAPI** (`get_tenant_id`) qui extrait `X-API-KEY` du header.
- Le mapping `tenantA_key → tenantA` / `tenantB_key → tenantB` est géré côté serveur.
- **Le tenant n'est jamais envoyé dans le body JSON.**
- Avant tout scoring, les documents sont **filtrés strictement par tenant_id**.
- Les sources renvoyées ne peuvent contenir que des documents du tenant connecté.

### Recherche (Bag-of-Words + stopwords)
- Tokenisation simple (regex `\w+`) avec suppression des stopwords français et tokens < 3 caractères.
- Score = (nb mots question trouvés dans le doc) / (nb mots question).
- Si le meilleur score est inférieur à `MIN_SCORE` → réponse "impossible" + sources vides.
- La réponse est **strictement extractive** : uniquement des phrases issues des documents.

### Cas "aucune réponse possible"
- Si aucun document ne dépasse le seuil, l'API retourne :
  - `answer` : message explicite
  - `sources` : liste vide
- Aucune information n'est inventée.

### Interface
- **Gradio** (légère, moderne, pas de dépendance pyarrow).
- Le choix Client A / Client B ne modifie que le header HTTP envoyé.

## 📸 Démonstration

### Tests automatiques (10/10)
![Tests](screenshots/tests_passed.png)

### Client A — réponse avec sources
![Client A](screenshots/client_a_reponse.png)

### Client B — aucune réponse possible (séparation OK)
![Client B](screenshots/client_b_impossible.png)