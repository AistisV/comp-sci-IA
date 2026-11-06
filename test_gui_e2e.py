"""
test_gui_e2e.py - end-to-end tests that drive the real Tkinter App
through its own callbacks (selecting topics, answering quizzes) and
check both the on-screen state and what was saved to the database.

Needs a display. On a headless Linux machine run it under Xvfb:
    Xvfb :99 &
    DISPLAY=:99 python3 -m unittest test_gui_e2e -v
"""

import json
import os
import tempfile
import tkinter as tk
import unittest
from unittest.mock import ANY, patch

from database import DatabaseManager
from graph import Topic
from gui import App, DISABLED_BUTTON_BG
from quiz import QuizManager

NODES_JSON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "nodes.json")
P, F, L, U = Topic.STATUS_PASSED, Topic.STATUS_FAILED, Topic.STATUS_LOCKED, Topic.STATUS_UNTESTED


class AppTestCase(unittest.TestCase):
    SYLLABUS = NODES_JSON      # which syllabus file the app is started with

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test.db")
        self.db = DatabaseManager(self.db_path)
        self.db.initialise_db()
        self.db.seed_from_json(self.SYLLABUS)

        self.root = tk.Tk()
        self.app = App(self.root, self.db.load_graph(), self.db, QuizManager(self.db))
        self.root.update()

        # Popups would block the test, so they are replaced with mocks.
        self.popup = patch("tkinter.messagebox.showinfo").start()
        self.question = patch("tkinter.messagebox.askyesno", return_value=False).start()

    def tearDown(self):
        patch.stopall()
        self.root.destroy()
        self.db.close()
        self.temp_dir.cleanup()

    # helpers ----------------------------------------------------------

    def set_status(self, *topic_ids, status):
        for topic_id in topic_ids:
            self.app.graph.nodes[topic_id].update_status(status)
            self.db.save_progress(topic_id, status)

    def status(self, topic_id):
        return self.app.graph.nodes[topic_id].status

    def answer_current_quiz(self, correctly: bool):
        """Answers every question of the active quiz, then stops."""
        topic_id = self.app.quiz.current_topic_id
        while self.app.mode == "quiz" and self.app.quiz.current_topic_id == topic_id:
            q = self.app.quiz.current_questions[self.app.current_question_index]
            right = q["correct_index"]
            self.app.selected_option_index.set(right if correctly else (right + 1) % len(q["options"]))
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


class TestNavigation(AppTestCase):
    """SC2, SC3"""

    def test_full_graph_fits_canvas_without_scrollbars(self):
        width, height = self.app.canvas.winfo_width(), self.app.canvas.winfo_height()
        self.assertEqual(set(self.app.node_positions), set(self.app.graph.nodes))
        for x, y in self.app.node_positions.values():
            self.assertTrue(0 <= x <= width and 0 <= y <= height)

        def has_scrollbar(widget):
            return isinstance(widget, tk.Scrollbar) or any(map(has_scrollbar, widget.winfo_children()))
        self.assertFalse(has_scrollbar(self.root))

    def test_selecting_a_topic_shows_only_its_subgraph(self):
        self.app.select_topic("A.1.Projectile")
        expected, _ = self.app.graph.get_subgraph("A.1.Projectile")
        self.assertEqual(set(self.app.node_positions), expected)
        self.assertLess(len(expected), len(self.app.graph.nodes))

    def test_clicking_selected_topic_again_shows_full_graph(self):
        self.app.select_topic("A.1.Projectile")
        self.app.select_topic("A.1.Projectile")
        self.assertIsNone(self.app.selected_topic_id)
        self.assertEqual(set(self.app.node_positions), set(self.app.graph.nodes))

    def test_canvas_clicks_are_ignored_during_a_quiz(self):
        self.app.start_quiz("A.1.Vectors")
        self.app.on_node_click("A.3.Power")
        self.assertEqual(self.app.mode, "quiz")
        self.assertEqual(self.app.quiz.current_topic_id, "A.1.Vectors")


