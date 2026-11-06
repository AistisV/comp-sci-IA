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
        self.nodes = {}
        self.adjacency_list = {}
        self.reverse_adjacency_list = {}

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

    def get_parents(self, topic_id: str) -> list:
        return self.reverse_adjacency_list.get(topic_id, [])

    def get_children(self, topic_id: str) -> list:
        return self.adjacency_list.get(topic_id, [])

    # SC1: cycle detection

    def detect_cycles(self) -> bool:
        """Returns True if the graph contains a circular chain of prerequisites."""
        visited = set()
        for topic_id in self.nodes:
            if topic_id not in visited:
                if self._dfs_finds_cycle(topic_id, visited, set()):
                    return True
        return False

    def _dfs_finds_cycle(self, node: str, visited: set, path: set) -> bool:
        """Recursive DFS: reaching a node that is already on the current path means a cycle."""
        visited.add(node)
        path.add(node)
        for child in self.get_children(node):
            if child in path:
                return True
            if child not in visited:
                if self._dfs_finds_cycle(child, visited, path):
                    return True
        path.remove(node)
        return False

    # SC3: subgraph extraction

    def get_subgraph(self, topic_id: str) -> tuple[set, set]:
        """Returns topic_id and all of its prerequisites, plus the edges between them."""
        topics = set()
        edges = set()
        self._collect_prerequisites(topic_id, topics, edges)
        return topics, edges

    def _collect_prerequisites(self, topic_id: str, topics: set, edges: set) -> None:
        if topic_id in topics:
            return
        topics.add(topic_id)
        for parent_id in self.get_parents(topic_id):
            edges.add((parent_id, topic_id))
            self._collect_prerequisites(parent_id, topics, edges)

    def transitive_reduction(self, topic_ids: set) -> set:
        """Edges to draw: an edge is left out if a longer path already connects its ends."""
        edges_to_draw = set()
        for child_id in topic_ids:
            for parent_id in self.get_parents(child_id):
                if parent_id not in topic_ids:
                    continue
                if not self._has_longer_path(parent_id, child_id, topic_ids):
                    edges_to_draw.add((parent_id, child_id))
        return edges_to_draw

    def _has_longer_path(self, start: str, target: str, topic_ids: set) -> bool:
        """Searches from start's other children (iterative DFS) to see if target is reachable."""
        stack = []
        for child_id in self.get_children(start):
            if child_id in topic_ids and child_id != target:
                stack.append(child_id)

        visited = set()
        while stack:
            node = stack.pop()
            if node == target:
                return True
            if node in visited:
                continue
            visited.add(node)
            for child_id in self.get_children(node):
                if child_id in topic_ids:
                    stack.append(child_id)
        return False

    # SC4: topic gatekeeping

    def _has_blocking_parent(self, topic_id: str) -> bool:
        for parent_id in self.get_parents(topic_id):
            status = self.nodes[parent_id].status
            if status == Topic.STATUS_FAILED or status == Topic.STATUS_LOCKED:
                return True
        return False

    def can_start_quiz(self, topic_id: str) -> bool:
        """A quiz is blocked only if a direct prerequisite is Failed or Locked."""
        return not self._has_blocking_parent(topic_id)

    def find_failed_ancestor(self, topic_id: str, visited: set = None) -> str | None:
        """Returns the Failed ancestor that is causing a topic to be blocked, if any."""
        if visited is None:
            visited = set()
        for parent_id in self.get_parents(topic_id):
            if parent_id in visited:
                continue
            visited.add(parent_id)
            status = self.nodes[parent_id].status
            if status == Topic.STATUS_FAILED:
                return parent_id
            if status == Topic.STATUS_LOCKED:
                found = self.find_failed_ancestor(parent_id, visited)
                if found is not None:
                    return found
        return None

    def find_topic_to_fix(self, topic_id: str) -> str | None:
        """The Failed ancestor the student can re-take now (not blocked itself)."""
        failed_id = self.find_failed_ancestor(topic_id)
        while failed_id is not None and not self.can_start_quiz(failed_id):
            higher_id = self.find_failed_ancestor(failed_id)
            if higher_id is None:
                break
            failed_id = higher_id
        return failed_id

    # SC6: knowledge gap diagnosis

    def _unpassed_parents(self, topic_id: str) -> list:
        unpassed = []
        for parent_id in self.get_parents(topic_id):
            if self.nodes[parent_id].status != Topic.STATUS_PASSED:
                unpassed.append(parent_id)
        return unpassed

    def find_gap(self, failed_topic: str) -> tuple[str, int]:
        """Returns (topic to re-test, distance above failed_topic)."""
        parents = self.get_parents(failed_topic)
        if len(parents) == 0:
            return failed_topic, 0

        unpassed = self._unpassed_parents(failed_topic)
        if len(unpassed) == 0:          # all passed: re-check one level up
            return parents[0], 1

        memo = {}                       # each topic is explored only once
        best_root = None
        best_length = -1
        for parent_id in unpassed:
            root, length = self._deepest_gap(parent_id, memo)
            if length > best_length:
                best_root = root
                best_length = length
        return best_root, best_length + 1

    def _deepest_gap(self, topic_id: str, memo: dict) -> tuple[str, int]:
        """Recursive DFS: start and length of the longest unpassed chain above topic_id."""
        if topic_id in memo:
            return memo[topic_id]

        best_root = topic_id
        best_length = 0
        for parent_id in self._unpassed_parents(topic_id):
            root, length = self._deepest_gap(parent_id, memo)
            if length + 1 > best_length:
                best_root = root
                best_length = length + 1

        memo[topic_id] = (best_root, best_length)
        return best_root, best_length

    # SC8: recursive status lock

    def apply_lock(self, topic_id: str, locked: set) -> set:
        """Locks every descendant in memory; the caller saves `locked` in one batch."""
        for child_id in self.get_children(topic_id):
            child = self.nodes[child_id]
            if child_id in locked:
                continue
            if child.status == Topic.STATUS_LOCKED or child.status == Topic.STATUS_FAILED:
                continue
            child.update_status(Topic.STATUS_LOCKED)
            locked.add(child_id)
            self.apply_lock(child_id, locked)
        return locked

    # Unlocking (reverses SC8 once a topic is fixed)

    def evaluate_unlock(self, topic_id: str) -> list:
        """Unlocks children with no Failed or Locked parent; returns the unlocked ids."""
        unlocked = []
        for child_id in self.get_children(topic_id):
            child = self.nodes[child_id]
            if child.status != Topic.STATUS_LOCKED:
                continue
            if self._has_blocking_parent(child_id):
                continue
            child.update_status(Topic.STATUS_UNTESTED)
            unlocked.append(child_id)
            unlocked.extend(self.evaluate_unlock(child_id))
        return unlocked

    def reconcile_locks(self) -> list:
        """Run on launch: unlocks any topic that no longer has a reason to be Locked."""
        unlocked_total = []
        changed = True
        while changed:
            changed = False
            for topic_id in self.nodes:
                unlocked = self.evaluate_unlock(topic_id)
                if len(unlocked) > 0:
                    unlocked_total.extend(unlocked)
                    changed = True
        return unlocked_total

    # Upward pass propagation

    def cascade_pass_upward(self, topic_id: str, visited: set = None) -> list:
        """Marks every prerequisite of topic_id as Passed; returns the changed ids."""
        if visited is None:
            visited = set()
        newly_passed = []
        for parent_id in self.get_parents(topic_id):
            if parent_id in visited:
                continue
            visited.add(parent_id)
            parent = self.nodes[parent_id]
            if parent.status != Topic.STATUS_PASSED:
                parent.update_status(Topic.STATUS_PASSED)
                newly_passed.append(parent_id)
            newly_passed.extend(self.cascade_pass_upward(parent_id, visited))
        return newly_passed
