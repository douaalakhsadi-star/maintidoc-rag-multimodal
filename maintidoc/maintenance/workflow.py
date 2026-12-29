"""Graphe explicite de maintenance ; les services injectes portent les autorisations.

Ce module seul ne remplace pas le serveur MCP ni l'interface existante.
Le service de creation doit verifier l'utilisateur et le jeton cote serveur.
"""

from collections.abc import Callable
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt


class MaintenanceState(TypedDict, total=False):
    equipment_id: str
    user_id: str
    request: str
    history: dict
    open_tickets: dict
    draft: dict
    decision: dict
    ticket: dict
    status: str


def build_workflow(
    *,
    get_history: Callable,
    get_open_tickets: Callable,
    prepare_draft: Callable,
    create_approved_ticket: Callable,
    checkpointer: Any,
):
    """Construit un graphe synchrone sauvegardant la pause d'approbation.

    Les callbacks recoivent l'etat et doivent utiliser des services de confiance.
    create_approved_ticket doit etre idempotent : une reprise peut etre rejouee.
    decision ne constitue pas une preuve d'identite ni une autorisation serveur.
    """

    def history(state):
        return {"history": get_history(state), "status": "consultation"}

    def open_tickets(state):
        return {"open_tickets": get_open_tickets(state)}

    def draft(state):
        value = prepare_draft(state)
        return {"draft": value, "status": "pending_human_approval"}

    def approval(state):
        # Pas d'effet de bord avant interrupt : ce noeud recommence a la reprise.
        decision = interrupt(
            {
                "kind": "maintenance_ticket_approval",
                "user_id": state["user_id"],
                "draft": state["draft"],
                "notice": "Relire ce contenu exact. Aucun ticket cree avant confirmation.",
            }
        )
        if not isinstance(decision, dict) or type(decision.get("approved")) is not bool:
            raise ValueError(
                "Une decision explicite approved=true ou false est requise."
            )
        return {"decision": decision}

    def route(state):
        return "create_ticket" if state["decision"]["approved"] else "reject"

    def create(state):
        # La verification du jeton, du contenu et du proprietaire appartient
        # obligatoirement au serveur, pas a la seule condition ci-dessus.
        return {"ticket": create_approved_ticket(state), "status": "created_demo"}

    def reject(state):
        return {"status": "rejected"}

    graph = StateGraph(MaintenanceState)
    for name, node in (
        ("get_history", history),
        ("get_open_tickets", open_tickets),
        ("prepare_draft", draft),
        ("human_approval", approval),
        ("create_ticket", create),
        ("reject", reject),
    ):
        graph.add_node(name, node)
    graph.add_edge(START, "get_history")
    graph.add_edge("get_history", "get_open_tickets")
    graph.add_edge("get_open_tickets", "prepare_draft")
    graph.add_edge("prepare_draft", "human_approval")
    graph.add_conditional_edges(
        "human_approval", route, {"create_ticket": "create_ticket", "reject": "reject"}
    )
    graph.add_edge("create_ticket", END)
    graph.add_edge("reject", END)
    return graph.compile(checkpointer=checkpointer)
