"""
layout.py - calculates where each topic and edge is drawn on the canvas.

Layered graph drawing in four steps:
  1. Layering: each topic's layer is its longest-path depth from a root,
     so every topic is drawn below all of its prerequisites.
  2. Placeholders: an edge that skips layers gets a placeholder point in
     every layer it passes through, so it is routed through a gap
     instead of being drawn behind the topics in between.
  3. Ordering: each layer is repeatedly reordered so every item sits
     near the average position of its neighbours in the next layer (the
     barycentre heuristic), then neighbouring items are swapped wherever
     that removes a crossing. Finding the fewest possible crossings is
     NP-hard, so this heuristic aims for few, not necessarily the fewest.
  4. Coordinates: topics are pulled towards the average x of their
     neighbours and placeholders onto the straight line their edge
     would take, without overlapping; then the drawing is centred.
Long edges are drawn as smooth curves through their placeholders.

Placeholders are stored as (parent_id, child_id, layer) tuples; real
topics are stored as their id strings.
"""

from __future__ import annotations

NODE_W, NODE_H = 150, 56

MARGIN_X = 20
MARGIN_Y = 55
# Half of the horizontal space an item needs, preferred and minimum.
NODE_HALF_SPACE, NODE_HALF_SPACE_MIN = 100, 82
PLACEHOLDER_HALF_SPACE, PLACEHOLDER_HALF_SPACE_MIN = 40, 25
MAX_STRETCH = 1.5        # how far a narrow drawing may be spread out
ORDERING_SWEEPS = 4
POSITIONING_PASSES = 4


def is_placeholder(item) -> bool:
    return isinstance(item, tuple)


# ----------------------------------------------------------------------
# Step 1: layering
# ----------------------------------------------------------------------

def assign_layers(node_ids: set[str], graph) -> dict[str, int]:
    """Returns each topic's longest-path depth from a root (memoised DFS)."""
    depth: dict[str, int] = {}

    def compute_depth(node: str) -> int:
        if node not in depth:
            parents = [p for p in graph.get_parents(node) if p in node_ids]
            depth[node] = 1 + max(compute_depth(p) for p in parents) if parents else 0
        return depth[node]

    for node in node_ids:
        compute_depth(node)
    return depth


# ----------------------------------------------------------------------
# Step 2: placeholders for long edges
# ----------------------------------------------------------------------

def build_layers(node_ids: set[str], edges: list[tuple[str, str]], depth: dict[str, int]):
    """
    Returns (layers, upper, lower, routes):
      layers : {layer: [item, ...]}
      upper  : {item: [neighbours in the layer above]}
      lower  : {item: [neighbours in the layer below]}
      routes : {(parent, child): [placeholder, ...]} for every edge
    """
    layers: dict[int, list] = {d: [] for d in range(max(depth.values()) + 1)}
    for node in sorted(node_ids):
        layers[depth[node]].append(node)

    upper = {node: [] for node in node_ids}
    lower = {node: [] for node in node_ids}
    routes = {}
    for parent, child in sorted(edges):
        placeholders = [(parent, child, d) for d in range(depth[parent] + 1, depth[child])]
        for placeholder in placeholders:
            layers[placeholder[2]].append(placeholder)
            upper[placeholder], lower[placeholder] = [], []
        chain = [parent] + placeholders + [child]
        for above, below in zip(chain, chain[1:]):
            lower[above].append(below)
            upper[below].append(above)
        routes[(parent, child)] = placeholders
    return layers, upper, lower, routes


# ----------------------------------------------------------------------
# Step 3: crossing reduction
# ----------------------------------------------------------------------

def count_crossings(layers: dict[int, list], lower: dict) -> int:
    """Counts pairs of edges that cross between each pair of adjacent layers."""
    total = 0
    for d in range(len(layers) - 1):
        position_above = {item: i for i, item in enumerate(layers[d])}
        position_below = {item: i for i, item in enumerate(layers[d + 1])}
        segments = [(position_above[a], position_below[b])
                    for a in layers[d] for b in lower[a]]
        for i, (a1, b1) in enumerate(segments):
            for a2, b2 in segments[i + 1:]:
                if (a1 - a2) * (b1 - b2) < 0:
                    total += 1
    return total


