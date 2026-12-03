import json
import os
import tempfile
import time
import unittest

from database import DatabaseManager, InvalidSyllabusError
from graph import Graph, Topic
from quiz import QuizManager

NODES_JSON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "nodes.json")
U, P, F, L = Topic.STATUS_UNTESTED, Topic.STATUS_PASSED, Topic.STATUS_FAILED, Topic.STATUS_LOCKED


def make_graph(statuses: dict, edges: list) -> Graph:
    g = Graph()
    for topic_id, status in statuses.items():
        g.add_topic(Topic(topic_id, topic_id, status))
    for parent, child in edges:
        g.add_edge(parent, child)
    return g


def topic(topic_id, parents=()):
    return {"id": topic_id, "name": topic_id, "parent_ids": list(parents),
            "questions": [{"text": "Q", "options": ["a", "b"], "correct_index": 0}]}


def empty_db_and_file(contents: str):
    path = os.path.join(tempfile.mkdtemp(), "nodes.json")
    with open(path, "w", encoding="utf-8") as f:
        f.write(contents)
    db = DatabaseManager(":memory:")
    db.initialise_db()
    return db, path


class TestSC1Import(unittest.TestCase):
    def test_row01_client_syllabus(self):
        db = DatabaseManager(":memory:")
        self.addCleanup(db.close)
        db.initialise_db()
        db.seed_from_json(NODES_JSON)
        self.assertEqual(db.connection.execute("SELECT COUNT(*) FROM topics;").fetchone()[0], 12)
        self.assertEqual(db.connection.execute("SELECT COUNT(*) FROM edges;").fetchone()[0], 17)
        self.assertFalse(db.load_graph().detect_cycles())

    def test_row02_two_paths(self):
        g1 = make_graph({"A": U, "B": U, "C": U, "D": U},
                        [("A", "B"), ("A", "C"), ("B", "D"), ("C", "D")])
        self.assertFalse(g1.detect_cycles())

    def test_row03_cycle(self):
        g2 = make_graph({"A": U, "B": U, "C": U}, [("A", "B"), ("B", "C"), ("C", "A")])
        self.assertTrue(g2.detect_cycles())

        db, path = empty_db_and_file(json.dumps(
            [topic("A", ["C"]), topic("B", ["A"]), topic("C", ["B"])]))
        self.addCleanup(db.close)
        with self.assertRaises(InvalidSyllabusError):
            db.seed_from_json(path)
        self.assertFalse(db.is_seeded())

    def test_row04_unknown_prerequisite(self):
        db, path = empty_db_and_file(json.dumps([topic("A"), topic("B", ["Z"])]))
        self.addCleanup(db.close)
        with self.assertRaises(InvalidSyllabusError):
            db.seed_from_json(path)
        self.assertFalse(db.is_seeded())

    def test_row05_broken_file(self):
        db, path = empty_db_and_file("[]")
        self.addCleanup(db.close)
        with self.assertRaises(InvalidSyllabusError):
            db.seed_from_json(path)
        self.assertFalse(db.is_seeded())

        db, path = empty_db_and_file("{not valid json")
        self.addCleanup(db.close)
        with self.assertRaises(json.JSONDecodeError):
            db.seed_from_json(path)
        self.assertFalse(db.is_seeded())

    def test_row06_unusual_text(self):
        name = "Ω ∆v «Ąžuolas» '; DROP TABLE topics;--" + "x" * 150
        data = topic("A")
        data["name"] = name
        db, path = empty_db_and_file(json.dumps([data]))
        self.addCleanup(db.close)
        db.seed_from_json(path)
        self.assertEqual(db.load_graph().nodes["A"].name, name)


class TestSC3Subgraph(unittest.TestCase):
    def test_row08_subgraph(self):
        g4 = make_graph({"A": U, "B": U, "C": U, "D": U, "E": U},
                        [("A", "B"), ("B", "C"), ("D", "C")])
        self.assertEqual(g4.get_subgraph("C")[0], {"A", "B", "C", "D"})
        self.assertEqual(g4.get_subgraph("A")[0], {"A"})


class TestSC4Gatekeeping(unittest.TestCase):
    def test_row10_gatekeeping(self):
        g5 = make_graph({"A": P, "B": U, "C": U}, [("A", "C"), ("B", "C")])
        self.assertTrue(g5.can_start_quiz("C"))
        g5.nodes["B"].update_status(F)
        self.assertFalse(g5.can_start_quiz("C"))
        self.assertEqual(g5.find_topic_to_fix("C"), "B")
        g5.nodes["B"].update_status(L)
        self.assertFalse(g5.can_start_quiz("C"))


