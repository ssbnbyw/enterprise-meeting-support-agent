import operator
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph


class ConversationState(TypedDict, total=False):
    tenant_id: str
    conversation_id: str
    history: Annotated[list[str], operator.add]


def compile_conversation_graph(checkpointer):
    builder = StateGraph(ConversationState)
    builder.add_node("save_turn", lambda _state: {})
    builder.add_edge(START, "save_turn")
    builder.add_edge("save_turn", END)
    return builder.compile(checkpointer=checkpointer)
