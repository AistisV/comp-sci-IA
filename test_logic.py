"""
test_logic.py - unit tests for graph.py, database.py and quiz.py.

Run with:  python3 -m unittest test_logic -v
"""

import json
import os
import tempfile
import time
import unittest

from database import DatabaseManager, InvalidSyllabusError
from graph import Graph, Topic
from layout import NODE_H, NODE_W, calculate_layout
from quiz import QuizManager

NODES_JSON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "nodes.json")


def make_graph(statuses: dict, edges: list) -> Graph:
    """Builds a Graph from {id: status} and [(parent, child), ...]."""
    g = Graph()
    for topic_id, status in statuses.items():
        g.add_topic(Topic(topic_id, topic_id, status))
    for parent, child in edges:
        g.add_edge(parent, child)
    return g


def seeded_db() -> DatabaseManager:
    db = DatabaseManager(":memory:")
    db.initialise_db()
    db.seed_from_json(NODES_JSON)
    return db


U, P, F, L = Topic.STATUS_UNTESTED, Topic.STATUS_PASSED, Topic.STATUS_FAILED, Topic.STATUS_LOCKED


class TestCycleDetection(unittest.TestCase):
    """SC1"""

    def test_real_syllabus_has_no_cycle(self):
        self.assertFalse(seeded_db().load_graph().detect_cycles())

    def test_three_node_cycle_is_detected(self):
        g = make_graph({"A": U, "B": U, "C": U}, [("A", "B"), ("B", "C"), ("C", "A")])
        self.assertTrue(g.detect_cycles())

    def test_self_loop_is_detected(self):
        g = make_graph({"A": U}, [("A", "A")])
        self.assertTrue(g.detect_cycles())

    def test_diamond_is_not_a_cycle(self):
        # A topic reached by two paths must not be mistaken for a cycle.
        g = make_graph({"A": U, "B": U, "C": U, "D": U},
                       [("A", "B"), ("A", "C"), ("B", "D"), ("C", "D")])
        self.assertFalse(g.detect_cycles())


