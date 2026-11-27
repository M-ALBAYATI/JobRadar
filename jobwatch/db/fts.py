"""job_fts: job_posting uzerinde external-content FTS5 (Bolum 6).

Tetikleyiciler yalnizca kopyalar; title_norm/description_norm Python'da (core.text.fold)
uretilip satirla birlikte yazilir. Arama metni de ayni katlamadan gecer.
"""

from sqlalchemy import text
from sqlalchemy.engine import Engine

from jobwatch.core.text import fold

_COLS = "title, summary, description, title_norm, description_norm"
_NEW = "new.title, new.summary, new.description, new.title_norm, new.description_norm"
_OLD = "old.title, old.summary, old.description, old.title_norm, old.description_norm"

FTS_STATEMENTS = [
    f"""CREATE VIRTUAL TABLE IF NOT EXISTS job_fts USING fts5(
        {_COLS},
        content='job_posting', content_rowid='id',
        tokenize='unicode61 remove_diacritics 2'
    )""",
    f"""CREATE TRIGGER IF NOT EXISTS job_posting_ai AFTER INSERT ON job_posting BEGIN
        INSERT INTO job_fts(rowid, {_COLS}) VALUES (new.id, {_NEW});
    END""",
    f"""CREATE TRIGGER IF NOT EXISTS job_posting_ad AFTER DELETE ON job_posting BEGIN
        INSERT INTO job_fts(job_fts, rowid, {_COLS}) VALUES ('delete', old.id, {_OLD});
    END""",
    f"""CREATE TRIGGER IF NOT EXISTS job_posting_au AFTER UPDATE ON job_posting BEGIN
        INSERT INTO job_fts(job_fts, rowid, {_COLS}) VALUES ('delete', old.id, {_OLD});
        INSERT INTO job_fts(rowid, {_COLS}) VALUES (new.id, {_NEW});
    END""",
]


def ensure_fts(engine: Engine) -> None:
    with engine.begin() as conn:
        for stmt in FTS_STATEMENTS:
            conn.execute(text(stmt))


def rebuild_fts(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO job_fts(job_fts) VALUES ('rebuild')"))


def to_match_query(query: str) -> str:
    tokens = [t for t in fold(query).split() if t]
    return " ".join(f'"{t}"' for t in tokens)


def search(engine: Engine, query: str, limit: int = 50) -> list[int]:
    """Katlanmis sorguyla job_fts'te arar, job_posting.id listesi doner (rank sirasiyla)."""
    match = to_match_query(query)
    if not match:
        return []
    sql = text("SELECT rowid FROM job_fts WHERE job_fts MATCH :q ORDER BY rank LIMIT :n")
    with engine.connect() as conn:
        return [row[0] for row in conn.execute(sql, {"q": match, "n": limit})]
