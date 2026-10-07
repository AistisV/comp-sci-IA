"""
graph.py - Graph Logic module.

Defines the Topic and Graph classes. The syllabus is stored as a
Directed Acyclic Graph (DAG) using two adjacency lists (Python
dictionaries): one mapping each topic to its children, and a reverse
one mapping each topic to its parents, so both look-ups are O(1).

Topic statuses:
    Untested - not yet attempted (or released from a lock)
    Passed   - last quiz attempt passed
    Failed   - last quiz attempt failed
    Locked   - a prerequisite above it has failed
"""

from __future__ import annotations


class Topic:
    """A single syllabus topic (one node of the DAG)."""

    STATUS_UNTESTED = "Untested"
    STATUS_PASSED = "Passed"
    STATUS_FAILED = "Failed"
    STATUS_LOCKED = "Locked"

    def __init__(self, id: str, name: str, status: str = STATUS_UNTESTED):
        self.id = id
        self.name = name
        self.status = status

    def update_status(self, new_status: str) -> None:
        self.status = new_status


class Graph:
    """
    nodes                  : {topic_id: Topic}
    adjacency_list         : {topic_id: [child_id, ...]}   prerequisite -> topic
    reverse_adjacency_list : {topic_id: [parent_id, ...]}  topic -> prerequisites
    """

    def __init__(self):
        self.nodes: dict[str, Topic] = {}
        self.adjacency_list: dict[str, list[str]] = {}
        self.reverse_adjacency_list: dict[str, list[str]] = {}

    def add_topic(self, topic: Topic) -> None:
        self.nodes[topic.id] = topic
        self.adjacency_list.setdefault(topic.id, [])
        self.reverse_adjacency_list.setdefault(topic.id, [])

    def add_edge(self, parent_id: str, child_id: str) -> None:
        """Adds a directed edge from a prerequisite to the topic that needs it."""
        self.adjacency_list.setdefault(parent_id, [])
        self.reverse_adjacency_list.setdefault(child_id, [])
        if child_id not in self.adjacency_list[parent_id]:
            self.adjacency_list[parent_id].append(child_id)
        if parent_id not in self.reverse_adjacency_list[child_id]:
            self.reverse_adjacency_list[child_id].append(parent_id)

    def get_parents(self, topic_id: str) -> list[str]:
        return list(self.reverse_adjacency_list.get(topic_id, []))

    def get_children(self, topic_id: str) -> list[str]:
        return list(self.adjacency_list.get(topic_id, []))

    # SC1: cycle detection

    def detect_cycles(self) -> bool:
        """Recursive DFS: reaching a node already on the current path means a cycle."""
        visited_set: set[str] = set()

        def _dfs(node: str, recursion_stack: set[str]) -> bool:
            visited_set.add(node)
            recursion_stack.add(node)
            for neighbour in self.adjacency_list.get(node, []):
                if neighbour in recursion_stack:
                    return True
                if neighbour not in visited_set and _dfs(neighbour, recursion_stack):
                    return True
            recursion_stack.discard(node)
            return False

        for node_id in self.nodes:
            if node_id not in visited_set and _dfs(node_id, set()):
                return True
        return False

    # SC3: subgraph extraction

    def get_subgraph(self, topic_id: str) -> tuple[set[str], set[tuple[str, str]]]:
        """Returns topic_id and all of its prerequisites, plus the edges between them."""
        visited: set[str] = set()
        edges: set[tuple[str, str]] = set()

        def _walk(node: str) -> None:
            if node in visited:
                return
            visited.add(node)
            for parent_id in self.get_parents(node):
                edges.add((parent_id, node))
                _walk(parent_id)

        _walk(topic_id)
        return visited, edges

    def transitive_reduction(self, topic_ids: set[str]) -> set[tuple[str, str]]:
        """Edges to draw: an edge is left out if a longer path already connects its ends."""
        def reachable_avoiding_edge(parent: str, child: str) -> bool:
            stack = [c for c in self.get_children(parent) if c in topic_ids and c != child]
            visited: set[str] = set()
            while stack:
                node = stack.pop()
                if node == child:
                    return True
                if node not in visited:
                    visited.add(node)
                    stack.extend(c for c in self.get_children(node) if c in topic_ids)
            return False

        return {(parent, child)
                for child in topic_ids for parent in self.get_parents(child)
                if parent in topic_ids and not reachable_avoiding_edge(parent, child)}

    # SC4: topic gatekeeping

    def can_start_quiz(self, topic_id: str) -> bool:
        """A quiz is blocked only if a direct prerequisite is Failed or Locked."""
        for parent_id in self.get_parents(topic_id):
            if self.nodes[parent_id].status in (Topic.STATUS_FAILED, Topic.STATUS_LOCKED):
                return False
        return True

    def find_failed_ancestor(self, topic_id: str) -> str | None:
        """Returns the Failed ancestor that is causing a topic to be blocked, if any."""
        visited: set[str] = set()

        def _walk(node_id: str) -> str | None:
            for parent_id in self.get_parents(node_id):
                if parent_id in visited:
                    continue
                visited.add(parent_id)
                status = self.nodes[parent_id].status
                if status == Topic.STATUS_FAILED:
                    return parent_id
                if status == Topic.STATUS_LOCKED:
                    found = _walk(parent_id)
                    if found:
                        return found
            return None

        return _walk(topic_id)

    # SC6: knowledge gap diagnosis

    def _unpassed_parents(self, topic_id: str) -> list[str]:
        return [p for p in self.get_parents(topic_id)
                if self.nodes[p].status != Topic.STATUS_PASSED]

    def find_gap(self, failed_topic: str) -> tuple[str, int]:
        """Returns (topic to re-test, distance above failed_topic)."""
        parents = self.get_parents(failed_topic)
        if not parents:
            return failed_topic, 0

        unpassed = self._unpassed_parents(failed_topic)
        if not unpassed:            # all passed: re-check one level up
            return parents[0], 1

        # memo: each topic is explored only once
        memo: dict[str, tuple[str, int]] = {}

        def deepest_gap(topic_id: str) -> tuple[str, int]:
            # longest chain of unpassed prerequisites above topic_id
            if topic_id not in memo:
                best = (topic_id, 0)
                for parent in self._unpassed_parents(topic_id):
                    root, length = deepest_gap(parent)
                    if length + 1 > best[1]:
                        best = (root, length + 1)
                memo[topic_id] = best
            return memo[topic_id]

        best_root, best_length = None, -1
        for parent in unpassed:
            root, length = deepest_gap(parent)
            if length > best_length:
                best_root, best_length = root, length
        return best_root, best_length + 1

    # SC8: recursive status lock

    def apply_lock(self, current_topic: str, locked_set: set[str]) -> set[str]:
        """Locks every descendant in memory; the caller saves locked_set in one batch."""
        for child_id in self.get_children(current_topic):
            child = self.nodes[child_id]
            if child_id in locked_set:
                continue
            if child.status in (Topic.STATUS_LOCKED, Topic.STATUS_FAILED):
                continue
            locked_set.add(child_id)
            child.update_status(Topic.STATUS_LOCKED)
            self.apply_lock(child_id, locked_set)
        return locked_set

    # Unlocking (reverses SC8 once a topic is fixed)

    def evaluate_unlock(self, topic_id: str) -> list[str]:
        """Unlocks children with no Failed or Locked parent; returns the unlocked ids."""
        unlocked = []
        for child_id in self.get_children(topic_id):
            child = self.nodes[child_id]
            if child.status != Topic.STATUS_LOCKED:
                continue
            still_blocked = any(
                self.nodes[p].status in (Topic.STATUS_FAILED, Topic.STATUS_LOCKED)
                for p in self.get_parents(child_id)
            )
            if not still_blocked:
                child.update_status(Topic.STATUS_UNTESTED)
                unlocked.append(child_id)
                unlocked.extend(self.evaluate_unlock(child_id))
        return unlocked

    def reconcile_locks(self) -> list[str]:
        """Run on launch: unlocks any topic that no longer has a reason to be Locked."""
        unlocked_total: list[str] = []
        while True:
            unlocked_this_pass: list[str] = []
            for topic_id in list(self.nodes):
                unlocked_this_pass.extend(self.evaluate_unlock(topic_id))
            if not unlocked_this_pass:
                return unlocked_total
            unlocked_total.extend(unlocked_this_pass)

    # Upward pass propagation

    def cascade_pass_upward(self, passed_topic: str) -> list[str]:
        """Marks every prerequisite of passed_topic as Passed; returns the changed ids."""
        newly_passed = []
        visited: set[str] = set()

        def _walk(node_id: str) -> None:
            for parent_id in self.get_parents(node_id):
                if parent_id in visited:
                    continue
                visited.add(parent_id)
                parent = self.nodes[parent_id]
                if parent.status != Topic.STATUS_PASSED:
                    parent.update_status(Topic.STATUS_PASSED)
                    newly_passed.append(parent_id)
                _walk(parent_id)

        _walk(passed_topic)
        return newly_passed
