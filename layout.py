"""
layout.py - calculates canvas positions for the graph.

Each topic is placed in a layer equal to its longest-path depth from a
root, so every topic appears below all of its prerequisites. Layers are
spread evenly down the canvas and nodes evenly across each layer, with
the whole drawing centred so it fits without scrolling.
"""

from __future__ import annotations

NODE_W, NODE_H = 150, 56
MARGIN_Y = 55
MARGIN_X = 100          # at least NODE_W / 2, so edge nodes are not clipped
MIN_NODE_GAP_X = 190    # minimum centre-to-centre distance within a layer


def calculate_layout(node_ids, graph, canvas_w=800, canvas_h=600) -> dict[str, tuple[float, float]]:
    """Returns {topic_id: (x, y)} for every id in node_ids."""
    node_ids = list(node_ids)
    if not node_ids:
        return {}

    depth: dict[str, int] = {}

    def compute_depth(node: str) -> int:
        """Longest-path depth, memoised in `depth`."""
        if node not in depth:
            parents = [p for p in graph.get_parents(node) if p in node_ids]
            depth[node] = 1 + max(compute_depth(p) for p in parents) if parents else 0
        return depth[node]

    layers: dict[int, list[str]] = {}
    for node in node_ids:
        layers.setdefault(compute_depth(node), []).append(node)
    for layer in layers.values():
        layer.sort()

    num_layers = max(layers) + 1
    usable_w = max(canvas_w - 2 * MARGIN_X, 100)
    usable_h = max(canvas_h - 2 * MARGIN_Y, 100)

    if num_layers == 1:
        layer_y = {0: canvas_h / 2}
    else:
        step_y = usable_h / (num_layers - 1)
        layer_y = {d: MARGIN_Y + d * step_y for d in range(num_layers)}

    positions = {}
    for d, layer in layers.items():
        if len(layer) == 1:
            xs = [canvas_w / 2]
        else:
            # Spread across the usable width, but never closer than
            # MIN_NODE_GAP_X; a crowded row is allowed to grow wider.
            step_x = max(usable_w / (len(layer) - 1), MIN_NODE_GAP_X)
            row_start = (canvas_w - step_x * (len(layer) - 1)) / 2
            xs = [row_start + i * step_x for i in range(len(layer))]
        for node_id, x in zip(layer, xs):
            positions[node_id] = (x, layer_y[d])
    return positions