class TestGatekeeping(AppTestCase):
    """SC4"""

    def test_untested_prerequisite_leaves_start_quiz_enabled(self):
        self.app.select_topic("A.1.Disp_Vel")
        self.assertNotEqual(self.sidebar_label("Start Quiz").cget("bg"), DISABLED_BUTTON_BG)

    def test_failed_prerequisite_disables_start_quiz_and_names_it(self):
        self.set_status("A.1.Accel", status=F)
        self.set_status("A.2.Newton_Laws", "A.2.Momentum", status=L)
        self.app.select_topic("A.2.Momentum")

        button = self.sidebar_label("Start Quiz")
        self.assertEqual(button.cget("bg"), DISABLED_BUTTON_BG)
        self.assertIsNotNone(self.sidebar_label('Locked: pass "Acceleration" first.'))

        # Fig 15: clicking the grey button asks whether to go to the blocking quiz
        self.root.update()
        button.event_generate("<Button-1>")
        self.root.update()
        self.question.assert_called_once()
        self.assertIn('"Acceleration"', self.question.call_args[0][1])
        self.assertEqual(self.app.mode, "navigator")      # answered "No"

    def test_take_me_there_starts_the_blocking_quiz(self):
        self.set_status("A.1.Accel", status=F)
        self.set_status("A.2.Newton_Laws", "A.2.Momentum", status=L)
        self.app.select_topic("A.2.Momentum")
        self.question.return_value = True                  # answered "Yes"
        self.app.on_locked_quiz_clicked()
        self.assertEqual(self.app.mode, "quiz")
        self.assertEqual(self.app.quiz.current_topic_id, "A.1.Accel")


class TestQuizFlow(AppTestCase):
    """SC5, SC10, SC11"""

    def test_passing_a_quiz_saves_status(self):
        self.take_quiz("A.1.Vectors", correctly=True)
        self.assertEqual(self.status("A.1.Vectors"), P)
        self.assertEqual(self.db.load_progress()["A.1.Vectors"], P)
        self.assertEqual(self.app.mode, "navigator")

    def test_passing_a_topic_passes_its_ancestors(self):
        self.take_quiz("A.1.Projectile", correctly=True)
        for topic_id in ["A.1.Projectile", "A.1.SUVAT", "A.1.Accel", "A.1.Disp_Vel", "A.1.Vectors"]:
            self.assertEqual(self.db.load_progress()[topic_id], P)

    def test_submitting_without_an_answer_is_rejected(self):
        self.app.start_quiz("A.1.Vectors")
        self.app.on_submit_answer()
        self.popup.assert_called_once()
        self.assertEqual(self.app.current_question_index, 0)
        self.assertEqual(self.app.quiz.score, 0)

    def test_topic_without_questions_cannot_start_a_quiz(self):
        self.db.connection.execute("DELETE FROM options WHERE question_id IN "
                                   "(SELECT question_id FROM questions WHERE topic_id = 'A.3.KE');")
        self.db.connection.execute("DELETE FROM questions WHERE topic_id = 'A.3.KE';")
        self.app.start_quiz("A.3.KE")
        self.popup.assert_called_once()
        self.assertEqual(self.app.mode, "navigator")

    def test_progress_survives_restart(self):
        self.take_quiz("A.1.Vectors", correctly=True)
        self.db.close()
        reopened = DatabaseManager(self.db_path)
        self.assertEqual(reopened.load_graph().nodes["A.1.Vectors"].status, P)
        reopened.close()
        self.db = DatabaseManager(self.db_path)     # so tearDown can close it


