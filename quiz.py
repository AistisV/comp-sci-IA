import random


class QuizManager:
    def __init__(self, db):
        self.db = db
        self.current_topic_id = None
        self.current_questions = []
        self.score = 0
        self.recovery_stack = []

    def initialize_quiz(self, topic_id: str) -> list:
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
        return self.total_questions > 0 and self.score == self.total_questions

    def push_recovery(self, topic_id: str) -> None:
        self.recovery_stack.append(topic_id)

    def pop_next_recovery_topic(self):
        if self.recovery_is_empty():
            return None
        return self.recovery_stack.pop()

    def recovery_is_empty(self) -> bool:
        return len(self.recovery_stack) == 0
