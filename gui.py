"""
gui.py - Graphical User Interface module (App).

Split-screen Tkinter interface:
  - left: a canvas drawing the full graph, or the selected topic's
    subgraph, with nodes coloured by status
  - right: a sidebar that switches between "navigator" mode (topic
    list and Start Quiz button) and "quiz" mode (the active quiz)

All graph logic is in graph.py, persistence in database.py and quiz
scoring in quiz.py; this module only handles drawing and user events.

Colours are set explicitly on every widget, and buttons are drawn as
clickable Labels, because macOS ignores custom colours on tk.Button.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox

from graph import Topic
from layout import NODE_H, NODE_W, calculate_layout, compute_depth

# SC11: status colour coding
STATUS_COLORS = {
    Topic.STATUS_PASSED: "#8FD98F",
    Topic.STATUS_FAILED: "#F0A0A0",
    Topic.STATUS_UNTESTED: "#FFFFFF",
    Topic.STATUS_LOCKED: "#9A9A9A",
}
STATUS_TEXT_COLORS = {
    Topic.STATUS_PASSED: "#0B3D0B",
    Topic.STATUS_FAILED: "#5C0A0A",
    Topic.STATUS_UNTESTED: "#111111",
    Topic.STATUS_LOCKED: "#FFFFFF",
}
SELECTED_OUTLINE = "#2563EB"
DEFAULT_OUTLINE = "#444444"
EDGE_COLOR = "#888888"

SIDEBAR_BG = "#DADADA"
LEGEND_BG = "#FAFAFA"
BODY_TEXT = "#111111"
MUTED_TEXT = "#333333"
WARNING_TEXT = "#8A1F1F"

START_BUTTON_BG = "#2E8B3D"
SUBMIT_BUTTON_BG = "#2563EB"
DISABLED_BUTTON_BG = "#B5B5B5"
DISABLED_BUTTON_TEXT = "#EFEFEF"

APP_TITLE = "DAG Revision System"


class App:
    def __init__(self, root: tk.Tk, graph, db, quiz):
        self.root = root
        self.graph = graph
        self.db = db
        self.quiz = quiz

        self.mode = "navigator"                       # "navigator" or "quiz"
        self.selected_topic_id = None
        self.node_positions = {}
        self.current_question_index = 0
        self.selected_option_index = None

        self.root.title(APP_TITLE)
        self.root.geometry("1200x780")
        self.root.configure(bg="white")
        self._build_layout()
        self.render_graph()
        self.switch_sidebar("navigator")
        self.canvas.bind("<Configure>", self.on_resize)

    def on_resize(self, event) -> None:
        self.render_graph()

    # ------------------------------------------------------------------
    # SC2: split-screen layout
    # ------------------------------------------------------------------

    def _build_layout(self) -> None:
        body = tk.Frame(self.root, bg="white")
        body.pack(side="top", fill="both", expand=True)

        self.canvas = tk.Canvas(body, bg="white", highlightthickness=0)
        self.canvas.pack(side="left", fill="both", expand=True)

        self.sidebar = tk.Frame(body, width=300, bg=SIDEBAR_BG)
        self.sidebar.pack(side="right", fill="y")
        self.sidebar.pack_propagate(False)

        legend = tk.Frame(self.root, bg=LEGEND_BG)
        legend.pack(side="bottom", fill="x")
        legend_items = list(STATUS_COLORS.items())
        legend_items.append(("Selected", "white"))
        for label, color in legend_items:
            if label == "Selected":
                border = SELECTED_OUTLINE
            else:
                border = EDGE_COLOR
            swatch = tk.Canvas(legend, width=14, height=14, highlightthickness=1,
                               highlightbackground=border)
            swatch.create_rectangle(0, 0, 14, 14, fill=color, outline="")
            swatch.pack(side="left", padx=(10, 3), pady=6)
            tk.Label(legend, text=label, bg=LEGEND_BG, fg=BODY_TEXT,
                     font=("Helvetica", 11)).pack(side="left")

    def _make_button(self, parent, text: str, bg: str, command, enabled: bool = True) -> tk.Label:
        """A Label that acts as a button; a disabled one is drawn grey."""
        if enabled:
            button = tk.Label(parent, text=text, bg=bg, fg="white",
                              font=("Helvetica", 13, "bold"), pady=8, cursor="hand2")
        else:
            button = tk.Label(parent, text=text, bg=DISABLED_BUTTON_BG, fg=DISABLED_BUTTON_TEXT,
                              font=("Helvetica", 13, "bold"), pady=8)
        button.bind("<Button-1>", lambda event: command())
        return button

    def show_alert(self, message: str) -> None:
        messagebox.showinfo(APP_TITLE, message)

    # ------------------------------------------------------------------
    # SC3 / SC11: graph canvas
    # ------------------------------------------------------------------

    def render_graph(self) -> None:
        """
        Draws the full graph, or only the selected topic's subgraph (SC3).
        Only the transitive reduction of the edges is drawn: an arrow that
        is implied by a longer chain of arrows is left out, so every arrow
        joins two neighbouring layers and none is hidden behind a topic.
        """
        self.canvas.delete("all")

        if self.selected_topic_id:
            visible_ids, _ = self.graph.get_subgraph(self.selected_topic_id)
        else:
            visible_ids = set(self.graph.nodes)

        canvas_w = max(self.canvas.winfo_width(), 400)
        canvas_h = max(self.canvas.winfo_height(), 300)
        self.node_positions = calculate_layout(visible_ids, self.graph, canvas_w, canvas_h)

        for parent_id, child_id in self.graph.transitive_reduction(visible_ids):
            x1, y1 = self.node_positions[parent_id]
            x2, y2 = self.node_positions[child_id]
            self.canvas.create_line(x1, y1 + NODE_H // 2, x2, y2 - NODE_H // 2,
                                    arrow=tk.LAST, fill=EDGE_COLOR)

        for topic_id, (x, y) in self.node_positions.items():
            self._draw_node(topic_id, x, y)

    def _draw_node(self, topic_id: str, x: float, y: float) -> None:
        topic = self.graph.nodes[topic_id]
        if topic_id == self.selected_topic_id:
            outline, outline_width = SELECTED_OUTLINE, 3
        else:
            outline, outline_width = DEFAULT_OUTLINE, 1
        if len(topic.name) <= 18:
            font_size = 11
        else:
            font_size = 10

        oval = self.canvas.create_oval(
            x - NODE_W // 2, y - NODE_H // 2, x + NODE_W // 2, y + NODE_H // 2,
            fill=STATUS_COLORS[topic.status], outline=outline, width=outline_width)
        text = self.canvas.create_text(
            x, y, text=topic.name, width=NODE_W - 24, justify="center",
            font=("Helvetica", font_size, "bold"), fill=STATUS_TEXT_COLORS[topic.status])

        # tid=topic_id stores this node's id in the click handler
        for item in (oval, text):
            self.canvas.tag_bind(item, "<Button-1>",
                                 lambda event, tid=topic_id: self.on_node_click(tid))

    # ------------------------------------------------------------------
    # Topic selection
    # ------------------------------------------------------------------

    def on_node_click(self, topic_id: str) -> None:
        if self.mode != "quiz":
            self.select_topic(topic_id)

    def select_topic(self, topic_id: str) -> None:
        """Selects a topic; clicking the already-selected topic deselects it."""
        if topic_id == self.selected_topic_id:
            self.deselect_topic()
            return
        self.selected_topic_id = topic_id
        self.render_graph()
        self.switch_sidebar("navigator")

    def deselect_topic(self) -> None:
        self.selected_topic_id = None
        self.render_graph()
        self.switch_sidebar("navigator")

    # ------------------------------------------------------------------
    # Sidebar
    # ------------------------------------------------------------------

    def switch_sidebar(self, mode: str) -> None:
        self.mode = mode
        for widget in self.sidebar.winfo_children():
            widget.destroy()
        if mode == "navigator":
            self._render_navigator_sidebar()
        else:
            self._render_quiz_sidebar()

    def _render_navigator_sidebar(self) -> None:
        tk.Label(self.sidebar, text="Topics", bg=SIDEBAR_BG, fg=BODY_TEXT,
                 font=("Helvetica", 13, "bold")).pack(pady=(10, 4))

        list_frame = tk.Frame(self.sidebar, bg=SIDEBAR_BG)
        list_frame.pack(fill="x", padx=8)
        for topic_id, topic in sorted(self.graph.nodes.items(), key=self._sidebar_order):
            row = tk.Label(list_frame, text=topic.name, anchor="w", padx=8, pady=6,
                           bg=STATUS_COLORS[topic.status], fg=STATUS_TEXT_COLORS[topic.status],
                           font=("Helvetica", 12), relief="flat", borderwidth=0)
            if topic_id == self.selected_topic_id:
                row.config(relief="solid", borderwidth=2)
            row.pack(fill="x", pady=2)
            row.bind("<Button-1>", lambda event, tid=topic_id: self.select_topic(tid))

        if not self.selected_topic_id:
            return

        # SC4: Start Quiz is disabled while a prerequisite is Failed or Locked
        if self.graph.can_start_quiz(self.selected_topic_id):
            button = self._make_button(self.sidebar, "Start Quiz", START_BUTTON_BG,
                                       self.on_start_quiz_clicked)
        else:
            tk.Label(self.sidebar, text=self._locked_message(), bg=SIDEBAR_BG, fg=WARNING_TEXT,
                     font=("Helvetica", 11), wraplength=270,
                     justify="left").pack(fill="x", padx=8, pady=(6, 0))
            button = self._make_button(self.sidebar, "Start Quiz", START_BUTTON_BG,
                                       self.on_locked_quiz_clicked, enabled=False)
        button.pack(fill="x", padx=8, pady=10)

    def _locked_message(self) -> str:
        failed_id = self.graph.find_topic_to_fix(self.selected_topic_id)
        if failed_id is None:
            return "Locked: a prerequisite has not been passed yet."
        return f'Locked: pass "{self.graph.nodes[failed_id].name}" first.'

    def on_start_quiz_clicked(self) -> None:
        self.start_quiz(self.selected_topic_id)

    def on_locked_quiz_clicked(self) -> None:
        """Explains why the quiz is locked and offers to open the blocking quiz (Figure 15)."""
        fix_id = self.graph.find_topic_to_fix(self.selected_topic_id)
        if fix_id is None or not self.graph.can_start_quiz(fix_id):
            self.show_alert(self._locked_message())
            return

        topic_name = self.graph.nodes[self.selected_topic_id].name
        fix_name = self.graph.nodes[fix_id].name
        message = (f'"{topic_name}" is locked because "{fix_name}" has not been passed.\n\n'
                   f'Take me to the "{fix_name}" quiz?')
        if messagebox.askyesno("Prerequisites Not Met", message):
            self.start_quiz(fix_id)

    def _render_quiz_sidebar(self) -> None:
        topic = self.graph.nodes[self.quiz.current_topic_id]
        question = self.quiz.current_questions[self.current_question_index]

        tk.Label(self.sidebar, text=topic.name, bg=SIDEBAR_BG, fg=BODY_TEXT,
                 font=("Helvetica", 14, "bold"), wraplength=270).pack(pady=(12, 0), padx=8)
        tk.Label(self.sidebar,
                 text=f"Question {self.current_question_index + 1} of {self.quiz.total_questions}",
                 bg=SIDEBAR_BG, fg=MUTED_TEXT, font=("Helvetica", 11)).pack(pady=(0, 8))
        tk.Label(self.sidebar, text=question["text"], bg="white", fg=BODY_TEXT,
                 wraplength=270, justify="left", relief="solid", borderwidth=1,
                 padx=10, pady=10).pack(fill="x", padx=8, pady=(0, 10))

        self.selected_option_index = tk.IntVar(value=-1)
        for i, option_text in enumerate(question["options"]):
            tk.Radiobutton(self.sidebar, text=option_text, value=i,
                           variable=self.selected_option_index, indicatoron=False,
                           bg="white", fg=BODY_TEXT, selectcolor="#BFDBFE",
                           activebackground="#E5E7EB", activeforeground=BODY_TEXT,
                           anchor="w", wraplength=250, font=("Helvetica", 12), pady=6,
                           relief="solid", borderwidth=1,
                           highlightthickness=0).pack(fill="x", padx=8, pady=2)

        self._make_button(self.sidebar, "Submit Answer", SUBMIT_BUTTON_BG,
                          self.on_submit_answer).pack(fill="x", padx=8, pady=14)

    # ------------------------------------------------------------------
    # Quiz flow (SC5)
    # ------------------------------------------------------------------

    def start_quiz(self, topic_id: str) -> None:
        if not self.quiz.initialize_quiz(topic_id):
            self.show_alert(f'"{self.graph.nodes[topic_id].name}" has no questions yet.')
            self.switch_sidebar("navigator")
            return
        self.selected_topic_id = topic_id
        self.current_question_index = 0
        self.switch_sidebar("quiz")
        self.render_graph()

    def on_submit_answer(self) -> None:
        chosen = self.selected_option_index.get()
        if chosen == -1:
            self.show_alert("Please select an answer before submitting.")
            return

        self.quiz.submit_answer(self.current_question_index, chosen)
        if self.current_question_index + 1 < self.quiz.total_questions:
            self.current_question_index += 1
            self.switch_sidebar("quiz")
        else:
            self.finish_quiz()

    def finish_quiz(self) -> None:
        topic_id = self.quiz.current_topic_id
        passed = self.quiz.evaluate_attempt()
        if passed:
            verdict = "Passed"
        else:
            verdict = "Failed"
        topic_name = self.graph.nodes[topic_id].name
        messagebox.showinfo("Quiz Complete",
                            f"{topic_name}\n{self.quiz.score} / {self.quiz.total_questions} "
                            f"correct\n\n{verdict}")
        if passed:
            self.handle_success(topic_id)
        else:
            self.handle_failure(topic_id)

    # ------------------------------------------------------------------
    # SC7: after a pass
    # ------------------------------------------------------------------

    def handle_success(self, topic_id: str) -> None:
        self.graph.nodes[topic_id].update_status(Topic.STATUS_PASSED)
        self.db.save_progress(topic_id, Topic.STATUS_PASSED)

        newly_passed = self.graph.cascade_pass_upward(topic_id)
        for ancestor_id in newly_passed:
            self.db.save_progress(ancestor_id, Topic.STATUS_PASSED)

        for passed_id in [topic_id] + newly_passed:
            for unlocked_id in self.graph.evaluate_unlock(passed_id):
                self.db.save_progress(unlocked_id, Topic.STATUS_UNTESTED)

        # Return to the most recent topic on the recovery stack, if any.
        next_topic = self.quiz.pop_next_recovery_topic()
        if next_topic:
            self.start_quiz(next_topic)
        else:
            self.selected_topic_id = topic_id
            self.switch_sidebar("navigator")
            self.render_graph()

    # ------------------------------------------------------------------
    # SC6 / SC7 / SC8 / SC9: after a fail
    # ------------------------------------------------------------------

    def handle_failure(self, topic_id: str) -> None:
        self.graph.nodes[topic_id].update_status(Topic.STATUS_FAILED)
        self.db.save_progress(topic_id, Topic.STATUS_FAILED)

        locked = self.graph.apply_lock(topic_id, set())
        if locked:
            self.db.save_progress_batch(list(locked), Topic.STATUS_LOCKED)

        gap_id, _ = self.graph.find_gap(topic_id)
        if gap_id == topic_id:
            self.show_alert(f'Root cause found: "{self.graph.nodes[topic_id].name}"')
            self.selected_topic_id = topic_id
            self.switch_sidebar("navigator")
            self.render_graph()
            return

        # Remember the failed topic so it is re-tested once the gap is passed.
        self.quiz.push_recovery(topic_id)
        self.show_alert(f'Launching diagnosis - testing: "{self.graph.nodes[gap_id].name}"')
        self.start_quiz(gap_id)

    def _sidebar_order(self, item) -> tuple:
        """Sorts the topic list like the graph: by layer, then by name."""
        topic_id, topic = item
        depth = compute_depth(topic_id, list(self.graph.nodes), self.graph, {})
        return depth, topic.name
