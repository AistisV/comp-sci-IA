"""
database.py - Data Management module (DatabaseManager).

Creates the SQLite schema, seeds it once from the client's JSON
syllabus file, and handles all reads and writes of topics, edges,
progress, questions and options. Topic and progress data are kept in
separate tables so that a multi-user version would only need to add a
user_id column to progress.
"""

from __future__ import annotations

import json
import sqlite3

from graph import Graph, Topic

SCHEMA = """
CREATE TABLE IF NOT EXISTS topics (
    topic_id TEXT PRIMARY KEY,
    name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS edges (
    parent_id TEXT NOT NULL,
    child_id TEXT NOT NULL,
    PRIMARY KEY (parent_id, child_id),
    FOREIGN KEY (parent_id) REFERENCES topics(topic_id),
    FOREIGN KEY (child_id) REFERENCES topics(topic_id)
);

CREATE TABLE IF NOT EXISTS progress (
    topic_id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    FOREIGN KEY (topic_id) REFERENCES topics(topic_id)
);

CREATE TABLE IF NOT EXISTS questions (
    question_id INTEGER PRIMARY KEY AUTOINCREMENT,
    topic_id TEXT NOT NULL,
    question_text TEXT NOT NULL,
    FOREIGN KEY (topic_id) REFERENCES topics(topic_id)
);

CREATE TABLE IF NOT EXISTS options (
    option_id INTEGER PRIMARY KEY AUTOINCREMENT,
    question_id INTEGER NOT NULL,
    option_text TEXT NOT NULL,
    is_correct BOOLEAN NOT NULL,
    FOREIGN KEY (question_id) REFERENCES questions(question_id)
);
"""


class InvalidSyllabusError(ValueError):
    """Raised when the JSON syllabus cannot be loaded as a valid DAG."""


class DatabaseManager:
    def __init__(self, db_path: str = "physics_tutor.db"):
        self.connection = sqlite3.connect(db_path)
        self.connection.execute("PRAGMA foreign_keys = ON;")

    def initialise_db(self) -> None:
        self.connection.executescript(SCHEMA)
        self.connection.commit()

    def is_seeded(self) -> bool:
        cur = self.connection.execute("SELECT COUNT(*) FROM topics;")
        return cur.fetchone()[0] > 0

    # ------------------------------------------------------------------
    # SC1: JSON import and validation
    # ------------------------------------------------------------------

    def seed_from_json(self, file_path: str) -> None:
        """
        Copies the JSON syllabus into the database the first time the
        app runs. All topics are inserted before any edges so that every
        foreign key already exists. The data is checked for unknown
        prerequisite ids, invalid answer indices and cycles before it is
        committed; if any check fails, nothing is saved and
        InvalidSyllabusError is raised.
        """
        if self.is_seeded():
            return

        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        topic_ids = {topic["id"] for topic in data}
        cur = self.connection.cursor()
        try:
            for topic in data:
                cur.execute("INSERT INTO topics (topic_id, name) VALUES (?, ?);",
                            (topic["id"], topic["name"]))
                cur.execute("INSERT INTO progress (topic_id, status) VALUES (?, ?);",
                            (topic["id"], Topic.STATUS_UNTESTED))

            for topic in data:
                for parent_id in topic.get("parent_ids", []):
                    if parent_id not in topic_ids:
                        raise InvalidSyllabusError(
                            f'"{topic["id"]}" lists unknown prerequisite "{parent_id}".')
                    cur.execute("INSERT INTO edges (parent_id, child_id) VALUES (?, ?);",
                                (parent_id, topic["id"]))

                for q in topic.get("questions", []):
                    if not 0 <= q["correct_index"] < len(q["options"]):
                        raise InvalidSyllabusError(
                            f'A question in "{topic["id"]}" has no valid correct answer.')
                    cur.execute("INSERT INTO questions (topic_id, question_text) VALUES (?, ?);",
                                (topic["id"], q["text"]))
                    question_id = cur.lastrowid
                    for i, option_text in enumerate(q["options"]):
                        cur.execute(
                            "INSERT INTO options (question_id, option_text, is_correct) "
                            "VALUES (?, ?, ?);",
                            (question_id, option_text, i == q["correct_index"]))

            if self.load_graph().detect_cycles():
                raise InvalidSyllabusError("The prerequisites contain a circular chain.")

            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise

    def load_graph(self) -> Graph:
        """Builds a Graph from the stored topics, their statuses and edges."""
        graph = Graph()
        cur = self.connection.execute(
            "SELECT t.topic_id, t.name, p.status "
            "FROM topics t JOIN progress p ON t.topic_id = p.topic_id;")
        for topic_id, name, status in cur.fetchall():
            graph.add_topic(Topic(topic_id, name, status))

        cur = self.connection.execute("SELECT parent_id, child_id FROM edges;")
        for parent_id, child_id in cur.fetchall():
            graph.add_edge(parent_id, child_id)
        return graph

    # ------------------------------------------------------------------
    # SC10: progress persistence
    # ------------------------------------------------------------------

    def save_progress(self, topic_id: str, status: str) -> None:
        self.connection.execute("UPDATE progress SET status = ? WHERE topic_id = ?;",
                                (status, topic_id))
        self.connection.commit()

    def save_progress_batch(self, topic_ids: list, status: str) -> None:
        """Updates many topics in one transaction (used after apply_lock)."""
        for topic_id in topic_ids:
            self.connection.execute("UPDATE progress SET status = ? WHERE topic_id = ?;",
                                    (status, topic_id))
        self.connection.commit()

    def load_progress(self) -> dict:
        cur = self.connection.execute("SELECT topic_id, status FROM progress;")
        return dict(cur.fetchall())

    # ------------------------------------------------------------------
    # SC5: quiz questions
    # ------------------------------------------------------------------

    def get_questions(self, topic_id: str) -> list:
        """
        Returns a topic's questions as dictionaries:
            {"text": str, "options": [str, ...], "correct_index": int}
        """
        questions = []
        cur = self.connection.execute(
            "SELECT question_id, question_text FROM questions WHERE topic_id = ?;",
            (topic_id,))
        for question_id, text in cur.fetchall():
            rows = self.connection.execute(
                "SELECT option_text, is_correct FROM options "
                "WHERE question_id = ? ORDER BY option_id;",
                (question_id,)).fetchall()
            options = []
            correct_index = None
            for i in range(len(rows)):
                option_text, is_correct = rows[i]
                options.append(option_text)
                if is_correct:
                    correct_index = i
            questions.append({"text": text, "options": options,
                              "correct_index": correct_index})
        return questions

    def close(self) -> None:
        self.connection.close()
