"""
Interface Gradio pour le Mini RAG multi-tenant.

Lancement :
    python ui.py

Pré-requis : le backend FastAPI doit tourner sur http://127.0.0.1:8000
"""

import requests
import gradio as gr

API_BASE = "http://127.0.0.1:8000"

CLIENTS = {
    "🏢 Client A": "tenantA_key",
    "🏭 Client B": "tenantB_key",
}


def check_api_status():
    """Vérifie si l'API backend est accessible."""
    try:
        r = requests.get(f"{API_BASE}/health", timeout=3)
        if r.status_code == 200:
            return "🟢 API connectée"
        return "🟡 API répond mais statut inattendu"
    except requests.ConnectionError:
        return "🔴 API non disponible — lancez : uvicorn api:app --reload"


def list_tenant_docs(client_label: str):
    """Liste les documents du tenant sélectionné."""
    api_key = CLIENTS.get(client_label)
    if not api_key:
        return "❌ Client inconnu."

    try:
        r = requests.get(f"{API_BASE}/documents", headers={"X-API-KEY": api_key}, timeout=5)
    except requests.ConnectionError:
        return "🔴 Impossible de joindre l'API."

    if r.status_code != 200:
        return f"❌ Erreur ({r.status_code})"

    data = r.json()
    docs = data.get("documents", [])
    if not docs:
        return "📭 Aucun document pour ce client."

    lines = [f"📂 **{data['tenant_id']}** — {data['count']} document(s)\n"]
    for d in docs:
        lines.append(f"- 📄 `{d['title']}`")
    return "\n".join(lines)


