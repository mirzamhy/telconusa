from contextlib import contextmanager

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

_pool = None


def buka_pool(dsn, max_size):
    global _pool
    # prepare_threshold=None karena transaction pooler Supabase tidak mendukung
    # prepared statement yang disimpan antar transaksi.
    # check memeriksa koneksi sebelum dipinjamkan, dan max_idle/max_lifetime mengganti koneksi lama,
    # karena pooler Supabase memutus koneksi yang diam (muncul sebagai "SSL SYSCALL error: EOF").
    _pool = ConnectionPool(
        dsn,
        min_size=1,
        max_size=max_size,
        kwargs={"row_factory": dict_row, "prepare_threshold": None},
        check=ConnectionPool.check_connection,
        max_idle=120,
        max_lifetime=900,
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
