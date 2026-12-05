"""StudyGhost Command Line Interface."""

import argparse
import sys
from pathlib import Path

from studyghost.parser import LectureParser
from studyghost.cheatsheet import CheatSheetEngine
from studyghost.mcq_gen import MCQGenerator
from studyghost.flashcards import FlashcardEngine


def main():
    parser = argparse.ArgumentParser(
        prog="studyghost",
        description="Ghostwrite 1-page cheatsheets, Anki flashcards, and MCQ mock exams."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # cheat command
    cheat_parser = subparsers.add_parser("cheat", help="Generate condensed 1-page cheatsheet")
    cheat_parser.add_argument("file", help="Path to lecture note or textbook (TXT or PDF)")
    cheat_parser.add_argument("--title", default="Exam CheatSheet", help="Title for the summary")

    # mcq command
    mcq_parser = subparsers.add_parser("mcq", help="Generate exam simulation MCQs")
    mcq_parser.add_argument("file", help="Path to study file")
    mcq_parser.add_argument("-n", "--count", type=int, default=5, help="Number of questions")

    # flashcards command
    fc_parser = subparsers.add_parser("cards", help="Generate Anki-compatible flashcards")
    fc_parser.add_argument("file", help="Path to study file")
    fc_parser.add_argument("-o", "--output", help="Optional output TSV file")
    fc_parser.add_argument("--apkg", help="Export native Anki .apkg deck with SM-2 scheduling")
    fc_parser.add_argument("--deck", default="StudyGhost Deck", help="Deck name for .apkg export")
    fc_parser.add_argument("--sm2", action="store_true", help="Include SM-2 spaced-repetition metadata in TSV")

    # quiz command
    quiz_parser = subparsers.add_parser("quiz", help="Interactive or scripted Markdown quiz runner")
    quiz_parser.add_argument("file", help="Path to study file")
    quiz_parser.add_argument("-n", "--count", type=int, default=5, help="Number of questions")
    quiz_parser.add_argument("--answers", help="Comma-separated answers for scripted grading (e.g. A,C,B)")
    quiz_parser.add_argument("--export-md", help="Write clean Markdown quiz & answer key to file")

    args = parser.parse_args()

    try:
        text = LectureParser.extract_text(Path(args.file))
    except Exception as e:
        print(f"[Error] Failed to read source file: {e}", file=sys.stderr)
        sys.exit(1)

    if args.command == "cheat":
        sheet = CheatSheetEngine.generate(text, subject_title=args.title)
        print("=" * 60)
        print(f"👻 STUDYGHOST 1-PAGE CHEATSHEET: {sheet['title'].upper()}")
        print("=" * 60)
        print("\n[📖 CORE DEFINITIONS]")
        for d in sheet["definitions"]:
            print(f"  • {d}")
        print("\n[⚡ FORMULAS & PROTOCOLS]")
        for r in sheet["rules_and_formulas"]:
            print(f"  • {r}")
        print("\n[🎯 HIGH-YIELD EXAM HIGHLIGHTS]")
        for k in sheet["key_takeaways"]:
            print(f"  • {k}")
        print("=" * 60)

    elif args.command == "mcq":
        questions = MCQGenerator.generate_questions(text, count=args.count)
        print("=" * 60)
        print(f"👻 STUDYGHOST MOCK EXAM ({len(questions)} QUESTIONS)")
        print("=" * 60)
        for q in questions:
            print(f"\n{q.prompt}")
            for opt in q.options:
                print(f"   {opt}")
            print(f"   -> [Answer]: {q.explanation}")
        print("=" * 60)

    elif args.command == "quiz":
        questions = MCQGenerator.generate_questions(text, count=args.count)
        if args.export_md:
            md = MCQGenerator.to_markdown(questions, title=f"StudyGhost Quiz: {Path(args.file).stem}")
            Path(args.export_md).write_text(md, encoding="utf-8")
            print(f"[StudyGhost] Exported Markdown quiz -> {args.export_md}")

        if args.answers is not None:
            responses = [a.strip() for a in args.answers.split(",")]
        elif not args.export_md:
            responses = []
            for q in questions:
                print(f"\n{q.prompt}")
                for opt in q.options:
                    print(f"  {opt}")
                responses.append(input("Your answer (A/B/C/D): "))
        else:
            return

        graded = MCQGenerator.grade_answers(questions, responses)
        print(f"\nScore: {graded['score']}/{graded['total']} ({graded['percent']}%)")
        for d in graded["details"]:
            mark = "OK" if d["correct"] else f"MISS (expected {d['expected']})"
            print(f"  Q{d['id']}: {d['given']} -> {mark}")

    elif args.command == "cards":
        cards = FlashcardEngine.generate(text)
        if args.apkg:
            deck_path = FlashcardEngine.to_apkg(cards, Path(args.apkg), deck_name=args.deck)
            print(f"[StudyGhost] Exported {len(cards)} SM-2 Anki cards to {deck_path}")
        tsv = FlashcardEngine.to_tsv(cards, include_sm2=args.sm2)
        if args.output:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(tsv)
            print(f"[StudyGhost] Saved {len(cards)} Anki cards to {args.output}")
        elif not args.apkg:
            print(f"Generated {len(cards)} flashcards (Anki TSV format):\n")
            print(tsv)


if __name__ == "__main__":
    main()
