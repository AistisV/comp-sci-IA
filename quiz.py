"""
quiz.py - Quiz Logic module (QuizManager).

Runs a single quiz attempt (randomised question and option order,
scoring) and holds the recovery stack used to bring the student back
to a failed topic after its prerequisite has been re-tested.
"""

from __future__ import annotations

import random

PASS_THRESHOLD = 0.5  # fraction of questions that must be answered correctly


class QuizManager:
    """
    current_topic_id  : topic currently being quizzed
    current_questions : that topic's questions, in shuffled order
    score             : correct answers so far in this attempt
    recovery_stack    : LIFO stack of topics to return to (SC7)
    """

    def __init__(self, db):
        self.db = db
        self.current_topic_id: str | None = None
        self.current_questions: list[dict] = []
        self.score = 0
        self.recovery_stack: list[str] = []

    # ------------------------------------------------------------------
    # SC5: randomised quiz builder
    # ------------------------------------------------------------------

    def initialize_quiz(self, topic_id: str) -> list[dict]:
        """Loads a topic's questions, shuffles questions and options, resets the score."""
        self.current_topic_id = topic_id
        questions = self.db.get_questions(topic_id)
        random.shuffle(questions)
        for q in questions:
            correct_text = q["options"][q["correct_index"]]
            random.shuffle(q["options"])
            q["correct_index"] = q["options"].index(correct_text)
        self.current_questions = questions
        self.score = 0
        return questions

    @property
    def total_questions(self) -> int:
        return len(self.current_questions)

    def submit_answer(self, q_index: int, chosen_index: int) -> bool:
        correct = chosen_index == self.current_questions[q_index]["correct_index"]
        if correct:
            self.score += 1
        return correct

    def evaluate_attempt(self) -> bool:
        """True if at least PASS_THRESHOLD of the questions were answered correctly."""
        return self.total_questions > 0 and self.score >= self.total_questions * PASS_THRESHOLD

    # ------------------------------------------------------------------
    # SC7: recovery stack
    # ------------------------------------------------------------------

    def push_recovery(self, topic_id: str) -> None:
        self.recovery_stack.append(topic_id)

    def pop_next_recovery_topic(self) -> str | None:
        if self.recovery_stack:
            return self.recovery_stack.pop()
        return None

    def recovery_is_empty(self) -> bool:
        return not self.recovery_stack
