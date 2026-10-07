"""
main.py - Entry point.

Initialises and seeds the database, stops with an error popup if the
syllabus data is invalid (e.g. contains a cycle), then opens the GUI.
"""

import json
import os
import sqlite3
import sys
import tkinter as tk
from tkinter import messagebox

from database import DatabaseManager, InvalidSyllabusError
from gui import App
from quiz import QuizManager

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "physics_tutor.db")
JSON_PATH = os.path.join(BASE_DIR, "nodes.json")


def show_error_and_exit(message: str) -> None:
    root = tk.Tk()
    root.withdraw()
    messagebox.showerror("Invalid Syllabus Data", message)
    root.destroy()
    sys.exit(1)


def main() -> None:
    db = DatabaseManager(DB_PATH)
    db.initialise_db()
    try:
        db.seed_from_json(JSON_PATH)
    except (InvalidSyllabusError, sqlite3.IntegrityError, KeyError,
            json.JSONDecodeError) as error:
        db.close()
        show_error_and_exit(f"nodes.json could not be loaded:\n{error}\n\n"
                            "Fix the file and restart the application.")

    graph = db.load_graph()
    for topic_id in graph.reconcile_locks():
        db.save_progress(topic_id, graph.nodes[topic_id].status)

    root = tk.Tk()
    App(root, graph, db, QuizManager(db))
    try:
        root.mainloop()
    finally:
        db.close()


if __name__ == "__main__":
    main()