class TestSyllabusValidation(unittest.TestCase):
    """SC1: invalid JSON input is rejected and nothing is saved."""

    def seed(self, topics):
        directory = tempfile.mkdtemp()
        path = os.path.join(directory, "nodes.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(topics, f)
        db = DatabaseManager(":memory:")
        db.initialise_db()
        return db, path

    @staticmethod
    def topic(topic_id, parents=(), correct_index=0):
        return {"id": topic_id, "name": topic_id, "parent_ids": list(parents),
                "questions": [{"text": "Q", "options": ["a", "b"],
                               "correct_index": correct_index}]}

    def test_cyclic_syllabus_is_rejected_and_rolled_back(self):
        db, path = self.seed([self.topic("A", ["B"]), self.topic("B", ["A"])])
        with self.assertRaises(InvalidSyllabusError):
            db.seed_from_json(path)
        self.assertFalse(db.is_seeded())

    def test_unknown_prerequisite_is_rejected(self):
        db, path = self.seed([self.topic("A", ["DOES_NOT_EXIST"])])
        with self.assertRaises(InvalidSyllabusError):
            db.seed_from_json(path)
        self.assertFalse(db.is_seeded())

    def test_out_of_range_correct_answer_is_rejected(self):
        db, path = self.seed([self.topic("A", correct_index=5)])
        with self.assertRaises(InvalidSyllabusError):
            db.seed_from_json(path)

    def test_empty_syllabus_is_rejected(self):
        db, path = self.seed([])
        with self.assertRaises(InvalidSyllabusError):
            db.seed_from_json(path)
        self.assertFalse(db.is_seeded())

    def test_broken_json_file_is_rejected(self):
        db, path = self.seed([])
        with open(path, "w", encoding="utf-8") as f:
            f.write("{not valid json")
        with self.assertRaises(json.JSONDecodeError):
            db.seed_from_json(path)
        self.assertFalse(db.is_seeded())

    def test_unusual_characters_are_stored_unchanged(self):
        name = "\u03a9 \u2206v \u00ab\u0104\u017euolas\u00bb '; DROP TABLE topics;--" + "x" * 150
        topic = self.topic("A")
        topic["name"] = name
        db, path = self.seed([topic])
        db.seed_from_json(path)
        self.assertEqual(db.load_graph().nodes["A"].name, name)

    def test_child_listed_before_its_parent_still_loads(self):
        db, path = self.seed([self.topic("B", ["A"]), self.topic("A")])
        db.seed_from_json(path)
        self.assertEqual(db.load_graph().get_parents("B"), ["A"])


class TestSubgraphExtraction(unittest.TestCase):
    """SC3"""

    def test_returns_topic_and_all_ancestors_only(self):
        g = make_graph({t: U for t in "ABCDE"},
                       [("A", "B"), ("B", "C"), ("A", "D"), ("D", "E")])
        nodes, edges = g.get_subgraph("C")
        self.assertEqual(nodes, {"A", "B", "C"})
        self.assertEqual(edges, {("A", "B"), ("B", "C")})

    def test_root_topic_subgraph_is_itself(self):
        g = make_graph({"A": U, "B": U}, [("A", "B")])
        self.assertEqual(g.get_subgraph("A"), ({"A"}, set()))


class TestGatekeeping(unittest.TestCase):
    """SC4: Start Quiz is blocked only by a Failed or Locked prerequisite."""

    def setUp(self):
        self.g = make_graph({"parent": U, "child": U}, [("parent", "child")])

    def check(self, parent_status, expected):
        self.g.nodes["parent"].update_status(parent_status)
        self.assertEqual(self.g.can_start_quiz("child"), expected)

    def test_untested_parent_allows_quiz(self):
        self.check(U, True)

    def test_passed_parent_allows_quiz(self):
        self.check(P, True)

    def test_failed_parent_blocks_quiz(self):
        self.check(F, False)

    def test_locked_parent_blocks_quiz(self):
        self.check(L, False)

    def test_topic_without_prerequisites_is_always_allowed(self):
        self.assertTrue(self.g.can_start_quiz("parent"))

    def test_one_failed_parent_among_several_blocks_quiz(self):
        self.g.add_topic(Topic("parent2", "parent2", P))
        self.g.add_edge("parent2", "child")
        self.check(F, False)

    def test_find_failed_ancestor_skips_locked_topics(self):
        g = make_graph({"A": F, "B": L, "C": L}, [("A", "B"), ("B", "C")])
        self.assertEqual(g.find_failed_ancestor("C"), "A")

    def test_find_failed_ancestor_returns_none_without_a_failure(self):
        g = make_graph({"A": U, "B": L}, [("A", "B")])
        self.assertIsNone(g.find_failed_ancestor("B"))

    def test_hint_names_the_failed_topic_that_can_be_retaken(self):
        # A, B and C all Failed in a chain: only A can be re-taken now
        g = make_graph({"A": F, "B": F, "C": F, "D": F},
                       [("A", "B"), ("B", "C"), ("C", "D")])
        self.assertEqual(g.find_failed_ancestor("D"), "C")
        self.assertEqual(g.find_topic_to_fix("D"), "A")


class TestKnowledgeGapDiagnosis(unittest.TestCase):
    """SC6"""

    def setUp(self):
        self.g = make_graph({"A": P, "B": P, "C": P}, [("A", "B"), ("B", "C")])

    def test_deepest_unpassed_prerequisite_is_found(self):
        self.g.nodes["A"].update_status(F)
        self.g.nodes["B"].update_status(F)
        self.assertEqual(self.g.find_gap("C"), ("A", 2))

    def test_stops_at_nearest_failed_prerequisite(self):
        self.g.nodes["B"].update_status(F)
        self.assertEqual(self.g.find_gap("C"), ("B", 1))

    def test_all_parents_passed_steps_back_one_level(self):
        self.assertEqual(self.g.find_gap("C"), ("B", 1))

    def test_second_failure_steps_back_one_more_level(self):
        self.assertEqual(self.g.find_gap("B"), ("A", 1))

    def test_topic_without_prerequisites_is_its_own_root_cause(self):
        self.assertEqual(self.g.find_gap("A"), ("A", 0))

    def test_longest_unpassed_branch_is_chosen(self):
        g = make_graph({"root": F, "left": F, "mid": F, "right": F, "target": P},
                       [("root", "left"), ("left", "mid"), ("mid", "target"),
                        ("root", "right"), ("right", "target")])
        self.assertEqual(g.find_gap("target"), ("root", 3))


class TestRecursiveLock(unittest.TestCase):
    """SC8"""

    def setUp(self):
        self.g = make_graph({t: P for t in "ABCD"}, [("A", "B"), ("B", "C"), ("A", "D")])

    def test_all_descendants_are_locked(self):
        self.assertEqual(self.g.apply_lock("A", set()), {"B", "C", "D"})
        for t in "BCD":
            self.assertEqual(self.g.nodes[t].status, L)

    def test_failed_descendant_keeps_failed_status(self):
        self.g.nodes["B"].update_status(F)
        self.g.nodes["C"].update_status(L)
        self.assertEqual(self.g.apply_lock("A", set()), {"D"})
        self.assertEqual(self.g.nodes["B"].status, F)

    def test_leaf_topic_locks_nothing(self):
        self.assertEqual(self.g.apply_lock("C", set()), set())


class TestUnlock(unittest.TestCase):
    """SC9"""

    def test_unlocks_when_no_parent_is_failed_or_locked(self):
        g = make_graph({"P1": U, "P2": U, "child": L}, [("P1", "child"), ("P2", "child")])
        self.assertEqual(g.evaluate_unlock("P1"), ["child"])
        self.assertEqual(g.nodes["child"].status, U)

    def test_stays_locked_while_another_parent_is_failed(self):
        g = make_graph({"P1": P, "P2": F, "child": L}, [("P1", "child"), ("P2", "child")])
        self.assertEqual(g.evaluate_unlock("P1"), [])
        self.assertEqual(g.nodes["child"].status, L)

    def test_whole_locked_chain_is_released(self):
        g = make_graph({"A": U, "B": L, "C": L}, [("A", "B"), ("B", "C")])
        self.assertEqual(g.evaluate_unlock("A"), ["B", "C"])

    def test_passed_and_failed_children_are_untouched(self):
        g = make_graph({"A": U, "p": P, "f": F}, [("A", "p"), ("A", "f")])
        self.assertEqual(g.evaluate_unlock("A"), [])
        self.assertEqual((g.nodes["p"].status, g.nodes["f"].status), (P, F))

    def test_reconcile_releases_lock_with_no_failed_ancestor(self):
        g = make_graph({"A": U, "B": L, "C": L}, [("A", "B"), ("B", "C")])
        self.assertEqual(set(g.reconcile_locks()), {"B", "C"})

    def test_reconcile_keeps_genuine_locks(self):
        g = make_graph({"A": F, "B": L}, [("A", "B")])
        self.assertEqual(g.reconcile_locks(), [])
        self.assertEqual(g.nodes["B"].status, L)


class TestCascadePassUpward(unittest.TestCase):
    def test_every_ancestor_is_passed(self):
        g = make_graph({t: U for t in "ABCD"}, [("A", "B"), ("B", "C"), ("C", "D")])
        self.assertEqual(set(g.cascade_pass_upward("D")), {"A", "B", "C"})

    def test_shared_ancestor_is_counted_once(self):
        g = make_graph({"root": U, "l": U, "r": U, "t": U},
                       [("root", "l"), ("root", "r"), ("l", "t"), ("r", "t")])
        self.assertEqual(sorted(g.cascade_pass_upward("t")), ["l", "r", "root"])

    def test_already_passed_ancestors_are_not_returned(self):
        g = make_graph({"A": P, "B": U}, [("A", "B")])
        self.assertEqual(g.cascade_pass_upward("B"), [])


class TestPersistence(unittest.TestCase):
    """SC10"""

    def test_progress_survives_reconnect(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "test.db")
            db = DatabaseManager(path)
            db.initialise_db()
            db.seed_from_json(NODES_JSON)
            db.save_progress("A.1.Vectors", P)
            db.close()

            db = DatabaseManager(path)
            db.initialise_db()
            db.seed_from_json(NODES_JSON)   # already seeded, so this does nothing
            self.assertEqual(db.load_progress()["A.1.Vectors"], P)
            db.close()

    def test_all_edges_are_imported(self):
        with open(NODES_JSON, encoding="utf-8") as f:
            expected = sum(len(t["parent_ids"]) for t in json.load(f))
        count = seeded_db().connection.execute("SELECT COUNT(*) FROM edges;").fetchone()[0]
        self.assertEqual(count, expected)

    def test_batch_save_updates_every_topic(self):
        db = seeded_db()
        db.save_progress_batch(["A.1.Vectors", "A.1.Accel"], L)
        progress = db.load_progress()
        self.assertEqual((progress["A.1.Vectors"], progress["A.1.Accel"]), (L, L))


class TestQuizManager(unittest.TestCase):
    """SC5, SC7"""

    def setUp(self):
        self.quiz = QuizManager(seeded_db())
        self.quiz.initialize_quiz("A.1.Vectors")   # this topic has 2 questions

    def answer(self, correct_count):
        for i, q in enumerate(self.quiz.current_questions):
            right = q["correct_index"]
            wrong = (right + 1) % len(q["options"])
            self.quiz.submit_answer(i, right if i < correct_count else wrong)

    def test_shuffled_options_keep_correct_answer(self):
        db_questions = seeded_db().get_questions("A.1.Vectors")
        correct_texts = {q["options"][q["correct_index"]] for q in db_questions}
        for _ in range(20):
            for q in self.quiz.initialize_quiz("A.1.Vectors"):
                self.assertIn(q["options"][q["correct_index"]], correct_texts)

    def test_all_correct_passes(self):
        self.answer(2)
        self.assertTrue(self.quiz.evaluate_attempt())

    def test_one_wrong_answer_fails(self):
        self.answer(1)
        self.assertFalse(self.quiz.evaluate_attempt())

    def test_none_correct_fails(self):
        self.answer(0)
        self.assertFalse(self.quiz.evaluate_attempt())

    def test_topic_without_questions_returns_empty_quiz(self):
        self.assertEqual(self.quiz.initialize_quiz("NOT_A_TOPIC"), [])
        self.assertFalse(self.quiz.evaluate_attempt())

    def test_recovery_stack_is_last_in_first_out(self):
        for topic_id in ["t1", "t2", "t3"]:
            self.quiz.push_recovery(topic_id)
        popped = [self.quiz.pop_next_recovery_topic() for _ in range(3)]
        self.assertEqual(popped, ["t3", "t2", "t1"])
        self.assertIsNone(self.quiz.pop_next_recovery_topic())


class TestTransitiveReduction(unittest.TestCase):
    """SC3: which edges are drawn."""

    def test_shortcut_edge_is_left_out(self):
        g = make_graph({"A": U, "B": U, "C": U}, [("A", "B"), ("B", "C"), ("A", "C")])
        self.assertEqual(g.transitive_reduction({"A", "B", "C"}), {("A", "B"), ("B", "C")})

    def test_diamond_keeps_all_four_edges(self):
        edges = [("A", "B"), ("A", "C"), ("B", "D"), ("C", "D")]
        g = make_graph({t: U for t in "ABCD"}, edges)
        self.assertEqual(g.transitive_reduction(set("ABCD")), set(edges))

    def test_edge_kept_when_longer_path_is_outside_the_view(self):
        g = make_graph({"A": U, "B": U, "C": U}, [("A", "B"), ("B", "C"), ("A", "C")])
        self.assertEqual(g.transitive_reduction({"A", "C"}), {("A", "C")})

    def test_every_prerequisite_is_still_shown_by_a_path(self):
        g = seeded_db().load_graph()
        drawn = g.transitive_reduction(set(g.nodes))
        children = {}
        for parent, child in drawn:
            children.setdefault(parent, []).append(child)
        for child in g.nodes:
            for parent in g.get_parents(child):
                stack, seen = [parent], set()
                while stack:
                    node = stack.pop()
                    seen.add(node)
                    stack.extend(c for c in children.get(node, []) if c not in seen)
                self.assertIn(child, seen, f"{parent} -> {child} no longer shown")


class TestLayout(unittest.TestCase):
    """SC2, SC3"""

    CANVAS = (730, 620)       # canvas size in the default 1000 x 650 window

    def setUp(self):
        self.graph = seeded_db().load_graph()
        self.views = [set(self.graph.nodes)] + [self.graph.get_subgraph(t)[0] for t in self.graph.nodes]

    def test_every_topic_is_below_its_prerequisites(self):
        positions = calculate_layout(self.graph.nodes, self.graph, *self.CANVAS)
        for child in self.graph.nodes:
            for parent in self.graph.get_parents(child):
                self.assertLess(positions[parent][1], positions[child][1])

    def test_topics_fit_canvas_and_do_not_overlap(self):
        width, height = self.CANVAS
        for view in self.views:
            positions = calculate_layout(view, self.graph, width, height)
            for x, y in positions.values():
                self.assertTrue(NODE_W / 2 <= x <= width - NODE_W / 2)
                self.assertTrue(NODE_H / 2 <= y <= height - NODE_H / 2)
            for a, (xa, ya) in positions.items():
                for b, (xb, yb) in positions.items():
                    if a < b and ya == yb:
                        self.assertGreaterEqual(abs(xa - xb), NODE_W)

    def test_no_drawn_edge_passes_through_another_topic(self):
        for size in [self.CANVAS, (1430, 950)]:
            for view in self.views:
                positions = calculate_layout(view, self.graph, *size)
                for parent, child in self.graph.transitive_reduction(view):
                    (x1, y1), (x2, y2) = positions[parent], positions[child]
                    y1, y2 = y1 + NODE_H / 2, y2 - NODE_H / 2
                    for topic, (cx, cy) in positions.items():
                        if topic in (parent, child):
                            continue
                        for i in range(51):
                            x, y = x1 + (x2 - x1) * i / 50, y1 + (y2 - y1) * i / 50
                            inside = ((x - cx) / (NODE_W / 2)) ** 2 + ((y - cy) / (NODE_H / 2)) ** 2
                            self.assertGreater(inside, 1, f"{parent}->{child} crosses {topic}")


class TestTable1Examples(unittest.TestCase):
    """Rows of Table 1 that use the small example graphs G1-G6 from Figure 17."""

    def test_row02_g1_two_paths_is_not_a_cycle(self):
        g1 = make_graph({"A": U, "B": U, "C": U, "D": U},
                        [("A", "B"), ("A", "C"), ("B", "D"), ("C", "D")])
        self.assertFalse(g1.detect_cycles())

    def test_row03_g2_cycle_is_found(self):
        g2 = make_graph({"A": U, "B": U, "C": U}, [("A", "B"), ("B", "C"), ("C", "A")])
        self.assertTrue(g2.detect_cycles())

    def test_row08_row09_g4_subgraphs(self):
        g4 = make_graph({"A": U, "B": U, "C": U, "D": U, "E": U},
                        [("A", "B"), ("B", "C"), ("D", "C")])
        self.assertEqual(g4.get_subgraph("C")[0], {"A", "B", "C", "D"})
        self.assertEqual(g4.get_subgraph("A")[0], {"A"})

    def test_row10_row11_g5_gatekeeping(self):
        g5 = make_graph({"A": P, "B": U, "C": U}, [("A", "C"), ("B", "C")])
        self.assertTrue(g5.can_start_quiz("C"))
        g5.nodes["B"].update_status(F)
        self.assertFalse(g5.can_start_quiz("C"))
        self.assertEqual(g5.find_topic_to_fix("C"), "B")
        g5.nodes["B"].update_status(L)
        self.assertFalse(g5.can_start_quiz("C"))

    def test_row15_g3_diagnoses_start_of_chain(self):
        g3 = make_graph({"A": F, "B": F, "C": P}, [("A", "B"), ("B", "C")])
        self.assertEqual(g3.find_gap("C")[0], "A")

    def test_row16_g4_longest_chain_wins(self):
        g4 = make_graph({"A": F, "B": F, "C": P, "D": F, "E": U},
                        [("A", "B"), ("B", "C"), ("D", "C")])
        self.assertEqual(g4.find_gap("C")[0], "A")

    def test_row17_g3_all_passed_steps_back_one_level(self):
        g3 = make_graph({"A": P, "B": P, "C": P}, [("A", "B"), ("B", "C")])
        self.assertEqual(g3.find_gap("C")[0], "B")

    def test_row18_g3_no_prerequisites_is_root_cause(self):
        g3 = make_graph({"A": P, "B": U, "C": U}, [("A", "B"), ("B", "C")])
        self.assertEqual(g3.find_gap("A")[0], "A")

    def test_row20_g6_lock_and_unlock(self):
        g6 = make_graph({"A": F, "B": U, "C": U, "D": U}, [("A", "B"), ("B", "C"), ("A", "D")])
        self.assertEqual(g6.apply_lock("A", set()), {"B", "C", "D"})
        g6.nodes["A"].update_status(P)
        self.assertEqual(set(g6.evaluate_unlock("A")), {"B", "C", "D"})

    def test_row21_g6_failed_topic_stays_failed(self):
        g6 = make_graph({"A": F, "B": U, "C": F, "D": U}, [("A", "B"), ("B", "C"), ("A", "D")])
        self.assertEqual(g6.apply_lock("A", set()), {"B", "D"})
        self.assertEqual(g6.nodes["C"].status, F)

    def test_row22_g5_stays_locked_while_other_parent_failed(self):
        g5 = make_graph({"A": F, "B": F, "C": L}, [("A", "C"), ("B", "C")])
        g5.nodes["A"].update_status(P)
        self.assertEqual(g5.evaluate_unlock("A"), [])
        self.assertEqual(g5.nodes["C"].status, L)


class TestEfficiency(unittest.TestCase):
    """The graph algorithms stay fast on a syllabus far larger than the real one."""

    def test_algorithms_scale_to_1000_topics(self):
        # 20 layers of 50 topics; every topic has 3 prerequisites in the
        # layer above, so there are over 3^19 distinct upward paths.
        layers, width = 20, 50
        g = Graph()
        for layer in range(layers):
            for i in range(width):
                g.add_topic(Topic(f"{layer}-{i}", f"{layer}-{i}", U))
                if layer > 0:
                    for offset in range(3):
                        g.add_edge(f"{layer - 1}-{(i + offset) % width}", f"{layer}-{i}")

        start = time.perf_counter()
        self.assertFalse(g.detect_cycles())
        self.assertEqual(g.find_gap(f"{layers - 1}-0")[1], layers - 1)
        g.apply_lock("0-0", set())
        g.nodes["0-0"].update_status(U)
        g.reconcile_locks()
        elapsed = time.perf_counter() - start
        self.assertLess(elapsed, 1.0)

    def test_algorithms_handle_a_chain_of_500_topics(self):
        g = Graph()
        for i in range(500):
            g.add_topic(Topic(str(i), str(i), F))
            if i > 0:
                g.add_edge(str(i - 1), str(i))

        start = time.perf_counter()
        self.assertFalse(g.detect_cycles())
        self.assertEqual(g.find_gap("499")[0], "0")
        g.apply_lock("0", set())
        elapsed = time.perf_counter() - start
        self.assertLess(elapsed, 1.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
