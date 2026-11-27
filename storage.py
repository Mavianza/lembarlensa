"""Penyimpanan satu proyek dengan revisi dan mutasi SQLite atomik."""

from contextlib import contextmanager
from pathlib import Path
import sqlite3

from imaging import MAX_PHOTOS, InputError


class ConflictError(ValueError):
    """Proyek berubah setelah dibaca."""


class MissingPhoto(ValueError):
    """Foto tidak tersedia pada revisi yang diminta."""


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.session() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS project (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    title TEXT NOT NULL,
                    layout INTEGER NOT NULL CHECK (layout IN (2, 3)),
                    revision INTEGER NOT NULL CHECK (revision >= 0)
                );
                INSERT OR IGNORE INTO project VALUES (1, 'Dokumentasi foto', 2, 0);
                CREATE TABLE IF NOT EXISTS photos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ordinal INTEGER NOT NULL,
                    caption TEXT NOT NULL,
                    width INTEGER NOT NULL,
                    height INTEGER NOT NULL,
                    jpeg BLOB NOT NULL
                );
            """)

    @contextmanager
    def session(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def read(db, *, include_images=False):
        state = dict(db.execute("SELECT title, layout, revision FROM project").fetchone())
        columns = "id, caption, width, height, jpeg" if include_images else "id, caption, width, height"
        state["photos"] = [dict(row) for row in db.execute(f"SELECT {columns} FROM photos ORDER BY ordinal, id")]
        return state

    @staticmethod
    def check_revision(db, expected):
        current = db.execute("SELECT revision FROM project").fetchone()[0]
        if expected != current:
            raise ConflictError("Proyek sudah berubah. Muat ulang tampilan, lalu ulangi tindakan.")

    def snapshot(self, expected=None, *, include_images=False):
        with self.session() as db:
            db.execute("BEGIN")
            if expected is not None:
                self.check_revision(db, expected)
            return self.read(db, include_images=include_images)

    @contextmanager
    def change(self, expected):
        with self.session() as db:
            db.execute("BEGIN IMMEDIATE")
            self.check_revision(db, expected)
            yield db
            db.execute("UPDATE project SET revision = revision + 1")

    def add_photos(self, photos, expected, *, demo=False):
        with self.change(expected) as db:
            count, next_ordinal = db.execute("SELECT COUNT(*), COALESCE(MAX(ordinal), -1) + 1 FROM photos").fetchone()
            if demo and count:
                raise InputError("Foto contoh hanya dapat dimuat ketika proyek kosong.")
            if not photos or count + len(photos) > MAX_PHOTOS:
                raise InputError(f"Proyek menerima 1–{MAX_PHOTOS} foto.")
            db.executemany(
                "INSERT INTO photos (ordinal, caption, width, height, jpeg) VALUES (?, ?, ?, ?, ?)",
                [(next_ordinal + i, p.caption, p.width, p.height, p.jpeg) for i, p in enumerate(photos)],
            )
            if demo:
                db.execute("UPDATE project SET title = ?, layout = 2", ("Dokumentasi ruang praktik",))
        return self.snapshot()

    def settings(self, title, layout, expected):
        with self.change(expected) as db:
            db.execute("UPDATE project SET title = ?, layout = ?", (title, layout))
        return self.snapshot()

    def edit(self, photo_id, caption, expected):
        with self.change(expected) as db:
            if not db.execute("UPDATE photos SET caption = ? WHERE id = ?", (caption, photo_id)).rowcount:
                raise MissingPhoto("Foto sudah dihapus.")
        return self.snapshot()

    def remove(self, photo_id, expected):
        with self.change(expected) as db:
            if not db.execute("DELETE FROM photos WHERE id = ?", (photo_id,)).rowcount:
                raise MissingPhoto("Foto sudah dihapus.")
        return self.snapshot()

    def move(self, photo_id, direction, expected):
        with self.change(expected) as db:
            order = [tuple(row) for row in db.execute("SELECT id, ordinal FROM photos ORDER BY ordinal, id")]
            positions = {item[0]: index for index, item in enumerate(order)}
            if photo_id not in positions:
                raise MissingPhoto("Foto sudah dihapus.")
            index = positions[photo_id]
            neighbour = index + direction
            if not 0 <= neighbour < len(order):
                raise InputError("Foto sudah berada di tepi urutan.")
            first, second = order[index], order[neighbour]
            db.executemany("UPDATE photos SET ordinal = ? WHERE id = ?", [(second[1], first[0]), (first[1], second[0])])
        return self.snapshot()

    def image(self, photo_id):
        with self.session() as db:
            row = db.execute("SELECT jpeg FROM photos WHERE id = ?", (photo_id,)).fetchone()
            if row is None:
                raise MissingPhoto("Foto sudah dihapus.")
            return row["jpeg"]
