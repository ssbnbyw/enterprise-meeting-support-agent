from langgraph.checkpoint.memory import MemorySaver

from app.workflow.conversation import compile_conversation_graph


def test_conversation_checkpoint_appends_turns_and_isolates_tenants() -> None:
    graph = compile_conversation_graph(MemorySaver())
    northstar = {"configurable": {"thread_id": "tenant-northstar:conversation-1"}}
    lakeside = {"configurable": {"thread_id": "tenant-lakeside:conversation-1"}}
    graph.invoke({"tenant_id": "tenant-northstar", "conversation_id": "conversation-1", "history": ["第一轮"]}, northstar)
    graph.invoke({"tenant_id": "tenant-northstar", "conversation_id": "conversation-1", "history": ["第二轮"]}, northstar)
    graph.invoke({"tenant_id": "tenant-lakeside", "conversation_id": "conversation-1", "history": ["另一租户"]}, lakeside)
    assert graph.get_state(northstar).values["history"] == ["第一轮", "第二轮"]
    assert graph.get_state(lakeside).values["history"] == ["另一租户"]
