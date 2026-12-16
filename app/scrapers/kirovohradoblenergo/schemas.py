from pydantic import BaseModel, TypeAdapter


class QueueGraph(BaseModel):
    times: dict[str, str]


class GraphsResponse(BaseModel):
    """Графіки, що діють сьогодні: черга -> півгодини («00:00») -> значення."""

    success: bool
    data: dict[str, QueueGraph]


GRAPHS_ADAPTER = TypeAdapter(GraphsResponse)
