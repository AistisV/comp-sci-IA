NODE_W, NODE_H = 170, 64
MARGIN_Y = 55
MARGIN_X = 100
MIN_NODE_GAP_X = 215


def compute_depth(node: str, node_ids: list, graph, depth: dict) -> int:
    if node in depth:
        return depth[node]

    deepest_parent = -1
    for parent in graph.get_parents(node):
        if parent in node_ids:
            parent_depth = compute_depth(parent, node_ids, graph, depth)
            if parent_depth > deepest_parent:
                deepest_parent = parent_depth

    depth[node] = deepest_parent + 1
    return depth[node]


def calculate_layout(node_ids, graph, canvas_w=800, canvas_h=600) -> dict:
    node_ids = list(node_ids)
    if len(node_ids) == 0:
        return {}

    depth = {}
    layers = {}
    for node in node_ids:
        d = compute_depth(node, node_ids, graph, depth)
        if d not in layers:
            layers[d] = []
        layers[d].append(node)
    for layer in layers.values():
        layer.sort()
    order_layers(layers, graph.transitive_reduction(set(node_ids)))

    num_layers = max(layers) + 1
    usable_w = max(canvas_w - 2 * MARGIN_X, 100)
    usable_h = max(canvas_h - 2 * MARGIN_Y, 100)

    layer_y = {}
    if num_layers == 1:
        layer_y[0] = canvas_h / 2
    else:
        step_y = usable_h / (num_layers - 1)
        for d in range(num_layers):
            layer_y[d] = MARGIN_Y + d * step_y

    positions = {}
    for d, layer in layers.items():
        if len(layer) == 1:
            positions[layer[0]] = (canvas_w / 2, layer_y[d])
            continue
        step_x = max(usable_w / (len(layer) - 1), MIN_NODE_GAP_X)
        row_start = (canvas_w - step_x * (len(layer) - 1)) / 2
        for i in range(len(layer)):
            positions[layer[i]] = (row_start + i * step_x, layer_y[d])
    return positions


def _relative_position(node: str, layer: list) -> float:
    if len(layer) == 1:
        return 0.5
    return layer.index(node) / (len(layer) - 1)


def _average_neighbour_position(neighbours: list, layer_of: dict, layers: dict) -> float:
    total = 0
    for other in neighbours:
        total += _relative_position(other, layers[layer_of[other]])
    return total / len(neighbours)


def order_layers(layers: dict, edges: set, sweeps: int = 4) -> None:
    # Barycentre heuristic: each topic moves towards the average position
    # of its neighbours in the layer above, then in the layer below.
    layer_of = {}
    for d, layer in layers.items():
        for node in layer:
            layer_of[node] = d

    parents = {}
    children = {}
    for node in layer_of:
        parents[node] = []
        children[node] = []
    for parent, child in edges:
        parents[child].append(parent)
        children[parent].append(child)

    num_layers = max(layers) + 1
    for _ in range(sweeps):
        for d in range(1, num_layers):
            _sort_layer(layers, d, parents, layer_of)
        for d in range(num_layers - 2, -1, -1):
            _sort_layer(layers, d, children, layer_of)


def _sort_layer(layers: dict, d: int, neighbours: dict, layer_of: dict) -> None:
    keyed = []
    for node in layers[d]:
        if len(neighbours[node]) > 0:
            key = _average_neighbour_position(neighbours[node], layer_of, layers)
        else:
            key = _relative_position(node, layers[d])
        keyed.append((key, node))
    keyed.sort()

    new_order = []
    for key, node in keyed:
        new_order.append(node)
    layers[d] = new_order
