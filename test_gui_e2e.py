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
P, F = Topic.STATUS_PASSED, Topic.STATUS_FAILED


def topic(topic_id, parents=()):
    return {"id": topic_id, "name": topic_id, "parent_ids": list(parents),
            "questions": [{"text": "Q", "options": ["right", "wrong"], "correct_index": 0}]}


G3 = [topic("A"), topic("B", ["A"]), topic("C", ["B"])]
G4 = [topic("A"), topic("B", ["A"]), topic("D"), topic("C", ["B", "D"]), topic("E")]
G5 = [topic("A"), topic("B"), topic("C", ["A", "B"])]


class AppTestCase(unittest.TestCase):
    SYLLABUS = None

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



        # Popups are replaced with mocks so the tests do not wait for a click.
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
    def test_row07_graph_fits(self):
        width, height = self.app.canvas.winfo_width(), self.app.canvas.winfo_height()
        self.assertEqual(set(self.app.node_positions), set(self.app.graph.nodes))
        for x, y in self.app.node_positions.values():
            self.assertTrue(0 <= x <= width and 0 <= y <= height)

    def test_row14_no_answer(self):
        self.app.start_quiz("A.1.Vectors")
        self.app.on_submit_answer()
        self.popup.assert_called_once()
        self.assertEqual(self.app.current_question_index, 0)

    def test_row24_restart(self):
        self.take_quiz("A.1.Vectors", correctly=True)
        self.take_quiz("A.1.Disp_Vel", correctly=False)
        self.db.close()
        reopened = DatabaseManager(self.db_path)
        nodes = reopened.load_graph().nodes
        self.assertEqual(nodes["A.1.Vectors"].status, P)
        self.assertEqual(nodes["A.1.Disp_Vel"].status, F)
        self.assertEqual(nodes["A.1.Accel"].status, Topic.STATUS_LOCKED)
        reopened.close()


class TestG4(AppTestCase):
    SYLLABUS = G4

    def test_row09_click_again(self):
        self.app.select_topic("A")
        self.assertEqual(set(self.app.node_positions), {"A"})
        self.app.select_topic("A")
        self.assertEqual(set(self.app.node_positions), {"A", "B", "C", "D", "E"})

    def test_row16_blocked_return(self):
        self.set_status("A", "B", "D", status=F)
        self.take_quiz("C", correctly=False)
        self.assertEqual(self.app.quiz.current_topic_id, "A")
        self.answer_current_quiz(correctly=True)
        self.assertEqual(self.app.quiz.current_topic_id, "B")
        self.answer_current_quiz(correctly=True)
        self.assertEqual(self.app.quiz.current_topic_id, "D")
        self.answer_current_quiz(correctly=True)
        self.assertEqual(self.app.quiz.current_topic_id, "C")
        self.assertEqual(self.db.load_progress()["D"], P)


class TestG5(AppTestCase):
    SYLLABUS = G5

    def test_row11_locked_quiz(self):
        self.set_status("A", status=P)
        self.set_status("B", status=F)
        self.app.select_topic("C")
        self.assertEqual(self.sidebar_label("Start Quiz").cget("bg"), DISABLED_BUTTON_BG)
        self.assertIsNotNone(self.sidebar_label('Locked: pass "B" first.'))

        self.question.return_value = True
        self.app.on_locked_quiz_clicked()
        self.assertEqual(self.app.quiz.current_topic_id, "B")


class TestG3(AppTestCase):
    SYLLABUS = G3

    def test_row18_root_cause_popup(self):
        self.take_quiz("A", correctly=False)
        self.assertIn("Root cause found", self.popup.call_args[0][1])
        self.assertEqual(self.app.mode, "navigator")

    def test_row19_stack_order(self):
        self.set_status("A", "B", "C", status=P)
        self.take_quiz("C", correctly=False)
        self.answer_current_quiz(correctly=False)
        self.assertEqual(self.app.quiz.recovery_stack, ["C", "B"])
        self.answer_current_quiz(correctly=True)
        self.assertEqual(self.app.quiz.current_topic_id, "B")
        self.answer_current_quiz(correctly=True)
        self.assertEqual(self.app.quiz.current_topic_id, "C")

    def test_row23_failed_retest(self):
        self.set_status("A", "B", "C", status=P)
        self.take_quiz("B", correctly=False)
        self.assertEqual(self.app.quiz.current_topic_id, "A")
        self.answer_current_quiz(correctly=False)
        self.assertEqual(self.db.load_progress()["A"], F)


if __name__ == "__main__":
    unittest.main(verbosity=2)
