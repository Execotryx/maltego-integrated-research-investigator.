"""Local case ledger. Human decisions apply to the exact candidate displayed."""
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import time
import uuid

from .ingest import normalize
from .model import Invalid, case_key, decode, digest, encode, line, validate

DDL = """
CREATE TABLE IF NOT EXISTS cases (
    id TEXT PRIMARY KEY, evidence TEXT NOT NULL, refs TEXT NOT NULL,
    fingerprint TEXT NOT NULL, created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    case_id TEXT PRIMARY KEY REFERENCES cases(id), owner TEXT NOT NULL, expires REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS proposals (
    token TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id),
    body TEXT NOT NULL, source TEXT NOT NULL, created TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'pending' CHECK (state IN ('pending','approved','rejected')),
    reviewer TEXT, decided TEXT, note TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS one_approved ON proposals(case_id) WHERE state='approved';
"""


def now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def database(path, *, create=False, readonly=False):
    """Use read-only connections for graph output and never silently create missing cases."""
    path = Path(path).expanduser().resolve()
    if create:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.touch(mode=0o600, exist_ok=True)
    mode = "ro" if readonly else "rw"
    if not path.is_file():
        raise Invalid("No case database. Import a snapshot first.")
    db = sqlite3.connect(f"{path.as_uri()}?mode={mode}", uri=True, timeout=5)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        if create:
            db.executescript(DDL)
        yield Store(db)
    finally:
        db.close()


class Store:
    def __init__(self, db):
        self.db = db

    def add(self, case, question, raw):
        snap, refs = normalize(case, question, raw)
        try:
            with self.db:
                self.db.execute("INSERT INTO cases VALUES(?,?,?,?,?)",
                                (case, encode(snap), encode(refs), digest([snap, refs]), now()))
        except sqlite3.IntegrityError as exc:
            raise Invalid("Case exists. Use a new case ID for a new snapshot.") from exc
        return snap

    def case(self, case):
        row = self.db.execute("SELECT * FROM cases WHERE id=?", (case_key(case),)).fetchone()
        if row is None:
            raise Invalid("Unknown case.")
        snapshot, refs = decode(row["evidence"]), decode(row["refs"])
        if digest([snapshot, refs]) != row["fingerprint"] or snapshot["case_id"] != case:
            raise Invalid("Changed case data. Re-import the original selection under a new ID.")
        return {"evidence": snapshot, "refs": refs, "created": row["created"],
                "fingerprint": row["fingerprint"]}

    def snapshot(self, case):
        return self.case(case)["evidence"]

    @contextmanager
    def reserve(self, case, timeout):
        """Keep two clicks from starting overlapping model runs on the same case."""
        owner = uuid.uuid4().hex
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self.snapshot(case)
            if self.db.execute("SELECT 1 FROM proposals WHERE case_id=? AND state != 'rejected'",
                               (case,)).fetchone():
                raise Invalid("Review or reject the existing proposal before requesting another.")
            self.db.execute("DELETE FROM runs WHERE expires < ?", (time.time(),))
            try:
                self.db.execute("INSERT INTO runs VALUES(?,?,?)", (case, owner, time.time()+timeout+60))
            except sqlite3.IntegrityError as exc:
                raise Invalid("A model request for this case is already in progress.") from exc
        try:
            yield
        finally:
            with self.db:
                self.db.execute("DELETE FROM runs WHERE owner=?", (owner,))

    def stage(self, case, proposal, source):
        data = self.case(case)
        validate(data["evidence"], proposal)
        token = digest([data["fingerprint"], source, proposal])
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self.db.execute("SELECT 1 FROM proposals WHERE case_id=? AND state='approved'", (case,)).fetchone():
                raise Invalid("This case already has an approved review. Start a new case.")
            try:
                self.db.execute("INSERT INTO proposals(token,case_id,body,source,created) VALUES(?,?,?,?,?)",
                                (token, case, encode(proposal), encode(source), now()))
            except sqlite3.IntegrityError as exc:
                raise Invalid("This exact proposal already exists. Inspect the case history.") from exc
        return token

    def _checked(self, data, row):
        body = validate(data["evidence"], decode(row["body"]))
        source = decode(row["source"])
        if digest([data["fingerprint"], source, body]) != row["token"]:
            raise Invalid("Proposal or source changed since staging.")
        return {**dict(row), "body": body, "source": source}

    def inspect(self, case):
        data = self.case(case)
        rows = self.db.execute("SELECT * FROM proposals WHERE case_id=? ORDER BY rowid", (case,))
        return {**data, "snapshot": digest(data["evidence"]),
                "proposals": [self._checked(data, row) for row in rows]}

    def decide(self, case, token, approve, reviewer, note=None):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            data = self.case(case)
            row = self.db.execute("SELECT * FROM proposals WHERE case_id=? AND token=? AND state='pending'",
                                  (case, token)).fetchone()
            if row is None:
                raise Invalid("No pending proposal matching this case and full review token.")
            self._checked(data, row)
            try:
                self.db.execute("UPDATE proposals SET state=?,reviewer=?,decided=?,note=? WHERE token=?",
                                ("approved" if approve else "rejected", line(reviewer, "Reviewer", 80),
                                 now(), line(note, "Decision note", 500) if note is not None else None, token))
            except sqlite3.IntegrityError as exc:
                raise Invalid("Another proposal has already been approved.") from exc

    def approved(self, case):
        data = self.case(case)
        row = self.db.execute("SELECT * FROM proposals WHERE case_id=? AND state='approved'", (case,)).fetchone()
        if row is None or not row["reviewer"] or not row["decided"]:
            raise Invalid("No approved review.")
        return data["evidence"], self._checked(data, row)