class TestFailureAndRecovery(AppTestCase):
    """SC6, SC7, SC8, SC9"""

    def test_failure_locks_descendants_and_steps_back_one_level(self):
        self.set_status("A.1.Vectors", "A.1.Disp_Vel", status=P)
        self.take_quiz("A.1.Accel", correctly=False)

        self.assertEqual(self.status("A.1.Accel"), F)
        for child in ["A.1.Graphs", "A.1.SUVAT", "A.2.Newton_Laws"]:
            self.assertEqual(self.db.load_progress()[child], L)
        self.assertEqual(self.app.quiz.current_topic_id, "A.1.Disp_Vel")
        self.assertEqual(self.app.quiz.recovery_stack, ["A.1.Accel"])

    def test_failed_retest_overwrites_passed_with_failed(self):
        """SC9: a previously Passed prerequisite that fails its re-test is saved as Failed."""
        self.set_status("A.1.Vectors", "A.1.Disp_Vel", status=P)
        self.take_quiz("A.1.Accel", correctly=False)        # -> re-tests Disp_Vel
        self.assertEqual(self.db.load_progress()["A.1.Disp_Vel"], P)
        self.answer_current_quiz(correctly=False)
        self.assertEqual(self.db.load_progress()["A.1.Disp_Vel"], F)

    def test_repeated_failures_walk_back_then_recover_in_order(self):
        self.set_status("A.1.Vectors", "A.1.Disp_Vel", status=P)
        self.take_quiz("A.1.Accel", correctly=False)        # -> tests Disp_Vel
        self.answer_current_quiz(correctly=False)           # -> tests Vectors
        self.assertEqual(self.app.quiz.current_topic_id, "A.1.Vectors")
        self.assertEqual(self.app.quiz.recovery_stack, ["A.1.Accel", "A.1.Disp_Vel"])
        self.assertEqual(self.status("A.1.Accel"), F)        # not overwritten by the lock

        self.answer_current_quiz(correctly=True)
        self.assertEqual(self.app.quiz.current_topic_id, "A.1.Disp_Vel")
        self.answer_current_quiz(correctly=True)
        self.assertEqual(self.app.quiz.current_topic_id, "A.1.Accel")
        self.answer_current_quiz(correctly=True)

        self.assertEqual(self.status("A.1.Accel"), P)
        self.assertTrue(self.app.quiz.recovery_is_empty())
        self.assertEqual(self.app.mode, "navigator")

    def test_failed_prerequisite_is_diagnosed_directly(self):
        self.set_status("A.1.Disp_Vel", "A.1.Accel", "A.1.SUVAT", status=P)
        self.set_status("A.1.Vectors", status=F)
        self.take_quiz("A.1.Projectile", correctly=False)
        self.assertEqual(self.app.quiz.current_topic_id, "A.1.Vectors")

        self.answer_current_quiz(correctly=True)
        self.assertEqual(self.app.quiz.current_topic_id, "A.1.Projectile")
        self.answer_current_quiz(correctly=True)
        self.assertEqual(self.status("A.1.Projectile"), P)

    def test_repassing_releases_whole_locked_branch(self):
        self.set_status("A.1.Vectors", "A.1.Disp_Vel", status=P)
        self.take_quiz("A.1.Disp_Vel", correctly=False)
        for topic_id in ["A.1.Accel", "A.2.Newton_Laws", "A.2.Momentum"]:
            self.assertEqual(self.status(topic_id), L)

        self.app.quiz.recovery_stack.clear()
        self.take_quiz("A.1.Disp_Vel", correctly=True)
        progress = self.db.load_progress()
        for topic_id in ["A.1.Accel", "A.2.Newton_Laws", "A.2.Momentum"]:
            self.assertEqual(progress[topic_id], U)
        self.assertTrue(self.app.graph.can_start_quiz("A.2.Newton_Laws"))


class TestTable1Examples(AppTestCase):
    """Rows 18, 19 and 23 of Table 1, run on graph G3 (A -> B -> C) from Figure 17."""

    @classmethod
    def setUpClass(cls):
        cls.g3_dir = tempfile.TemporaryDirectory()
        cls.SYLLABUS = os.path.join(cls.g3_dir.name, "g3.json")
        question = {"text": "Q", "options": ["right", "wrong"], "correct_index": 0}
        topics = [{"id": "A", "name": "A", "parent_ids": [], "questions": [question]},
                  {"id": "B", "name": "B", "parent_ids": ["A"], "questions": [question]},
                  {"id": "C", "name": "C", "parent_ids": ["B"], "questions": [question]}]
        with open(cls.SYLLABUS, "w", encoding="utf-8") as f:
            json.dump(topics, f)

    @classmethod
    def tearDownClass(cls):
        cls.g3_dir.cleanup()

    def test_row18_topic_without_prerequisites_is_the_root_cause(self):
        self.take_quiz("A", correctly=False)
        self.assertIn("Root cause found", self.popup.call_args[0][1])
        self.assertEqual(self.app.mode, "navigator")

    def test_row19_stack_returns_in_order(self):
        self.set_status("A", "B", "C", status=P)
        self.take_quiz("C", correctly=False)              # -> re-tests B
        self.answer_current_quiz(correctly=False)          # -> re-tests A
        self.assertEqual(self.app.quiz.recovery_stack, ["C", "B"])
        self.answer_current_quiz(correctly=True)           # pass A
        self.assertEqual(self.app.quiz.current_topic_id, "B")
        self.answer_current_quiz(correctly=True)           # pass B
        self.assertEqual(self.app.quiz.current_topic_id, "C")

    def test_row23_failed_retest_is_saved_as_failed(self):
        self.set_status("A", "B", "C", status=P)
        self.take_quiz("B", correctly=False)              # -> re-tests A
        self.assertEqual(self.app.quiz.current_topic_id, "A")
        self.answer_current_quiz(correctly=False)
        self.assertEqual(self.db.load_progress()["A"], F)


if __name__ == "__main__":
    unittest.main(verbosity=2)
