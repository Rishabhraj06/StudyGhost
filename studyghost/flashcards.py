"""Anki & SM-2 spaced-repetition flashcard generator and .apkg exporter."""

import csv
import hashlib
import io
import json
import re
import sqlite3
import tempfile
import time
import zipfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional


@dataclass
class Flashcard:
    front: str
    back: str
    tag: str = "studyghost"
    interval_days: int = 1
    ease_factor: float = 2.5
    repetitions: int = 0
    next_review: str = ""


class FlashcardEngine:
    """Creates Anki and SM-2 spaced-repetition flashcards & native .apkg decks."""

    @staticmethod
    def compute_sm2(
        quality: int = 4,
        repetitions: int = 0,
        interval_days: int = 1,
        ease_factor: float = 2.5,
    ) -> Dict[str, object]:
        """Compute next SuperMemo SM-2 review interval, repetitions, and ease factor."""
        q = max(0, min(5, int(quality)))
        if q < 3:
            new_reps = 0
            new_ivl = 1
        else:
            new_reps = repetitions + 1
            if repetitions == 0:
                new_ivl = 1
            elif repetitions == 1:
                new_ivl = 6
            else:
                new_ivl = max(1, round(interval_days * ease_factor))
        new_ef = max(1.3, round(ease_factor + (0.1 - (5 - q) * (0.08 + (5 - q) * 0.02)), 2))
        next_dt = (datetime.now(timezone.utc) + timedelta(days=new_ivl)).date().isoformat()
        return {
            "repetitions": new_reps,
            "interval_days": new_ivl,
            "ease_factor": new_ef,
            "next_review": next_dt,
        }

    @classmethod
    def generate(cls, text: str, max_cards: int = 10) -> List[Flashcard]:
        cards: List[Flashcard] = []
        lines = [l.strip() for l in text.splitlines() if l.strip()]

        # Pattern 1: Concept: Definition or Term - Definition
        pattern_split = re.compile(r"^([^:–—\-]+)[:–—\-]\s*(.+)$")

        for line in lines:
            m = pattern_split.match(line)
            if m:
                term, definition = m.groups()
                term = term.strip().lstrip("•*- 1234567890.")
                definition = definition.strip()
                if 2 < len(term) < 40 and len(definition) > 15:
                    cards.append(Flashcard(
                        front=f"What is {term}?",
                        back=definition,
                        tag="exam-core"
                    ))
            elif "is defined as" in line.lower() or "refers to" in line.lower():
                parts = re.split(r"is defined as|refers to", line, flags=re.IGNORECASE)
                if len(parts) == 2:
                    term = parts[0].strip().lstrip("•*- 1234567890.")
                    defn = parts[1].strip()
                    if 2 < len(term) < 40 and len(defn) > 15:
                        cards.append(Flashcard(
                            front=f"Define: {term}",
                            back=defn,
                            tag="definitions"
                        ))

        # Fallback if no structured definitions
        if len(cards) < 3:
            sentences = [s.strip() for s in text.split(".") if len(s.strip()) > 30]
            for s in sentences[:max_cards]:
                words = s.split()
                if len(words) > 6:
                    key = " ".join(words[:3])
                    cards.append(Flashcard(
                        front=f"Explain the concept regarding '{key}'...",
                        back=s,
                        tag="concepts"
                    ))

        result = cards[:max_cards]
        default_sm2 = cls.compute_sm2(quality=4)
        for c in result:
            c.interval_days = int(default_sm2["interval_days"])
            c.ease_factor = float(default_sm2["ease_factor"])
            c.repetitions = int(default_sm2["repetitions"])
            c.next_review = str(default_sm2["next_review"])
        return result

    @classmethod
    def to_tsv(cls, cards: List[Flashcard], include_sm2: bool = False) -> str:
        """Exports cards to Anki-compatible TSV format (optionally with SM-2 scheduling columns)."""
        output = io.StringIO()
        writer = csv.writer(output, delimiter="\t", lineterminator="\n")
        for c in cards:
            row = [c.front, c.back, c.tag]
            if include_sm2:
                row.extend([f"ivl:{c.interval_days}d", f"ef:{c.ease_factor}", f"due:{c.next_review}"])
            writer.writerow(row)
        return output.getvalue()

    @classmethod
    def to_apkg(cls, cards: List[Flashcard], output_path: Path, deck_name: str = "StudyGhost Deck") -> Path:
        """Build a valid SQLite + ZIP Anki `.apkg` deck with SM-2 card scheduling metadata."""
        out = Path(output_path).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        now_sec = int(time.time())
        deck_id = 1700000001000
        model_id = 1700000002000

        models_json = json.dumps({
            str(model_id): {
                "id": model_id,
                "name": "StudyGhost Basic",
                "type": 0,
                "mod": now_sec,
                "usn": -1,
                "sortf": 0,
                "did": deck_id,
                "tmpls": [{"name": "Card 1", "ord": 0, "qfmt": "{{Front}}", "afmt": "{{FrontSide}}<hr id=answer>{{Back}}", "bqfmt": "", "bafmt": ""}],
                "flds": [{"name": "Front", "ord": 0, "sticky": False, "rtl": False, "font": "Arial", "size": 20},
                         {"name": "Back", "ord": 1, "sticky": False, "rtl": False, "font": "Arial", "size": 20}],
                "css": ".card { font-family: arial; font-size: 20px; text-align: center; }",
            }
        })
        decks_json = json.dumps({
            "1": {"id": 1, "name": "Default", "mod": now_sec, "usn": -1, "desc": ""},
            str(deck_id): {"id": deck_id, "name": deck_name, "mod": now_sec, "usn": -1, "desc": "Generated by StudyGhost"},
        })

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "collection.anki2"
            conn = sqlite3.connect(db_path)
            try:
                cur = conn.cursor()
                cur.executescript(
                    """
                    CREATE TABLE col (id integer primary key, crt integer not null, mod integer not null, scm integer not null, ver integer not null, dty integer not null, usn integer not null, ls integer not null, conf text not null, models text not null, decks text not null, dconf text not null, tags text not null);
                    CREATE TABLE notes (id integer primary key, guid text not null, mid integer not null, mod integer not null, usn integer not null, tags text not null, flds text not null, sfld text not null, csum integer not null, flags integer not null, data text not null);
                    CREATE TABLE cards (id integer primary key, nid integer not null, did integer not null, ord integer not null, mod integer not null, usn integer not null, type integer not null, queue integer not null, due integer not null, ivl integer not null, factor integer not null, reps integer not null, lapses integer not null, left integer not null, odue integer not null, odid integer not null, flags integer not null, data text not null);
                    CREATE TABLE revlog (id integer primary key, cid integer not null, usn integer not null, ease integer not null, ivl integer not null, lastIvl integer not null, factor integer not null, time integer not null, type integer not null);
                    CREATE TABLE graves (usn integer not null, oid integer not null, type integer not null);
                    """
                )
                cur.execute(
                    "INSERT INTO col VALUES (1, ?, ?, ?, 11, 0, 0, 0, '{}', ?, ?, '{}', '{}')",
                    (now_sec, now_sec * 1000, now_sec * 1000, models_json, decks_json),
                )
                for idx, card in enumerate(cards, start=1):
                    nid = now_sec * 1000 + idx
                    cid = nid + 10000
                    guid = hashlib.sha1(f"{card.front}:{card.back}:{idx}".encode("utf-8")).hexdigest()[:10]
                    flds = f"{card.front}\x1f{card.back}"
                    csum = int(hashlib.sha1(card.front.encode("utf-8")).hexdigest()[:8], 16)
                    cur.execute(
                        "INSERT INTO notes VALUES (?, ?, ?, ?, -1, ?, ?, ?, ?, 0, '')",
                        (nid, guid, model_id, now_sec, f" {card.tag} ", flds, card.front, csum),
                    )
                    factor_permille = int(round(card.ease_factor * 1000))
                    cur.execute(
                        "INSERT INTO cards VALUES (?, ?, ?, 0, ?, -1, 0, 0, ?, ?, ?, ?, 0, 0, 0, 0, 0, '')",
                        (cid, nid, deck_id, now_sec, idx, card.interval_days, factor_permille, card.repetitions),
                    )
                conn.commit()
            finally:
                conn.close()

            with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.write(db_path, arcname="collection.anki2")
                zf.writestr("media", "{}")
        return out