def ask_question(client_label: str, question: str, top_k: int):
    """Envoie la question à l'API avec le bon header X-API-KEY."""
    if not question or not question.strip():
        return (
            "⚠️ **Veuillez saisir une question.**\n\n"
            "Exemples :\n"
            "- *Quel est le délai pour l'accusé de réception ?*\n"
            "- *Quel est l'email pour déclarer un sinistre ?*",
            "",
        )

    api_key = CLIENTS.get(client_label)
    if not api_key:
        return "❌ Client inconnu.", ""

    headers = {"X-API-KEY": api_key}
    payload = {"question": question.strip(), "top_k": int(top_k)}

    try:
        resp = requests.post(f"{API_BASE}/ask", json=payload, headers=headers, timeout=10)
    except requests.ConnectionError:
        return (
            "🔴 **Impossible de joindre l'API.**\n\n"
            "Assurez-vous que le backend tourne :\n"
            "```\nuvicorn api:app --reload\n```",
            "",
        )

    if resp.status_code == 401:
        return "🔒 **Clé API invalide.** Vérifiez votre sélection de client.", ""
    if resp.status_code != 200:
        return f"❌ **Erreur API** ({resp.status_code}): {resp.text}", ""

    data = resp.json()
    answer = data.get("answer", "")
    sources = data.get("sources", [])
    tenant = data.get("tenant_id", "?")

    # Formater la réponse
    if not sources:
        answer_md = (
            f"**🏢 Tenant : `{tenant}`**\n\n"
            "---\n\n"
            "🚫 **Aucune réponse possible pour ce client.**\n\n"
            "Les documents de ce client ne contiennent pas "
            "d'information pertinente pour cette question.\n\n"
            "> 💡 *Essayez de reformuler ou changez de client.*"
        )
        sources_md = "📭 Aucune source trouvée."
    else:
        answer_md = (
            f"**🏢 Tenant : `{tenant}`**\n\n"
            "---\n\n"
            f"✅ **Réponse (extraite des documents) :**\n\n{answer}"
        )
        sources_md = ""
        for i, s in enumerate(sources, 1):
            score_pct = int(s["score"] * 100)
            bar = "🟩" * (score_pct // 10) + "⬜" * (10 - score_pct // 10)
            sources_md += f"### 📄 Source {i} — `{s['title']}`\n"
            sources_md += f"- **Pertinence** : {bar} {score_pct}%\n"
            sources_md += f"- **Fichier** : `{s['path']}`\n"
            sources_md += f"- **Extrait** :\n\n> {s['excerpt']}\n\n---\n\n"

    return answer_md, sources_md


# ---------------------------------------------------------------------------
# Interface Gradio
# ---------------------------------------------------------------------------

demo = gr.Blocks(title="Mini RAG multi-tenant")

with demo:

    gr.Markdown(
        """
        # 🔐 Mini RAG Multi-Tenant

        **Application de recherche documentaire avec séparation stricte des données.**

        Chaque client (A ou B) ne peut accéder qu'à **ses propres documents**.
        L'isolation est assurée par le header HTTP `X-API-KEY` — le tenant n'est jamais dans le body.

        ---

        ### 📖 Comment utiliser cette interface

        1. **Choisissez un client** (A ou B) dans le panneau de droite
        2. **Tapez votre question** dans le champ de texte
        3. **Cliquez sur "🔍 Rechercher"** pour obtenir une réponse
        4. La réponse et les sources s'affichent en dessous

        > 💡 Testez la même question avec Client A puis Client B pour voir la séparation !
        """
    )

    # Statut API
    with gr.Row():
        status_display = gr.Markdown(value=check_api_status())
        refresh_btn = gr.Button("🔄 Rafraîchir statut API", size="sm")
        refresh_btn.click(fn=check_api_status, outputs=status_display)

    gr.Markdown("---")

    # Formulaire principal
    with gr.Row():
        with gr.Column(scale=2):
            question = gr.Textbox(
                label="💬 Votre question",
                placeholder="Ex : Quel est le délai pour l'accusé de réception ?",
                lines=3,
                info="Posez une question sur les documents du client sélectionné.",
            )
            gr.Markdown(
                """
                **💡 Exemples de questions à essayer :**
                - *Quel est le délai pour l'accusé de réception ?* (→ Client A uniquement)
                - *Dans quel délai doit-on déclarer un sinistre ?* (→ Client B uniquement)
                - *Quel est l'email pour déclarer un sinistre ?* (→ A et B ont des emails différents)
                - *Quelles sont les exclusions ?* (→ différentes selon le client)
                """
            )

        with gr.Column(scale=1):
            client = gr.Radio(
                choices=["🏢 Client A", "🏭 Client B"],
                value="🏢 Client A",
                label="🏢 Sélection du client",
                info="Le client détermine quel header X-API-KEY est envoyé.",
            )
            top_k = gr.Slider(
                minimum=1, maximum=5, value=3, step=1,
                label="📊 Nombre de résultats",
                info="Combien de documents pertinents afficher.",
            )
            docs_display = gr.Markdown(
                value=list_tenant_docs("🏢 Client A"),
                label="Documents disponibles",
            )
            client.change(fn=list_tenant_docs, inputs=client, outputs=docs_display)

    with gr.Row():
        btn = gr.Button("🔍 Rechercher", variant="primary", size="lg")
        clear_btn = gr.Button("🗑️ Effacer", size="lg")

    gr.Markdown("---")

    # Résultats
    with gr.Row():
        with gr.Column():
            gr.Markdown("### 💬 Réponse")
            answer_output = gr.Markdown()
        with gr.Column():
            gr.Markdown("### 📚 Sources")
            sources_output = gr.Markdown()

    btn.click(
        fn=ask_question,
        inputs=[client, question, top_k],
        outputs=[answer_output, sources_output],
    )

    clear_btn.click(
        fn=lambda: ("", "", ""),
        outputs=[question, answer_output, sources_output],
    )

    gr.Markdown(
        """
        ---
        <center>

        🛡️ **Garanties de sécurité** :
        Isolation stricte par `X-API-KEY` •
        Pas d'invention d'information •
        Sources obligatoires •
        Gestion du cas « aucune réponse possible »

        </center>
        """
    )

if __name__ == "__main__":
    demo.launch(server_name="0.0.0.0", server_port=7860)