from __future__ import annotations

import math

from frontend.components.code_graph import graph_figure


def test_graph_figure_handles_zero_weight_edges() -> None:
    graph = {
        "level": "file",
        "nodes": [
            {"id": "src/a.py", "label": "a.py", "group": "src", "language": "python", "in": 0, "out": 0, "symbols": 0},
            {"id": "src/b.py", "label": "b.py", "group": "src", "language": "python", "in": 0, "out": 0, "symbols": 0},
        ],
        "edges": [{"source": "src/a.py", "target": "src/b.py", "weight": 0}],
    }

    figure = graph_figure(graph)

    marker_traces = [trace for trace in figure.data if trace.mode == "markers+text"]
    assert marker_traces
    assert all(math.isfinite(size) for trace in marker_traces for size in trace.marker.size)