def reorder_by_barycentre(layer: list, neighbours: dict, adjacent_layer: list) -> list:
    """Sorts a layer by the average position of each item's neighbours."""
    position = {item: i for i, item in enumerate(adjacent_layer)}

    def barycentre(index_and_item):
        index, item = index_and_item
        linked = [position[n] for n in neighbours[item]]
        return sum(linked) / len(linked) if linked else index

    return [item for _, item in sorted(enumerate(layer), key=barycentre)]


def swap_neighbours(layers: dict[int, list], lower: dict) -> dict[int, list]:
    """
    Refines an ordering by swapping side-by-side items whenever that
    lowers the crossing count, until no swap helps. The barycentre
    sweeps can stall when two items have the same average position;
    this step fixes those cases. It always ends, because every accepted
    swap strictly reduces the number of crossings.
    """
    crossings = count_crossings(layers, lower)
    improved = True
    while improved:
        improved = False
        for items in layers.values():
            for i in range(len(items) - 1):
                items[i], items[i + 1] = items[i + 1], items[i]
                new_crossings = count_crossings(layers, lower)
                if new_crossings < crossings:
                    crossings, improved = new_crossings, True
                else:
                    items[i], items[i + 1] = items[i + 1], items[i]
    return layers


def sweep_and_refine(layers: dict[int, list], upper: dict, lower: dict) -> dict[int, list]:
    """Alternates downward and upward barycentre sweeps, keeping the best ordering."""
    best = {d: list(items) for d, items in layers.items()}
    best_crossings = count_crossings(best, lower)
    current = {d: list(items) for d, items in layers.items()}

    for _ in range(ORDERING_SWEEPS):
        for d in range(1, len(current)):
            current[d] = reorder_by_barycentre(current[d], upper, current[d - 1])
        for d in range(len(current) - 2, -1, -1):
            current[d] = reorder_by_barycentre(current[d], lower, current[d + 1])
        crossings = count_crossings(current, lower)
        if crossings < best_crossings:
            best = {d: list(items) for d, items in current.items()}
            best_crossings = crossings
    return swap_neighbours(best, lower)


def order_layers(layers: dict[int, list], upper: dict, lower: dict) -> dict[int, list]:
    """
    The result of a heuristic depends on where it starts, so the sweeps
    are run from the initial order and from its mirror image, and the
    ordering with fewer crossings is kept.
    """
    forwards = sweep_and_refine(layers, upper, lower)
    mirrored = sweep_and_refine({d: items[::-1] for d, items in layers.items()}, upper, lower)
    if count_crossings(mirrored, lower) < count_crossings(forwards, lower):
        return mirrored
    return forwards


# ----------------------------------------------------------------------
# Step 4: coordinates
# ----------------------------------------------------------------------

def place_layer(items: list, desired: list[float], half_space) -> list[float]:
    """
    Puts each item as close as possible to its desired x while keeping
    the layer's order and minimum spacing. Placing left-to-right pushes
    items right and right-to-left pushes them left, so the two results
    are averaged.
    """
    gaps = [half_space(a) + half_space(b) for a, b in zip(items, items[1:])]
    from_left = list(desired)
    for i in range(1, len(items)):
        from_left[i] = max(desired[i], from_left[i - 1] + gaps[i - 1])
    from_right = list(desired)
    for i in range(len(items) - 2, -1, -1):
        from_right[i] = min(desired[i], from_right[i + 1] - gaps[i])
    return [(left + right) / 2 for left, right in zip(from_left, from_right)]


