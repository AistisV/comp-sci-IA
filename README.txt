DAG Revision System
===================

Requirements
------------
Python 3.10+ with tkinter. Only the standard library is used.

Running
-------
    python3 main.py

On first launch, physics_tutor.db is created and filled from nodes.json.
Delete physics_tutor.db to reset all progress. If nodes.json is invalid
(unknown prerequisite, invalid answer or a circular chain), an error is
shown and nothing is saved.

Files
-----
    main.py      entry point: database set-up, validation, GUI launch
    database.py  DatabaseManager: schema, JSON import, progress, questions
    graph.py     Topic and Graph classes and the graph algorithms
    quiz.py      QuizManager: shuffled quizzes, scoring, recovery stack
    gui.py       App: the Tkinter interface
    layout.py    node positions on the canvas
    nodes.json   the client's syllabus

Success criteria
----------------
    SC1  import and validation     DatabaseManager.seed_from_json, Graph.detect_cycles
    SC2  split-screen interface    App._build_layout
    SC3  subgraph view             Graph.get_subgraph, Graph.transitive_reduction
    SC4  quiz gatekeeping          Graph.can_start_quiz, App.on_locked_quiz_clicked
    SC5  shuffled quiz             QuizManager.initialize_quiz, QuizManager.evaluate_attempt
    SC6  gap diagnosis             Graph.find_gap
    SC7  recovery stack            QuizManager.recovery_stack, App.handle_success
    SC8  recursive lock            Graph.apply_lock, Graph.evaluate_unlock
    SC9  status overwrite          App.handle_failure
    SC10 saved progress            DatabaseManager.save_progress, DatabaseManager.load_graph
    SC11 colour coding             gui.STATUS_COLORS, App._draw_node

Tests
-----
    python3 -m unittest -v test_logic test_gui_e2e

test_logic has 19 unit tests and test_gui_e2e has 9 end-to-end tests,
which need a display. Each test is named after its row in the test plan
(Table 1). Row 25 (colours) is checked by hand.
