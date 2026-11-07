DAG-Based Physics Revision System
=================================

Requirements
------------
Python 3.10+ with tkinter (bundled with the python.org installer).
No third-party packages: only the standard library is used.

Running
-------
    python3 main.py

On first launch the SQLite database (physics_tutor.db) is created and
filled from nodes.json. Delete physics_tutor.db to reset all progress.
If nodes.json is invalid (unknown prerequisite, invalid answer index or
a circular prerequisite chain), an error is shown and nothing is saved.

Files
-----
    main.py      entry point: database set-up, validation, GUI launch
    database.py  DatabaseManager: schema, JSON import, progress, questions
    graph.py     Topic and Graph classes and all graph algorithms
    quiz.py      QuizManager: randomised quizzes, scoring, recovery stack
    gui.py       App: Tkinter split-screen interface
    layout.py    layered node positions for the canvas
    nodes.json   syllabus data supplied by the client

Success criteria -> code
------------------------
    SC1  JSON import, cycle detection   database.seed_from_json, Graph.detect_cycles
    SC2  split-screen UI                App._build_layout
    SC3  subgraph view                  Graph.get_subgraph, Graph.transitive_reduction
    SC4  quiz gatekeeping               Graph.can_start_quiz, Graph.find_failed_ancestor,
                                        App.on_locked_quiz_clicked (popup)
    SC5  randomised quiz                QuizManager.initialize_quiz
    SC6  knowledge gap diagnosis        Graph.find_gap
    SC7  recovery loop                  QuizManager.recovery_stack, App.handle_success/failure
    SC8  recursive lock                 Graph.apply_lock
    SC9  status overwrite               App.handle_failure, Graph.evaluate_unlock, Graph.reconcile_locks
    SC10 persistence                    DatabaseManager.save_progress(_batch), load_graph
    SC11 colour coding                  gui.STATUS_COLORS, App._draw_node

Tests
-----
    python3 -m unittest test_logic -v      19 unit tests (no display needed)
    python3 -m unittest test_gui_e2e -v    8 end-to-end GUI tests (needs a display)

Each test is named after the row of the test plan (Table 1 in the
documentation) that it checks. test_logic tests the algorithms on the
small example graphs G1-G6; test_gui_e2e starts the real application,
runs the same methods its buttons run, and checks the screen and the
database. Row 25 (colours) is checked by hand.
