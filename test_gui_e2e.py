"""
test_gui_e2e.py - end-to-end tests for the test plan (Table 1).

Each test starts the real application and runs the same methods that its
buttons run, then checks the screen and the database. Each test is named
after the row of Table 1 it checks; G3, G4 and G5 are the graphs in Figure 17.

Run with:  python3 -m unittest test_gui_e2e -v   (needs a display)
"""

import json
import os
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

from database import DatabaseManager
from graph import Topic
from gui import App, DISABLED_BUTTON_BG
from quiz import QuizManager

NODES_JSON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "nodes.json")
P, F, L = Topic.STATUS_PASSED, Topic.STATUS_FAILED, Topic.STATUS_LOCKED


def topic(topic_id, parents=()):
    """One topic in the JSON format of nodes.json, with a single question."""
    return {"id": topic_id, "name": topic_id, "parent_ids": list(parents),
            "questions": [{"text": "Q", "options": ["right", "wrong"], "correct_index": 0}]}


G3 = [topic("A"), topic("B", ["A"]), topic("C", ["B"])]
G4 = [topic("A"), topic("B", ["A"]), topic("D"), topic("C", ["B", "D"]), topic("E")]
G5 = [topic("A"), topic("B"), topic("C", ["A", "B"])]


class AppTestCase(unittest.TestCase):
    SYLLABUS = None      # a list of topics; None means the client's nodes.json

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        syllabus_path = NODES_JSON
        if self.SYLLABUS is not None:
            syllabus_path = os.path.join(self.temp_dir.name, "syllabus.json")
            with open(syllabus_path, "w", encoding="utf-8") as f:
                json.dump(self.SYLLABUS, f)

        self.db_path = os.path.join(self.temp_dir.name, "test.db")
        self.db = DatabaseManager(self.db_path)
        self.db.initialise_db()
        self.db.seed_from_json(syllabus_path)

        self.root = tk.Tk()
        self.app = App(self.root, self.db.load_graph(), self.db, QuizManager(self.db))
        self.root.update()

        # Popups would stop the test and wait for a click, so they are replaced
        # with mocks that only record what would have been shown.
        self.popup = patch("tkinter.messagebox.showinfo").start()
        self.question = patch("tkinter.messagebox.askyesno", return_value=False).start()

    def tearDown(self):
        patch.stopall()
        self.root.destroy()
        self.db.close()
        self.temp_dir.cleanup()

    def set_status(self, *topic_ids, status):
        for topic_id in topic_ids:
            self.app.graph.nodes[topic_id].update_status(status)
            self.db.save_progress(topic_id, status)

    def answer_current_quiz(self, correctly: bool):
        """Answers every question of the quiz that is open, then stops."""
        topic_id = self.app.quiz.current_topic_id
        while self.app.mode == "quiz" and self.app.quiz.current_topic_id == topic_id:
            q = self.app.quiz.current_questions[self.app.current_question_index]
            right = q["correct_index"]
            if correctly:
                self.app.selected_option_index.set(right)
            else:
                self.app.selected_option_index.set((right + 1) % len(q["options"]))
            self.app.on_submit_answer()
            self.root.update()

    def take_quiz(self, topic_id, correctly: bool):
        self.app.start_quiz(topic_id)
        self.answer_current_quiz(correctly)

    def sidebar_label(self, text):
        for widget in self.app.sidebar.winfo_children():
            if isinstance(widget, tk.Label) and widget.cget("text") == text:
                return widget
        return None


class TestClientSyllabus(AppTestCase):
    """Rows 7, 14 and 24, using the client's syllabus."""

    def test_row07_whole_graph_fits_the_canvas(self):
        width, height = self.app.canvas.winfo_width(), self.app.canvas.winfo_height()
        self.assertEqual(set(self.app.node_positions), set(self.app.graph.nodes))
        for x, y in self.app.node_positions.values():
            self.assertTrue(0 <= x <= width and 0 <= y <= height)

    def test_row14_submitting_without_an_answer_is_rejected(self):
        self.app.start_quiz("A.1.Vectors")
        self.app.on_submit_answer()
        self.popup.assert_called_once()                 # "Please select an answer"
        self.assertEqual(self.app.current_question_index, 0)

    def test_row24_progress_survives_restart(self):
        self.take_quiz("A.1.Vectors", correctly=True)
        self.db.close()
        reopened = DatabaseManager(self.db_path)
        self.assertEqual(reopened.load_graph().nodes["A.1.Vectors"].status, P)
        reopened.close()


class TestG4(AppTestCase):
    """Row 9, on graph G4."""
    SYLLABUS = G4

    def test_row09_clicking_a_selected_topic_again_shows_full_graph(self):
        self.app.select_topic("A")
        self.assertEqual(set(self.app.node_positions), {"A"})
        self.app.select_topic("A")
        self.assertEqual(set(self.app.node_positions), {"A", "B", "C", "D", "E"})


class TestG5(AppTestCase):
    """Row 11, on graph G5."""
    SYLLABUS = G5

    def test_row11_failed_prerequisite_blocks_quiz_and_offers_it(self):
        self.set_status("A", status=P)
        self.set_status("B", status=F)
        self.app.select_topic("C")
        self.assertEqual(self.sidebar_label("Start Quiz").cget("bg"), DISABLED_BUTTON_BG)
        self.assertIsNotNone(self.sidebar_label('Locked: pass "B" first.'))

        self.question.return_value = True               # user clicks "Yes"
        self.app.on_locked_quiz_clicked()
        self.assertEqual(self.app.quiz.current_topic_id, "B")


class TestG3(AppTestCase):
    """Rows 18, 19 and 23, on graph G3."""
    SYLLABUS = G3

    def test_row18_topic_without_prerequisites_is_the_root_cause(self):
        self.take_quiz("A", correctly=False)
        self.assertIn("Root cause found", self.popup.call_args[0][1])
        self.assertEqual(self.app.mode, "navigator")

    def test_row19_stack_returns_in_order(self):
        self.set_status("A", "B", "C", status=P)
        self.take_quiz("C", correctly=False)              # re-tests B
        self.answer_current_quiz(correctly=False)          # re-tests A
        self.assertEqual(self.app.quiz.recovery_stack, ["C", "B"])
        self.answer_current_quiz(correctly=True)           # pass A
        self.assertEqual(self.app.quiz.current_topic_id, "B")
        self.answer_current_quiz(correctly=True)           # pass B
        self.assertEqual(self.app.quiz.current_topic_id, "C")

    def test_row23_failed_retest_is_saved_as_failed(self):
        self.set_status("A", "B", "C", status=P)
        self.take_quiz("B", correctly=False)              # re-tests A
        self.assertEqual(self.app.quiz.current_topic_id, "A")
        self.answer_current_quiz(correctly=False)
        self.assertEqual(self.db.load_progress()["A"], F)


if __name__ == "__main__":
    unittest.main(verbosity=2)
