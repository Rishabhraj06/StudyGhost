"""Unit tests for StudyGhost engines."""

import sqlite3
import zipfile
import pytest
from pathlib import Path
from studyghost.cli import main as cli_main
from studyghost.cheatsheet import CheatSheetEngine
from studyghost.mcq_gen import MCQGenerator
from studyghost.flashcards import FlashcardEngine
from studyghost.parser import LectureParser


SAMPLE_TEXT = """
Database Normalization: Normalization is the process of organizing data in a database to reduce redundancy.
First Normal Form (1NF): A relation is in 1NF if and only if all underlying domains contain only atomic values.
Second Normal Form (2NF): A relation is in 2NF if it is in 1NF and no non-prime attribute is dependent on any proper subset of any candidate key.
Third Normal Form (3NF): A relation is in 3NF if it is in 2NF and no non-prime attribute is transitively dependent on the primary key.
Boyce-Codd Normal Form (BCNF): BCNF is a stricter version of 3NF where every determinant must be a candidate key.
ACID Properties: ACID stands for Atomicity, Consistency, Isolation, and Durability.
Throughput is defined as the number of transactions processed per second.
"""


def test_cheatsheet_engine():
    sheet = CheatSheetEngine.generate(SAMPLE_TEXT, subject_title="DBMS Revision")
    assert sheet["title"] == "DBMS Revision"
    assert len(sheet["definitions"]) > 0
    assert any("Normalization" in d for d in sheet["definitions"])


def test_mcq_generator():
    questions = MCQGenerator.generate_questions(SAMPLE_TEXT, count=3)
    assert len(questions) == 3
    q = questions[0]
    assert len(q.options) == 4
    assert 0 <= q.correct_idx <= 3
    assert q.explanation != ""


def test_flashcard_engine():
    cards = FlashcardEngine.generate(SAMPLE_TEXT, max_cards=5)
    assert len(cards) > 0
    tsv = FlashcardEngine.to_tsv(cards)
    assert "\t" in tsv
    assert "studyghost" in tsv or "exam-core" in tsv


def test_parser_plaintext(tmp_path):
    test_file = tmp_path / "notes.txt"
    test_file.write_text("Binary search is an efficient search algorithm with O(log n) time complexity.", encoding="utf-8")
    extracted = LectureParser.extract_text(test_file)
    assert "Binary search" in extracted


def test_sm2_schedule_and_valid_apkg_export(tmp_path: Path):
    step1 = FlashcardEngine.compute_sm2(quality=4, repetitions=0, interval_days=1, ease_factor=2.5)
    step2 = FlashcardEngine.compute_sm2(
        quality=5,
        repetitions=int(step1["repetitions"]),
        interval_days=int(step1["interval_days"]),
        ease_factor=float(step1["ease_factor"]),
    )
    assert step1["interval_days"] == 1
    assert step2["interval_days"] == 6
    assert float(step2["ease_factor"]) > 2.5

    cards = FlashcardEngine.generate(SAMPLE_TEXT, max_cards=4)
    tsv_sm2 = FlashcardEngine.to_tsv(cards, include_sm2=True)
    assert "ivl:" in tsv_sm2 and "due:" in tsv_sm2

    apkg_path = FlashcardEngine.to_apkg(cards, tmp_path / "dbms.apkg", deck_name="DBMS Finals")
    assert apkg_path.exists()
    with zipfile.ZipFile(apkg_path, "r") as zf:
        assert "collection.anki2" in zf.namelist()
        assert "media" in zf.namelist()
        zf.extract("collection.anki2", tmp_path)

    conn = sqlite3.connect(tmp_path / "collection.anki2")
    try:
        notes_count = conn.execute("SELECT count(*) FROM notes").fetchone()[0]
        cards_rows = conn.execute("SELECT ivl, factor FROM cards").fetchall()
        assert notes_count == len(cards)
        assert all(ivl >= 1 and factor >= 1300 for ivl, factor in cards_rows)
    finally:
        conn.close()


def test_markdown_quiz_runner_and_cli(tmp_path: Path, monkeypatch, capsys):
    notes = tmp_path / "lecture.txt"
    notes.write_text(SAMPLE_TEXT, encoding="utf-8")
    quiz_md = tmp_path / "quiz.md"
    apkg_file = tmp_path / "cards.apkg"

    questions = MCQGenerator.generate_questions(SAMPLE_TEXT, count=3)
    expected = ",".join(chr(65 + q.correct_idx) for q in questions)

    monkeypatch.setattr(
        "sys.argv",
        ["studyghost", "quiz", str(notes), "-n", "3", "--answers", expected, "--export-md", str(quiz_md)],
    )
    cli_main()
    out = capsys.readouterr().out
    assert "Score: 3/3 (100.0%)" in out
    assert quiz_md.exists() and "## Answer Key" in quiz_md.read_text(encoding="utf-8")

    monkeypatch.setattr("sys.argv", ["studyghost", "cards", str(notes), "--apkg", str(apkg_file)])
    cli_main()
    assert apkg_file.exists()
