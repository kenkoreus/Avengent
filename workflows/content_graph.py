from langgraph.graph import END, START, StateGraph

from core.routing import CONTENT_ROUTES as routes
from core.state import VideoState


def content_graph(step):
    """A phase is the replay boundary. Keep intermediate responses out of the saver."""
    builder = StateGraph(VideoState)

    def operation(name):
        async def run(state):
            if step is None or state["task_id"] != step.job["task_id"]:
                raise RuntimeError("Unleased content node")
            await step.run_node(name)
            return {"step": name, "failed": bool(step.error)}

        return run

    for name in ("researcher", "refiner", "writer", "critic"):
        builder.add_node(name, operation(name))
    builder.add_conditional_edges(START, lambda s: routes[s["phase"]], list(routes.values()))
    builder.add_edge("researcher", END)

    def after(next_node):
        return lambda state: END if state["failed"] else next_node

    for name, following in (("refiner", "writer"), ("writer", "critic")):
        builder.add_conditional_edges(name, after(following), [END, following])
    builder.add_edge("critic", END)
    # Inherit the parent saver, with a distinct subgraph namespace per invocation.
    return builder.compile()