def assign_x(layers: dict[int, list], upper: dict, lower: dict, depth: dict[str, int],
             node_half: float, placeholder_half: float, max_span: float) -> dict:
    """
    Returns an x coordinate (centred on 0) for every item. Topics are
    pulled towards the average x of their neighbours; placeholders are
    pulled onto the straight line between their edge's two topics, so
    long edges stay as straight as possible. If the drawing is wider
    than max_span, it is squeezed towards the centre as far as the
    minimum spacing allows.
    """
    def half_space(item):
        return placeholder_half if is_placeholder(item) else node_half

    x = {}
    for items in layers.values():
        x.update(zip(items, place_layer(items, [0.0] * len(items), half_space)))

    def realign(d, neighbours):
        items = layers[d]
        desired = []
        for item in items:
            if is_placeholder(item):
                parent, child, layer = item
                fraction = (layer - depth[parent]) / (depth[child] - depth[parent])
                desired.append(x[parent] + (x[child] - x[parent]) * fraction)
            elif neighbours[item]:
                desired.append(sum(x[n] for n in neighbours[item]) / len(neighbours[item]))
            else:
                desired.append(x[item])
        x.update(zip(items, place_layer(items, desired, half_space)))

    for _ in range(POSITIONING_PASSES):
        for d in range(1, len(layers)):              # downward: follow prerequisites
            realign(d, upper)
        for d in range(len(layers) - 2, -1, -1):     # upward: follow dependent topics
            realign(d, lower)

    span = max(x.values()) - min(x.values())
    if span > max_span:
        scale = max_span / span
        for items in layers.values():
            x.update(zip(items, place_layer(items, [x[i] * scale for i in items], half_space)))

    centre = (min(x.values()) + max(x.values())) / 2
    return {item: value - centre for item, value in x.items()}


def calculate_layout(node_ids, graph, canvas_w=800, canvas_h=600):
    """
    Returns (positions, routes):
      positions : {topic_id: (x, y)} for every id in node_ids
      routes    : {(parent_id, child_id): [(x, y), ...]} the points each
                  edge passes through between its two topics (empty for
                  edges between adjacent layers)
    """
    node_ids = set(node_ids)
    if not node_ids:
        return {}, {}
    edges = [(p, c) for c in node_ids for p in graph.get_parents(c) if p in node_ids]

    depth = assign_layers(node_ids, graph)
    layers, upper, lower, routes = build_layers(node_ids, edges, depth)
    layers = order_layers(layers, upper, lower)

    # Use comfortable spacing if it fits the canvas, otherwise the minimum.
    usable_span = max(canvas_w - 2 * MARGIN_X - NODE_W, 0)
    for node_half, placeholder_half in [(NODE_HALF_SPACE, PLACEHOLDER_HALF_SPACE),
                                        (NODE_HALF_SPACE_MIN, PLACEHOLDER_HALF_SPACE_MIN)]:
        x = assign_x(layers, upper, lower, depth, node_half, placeholder_half, usable_span)
        span = max(x.values()) - min(x.values())
        if span <= usable_span:
            break
    if 0 < span < usable_span:
        stretch = min(MAX_STRETCH, usable_span / span)
        x = {item: value * stretch for item, value in x.items()}

    num_layers = len(layers)
    if num_layers == 1:
        layer_y = [canvas_h / 2]
    else:
        step_y = max(canvas_h - 2 * MARGIN_Y, 100) / (num_layers - 1)
        layer_y = [MARGIN_Y + d * step_y for d in range(num_layers)]

    def point(item, d):
        return (canvas_w / 2 + x[item], layer_y[d])

    positions = {node: point(node, depth[node]) for node in node_ids}
    routes = {edge: [point(placeholder, placeholder[2]) for placeholder in placeholders]
              for edge, placeholders in routes.items()}
    return positions, routes


def edge_points(start: tuple[float, float], end: tuple[float, float],
                route: list[tuple[float, float]], steps: int = 12) -> list[tuple[float, float]]:
    """
    Points for drawing one edge, from the bottom of its parent to the top
    of its child. A long edge is drawn as a Catmull-Rom spline: a smooth
    curve that passes exactly through each of its placeholder points, so
    it always goes through the gaps reserved for it.
    """
    points = [(start[0], start[1] + NODE_H / 2)] + list(route) + [(end[0], end[1] - NODE_H / 2)]
    if len(points) == 2:
        return points

    padded = [points[0]] + points + [points[-1]]
    curve = [points[0]]
    for p0, p1, p2, p3 in zip(padded, padded[1:], padded[2:], padded[3:]):
        for i in range(1, steps + 1):
            t = i / steps
            curve.append(tuple(
                0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t ** 2
                       + (3 * b - a - 3 * c + d) * t ** 3)
                for a, b, c, d in zip(p0, p1, p2, p3)))
    return curve
