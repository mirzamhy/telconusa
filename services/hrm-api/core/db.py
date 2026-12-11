from contextlib import contextmanager

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

_pool = None


def buka_pool(dsn, max_size):
    global _pool
    # prepare_threshold=None karena transaction pooler Supabase tidak mendukung
    # prepared statement yang disimpan antar transaksi.
    _pool = ConnectionPool(
        dsn,
        min_size=1,
        max_size=max_size,
        kwargs={"row_factory": dict_row, "prepare_threshold": None},
        open=True,
    )


def tutup_pool():
    if _pool is not None:
        _pool.close()


@contextmanager
def transaksi():
    """Satu blok = satu transaksi. Commit kalau sukses, rollback kalau ada error."""
    with _pool.connection() as conn:
        yield conn


def satu(sql, params=()):
    with transaksi() as conn:
        return conn.execute(sql, params).fetchone()


def semua(sql, params=()):
    with transaksi() as conn:
        return conn.execute(sql, params).fetchall()