class TestSC5Quiz(unittest.TestCase):
    def setUp(self):
        db = DatabaseManager(":memory:")
        self.addCleanup(db.close)
        db.initialise_db()
        db.seed_from_json(NODES_JSON)
        self.quiz = QuizManager(db)
        self.correct_texts = set()
        for q in db.get_questions("A.1.Vectors"):
            self.correct_texts.add(q["options"][q["correct_index"]])

    def answer_quiz(self, number_correct):
        self.quiz.initialize_quiz("A.1.Vectors")
        for i, q in enumerate(self.quiz.current_questions):
            right = q["correct_index"]
            wrong = (right + 1) % len(q["options"])
            if i < number_correct:
                self.quiz.submit_answer(i, right)
            else:
                self.quiz.submit_answer(i, wrong)

    def test_row12_all_correct(self):
        orders = set()
        option_orders = set()
        for _ in range(20):
            questions = self.quiz.initialize_quiz("A.1.Vectors")
            order = []
            for q in questions:
                order.append(q["text"])
                option_orders.add(tuple(q["options"]))
                self.assertIn(q["options"][q["correct_index"]], self.correct_texts)
            orders.add(tuple(order))
        self.assertGreater(len(orders), 1)
        self.assertGreater(len(option_orders), len(questions))

        self.answer_quiz(number_correct=2)
        self.assertTrue(self.quiz.evaluate_attempt())

    def test_row13_one_wrong(self):
        self.answer_quiz(number_correct=1)
        self.assertFalse(self.quiz.evaluate_attempt())


class TestSC6Diagnosis(unittest.TestCase):
    def test_row15_start_of_chain(self):
        g3 = make_graph({"A": F, "B": F, "C": P}, [("A", "B"), ("B", "C")])
        self.assertEqual(g3.find_gap("C")[0], "A")

    def test_row16_longest_chain(self):
        g4 = make_graph({"A": F, "B": F, "C": P, "D": F, "E": U},
                        [("A", "B"), ("B", "C"), ("D", "C")])
        self.assertEqual(g4.find_gap("C")[0], "A")

    def test_row17_all_passed(self):
        g3 = make_graph({"A": P, "B": P, "C": P}, [("A", "B"), ("B", "C")])
        self.assertEqual(g3.find_gap("C")[0], "B")

    def test_row18_root_cause(self):
        g3 = make_graph({"A": P, "B": U, "C": U}, [("A", "B"), ("B", "C")])
        self.assertEqual(g3.find_gap("A")[0], "A")


class TestSC8Locking(unittest.TestCase):
    def test_row20_lock_unlock(self):
        g6 = make_graph({"A": F, "B": U, "C": U, "D": U}, [("A", "B"), ("B", "C"), ("A", "D")])
        self.assertEqual(g6.apply_lock("A", set()), {"B", "C", "D"})
        g6.nodes["A"].update_status(P)
        self.assertEqual(set(g6.evaluate_unlock("A")), {"B", "C", "D"})

    def test_row21_failed_stays(self):
        g6 = make_graph({"A": F, "B": U, "C": F, "D": U}, [("A", "B"), ("B", "C"), ("A", "D")])
        self.assertEqual(g6.apply_lock("A", set()), {"B", "D"})
        self.assertEqual(g6.nodes["C"].status, F)

    def test_row22_other_parent_failed(self):
        g5 = make_graph({"A": F, "B": F, "C": L}, [("A", "C"), ("B", "C")])
        g5.nodes["A"].update_status(P)
        self.assertEqual(g5.evaluate_unlock("A"), [])
        self.assertEqual(g5.nodes["C"].status, L)


class TestSize(unittest.TestCase):
    def test_row26_1000_topics(self):

        g = Graph()
        for layer in range(20):
            for i in range(50):
                g.add_topic(Topic(f"{layer}-{i}", f"{layer}-{i}", U))
                if layer > 0:
                    for offset in range(3):
                        g.add_edge(f"{layer - 1}-{(i + offset) % 50}", f"{layer}-{i}")

        start = time.perf_counter()
        self.assertFalse(g.detect_cycles())
        self.assertEqual(g.find_gap("19-0")[1], 19)
        g.apply_lock("0-0", set())
        g.nodes["0-0"].update_status(U)
        g.reconcile_locks()
        self.assertLess(time.perf_counter() - start, 1.0)

    def test_row26_long_chain(self):
        g = Graph()
        for i in range(500):
            g.add_topic(Topic(str(i), str(i), F))
            if i > 0:
                g.add_edge(str(i - 1), str(i))

        start = time.perf_counter()
        self.assertFalse(g.detect_cycles())
        self.assertEqual(g.find_gap("499")[0], "0")
        g.apply_lock("0", set())
        self.assertLess(time.perf_counter() - start, 1.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
