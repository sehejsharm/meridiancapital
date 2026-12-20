"""shared/db.py keeps one connection per thread and reuses it. Opening a fresh one for every call
cost 0.13 ms (the first query reads the whole schema) against 0.002 ms for the query itself, and two
thirds of the API's CPU under load. A reused connection must behave exactly as a fresh one did."""

from __future__ import annotations

import os
import sqlite3
import threading

import pytest

from shared import db as dbmod
from shared.db import Database


@pytest.fixture()
def db(tmp_path):
    d = Database(tmp_path / "pool.db")
    d.kv_set("k", {"v": 1})
    for i in range(20):
        d.add_event("info", f"line {i}")
    return d


def write_elsewhere(path, value):
    """A write from another connection, as the program follower or the feed makes it."""
    c = sqlite3.connect(str(path), isolation_level=None)
    c.execute("UPDATE kv SET value=?, rev=rev+1 WHERE key='k'", (value,))
    c.close()


def test_one_thread_reuses_its_connection_and_threads_do_not_share(db):
    with db.conn() as a:
        pass
    with db.conn() as b:
        pass
    assert a is b, "the same thread's next block reuses the connection"
    seen = []

    def other():
        with db.conn() as c:
            seen.append(c)

    t = threading.Thread(target=other)
    t.start()
    t.join()
    assert seen[0] is not a, "another thread has its own (sqlite3 connections are per thread)"


def test_a_cursor_left_open_does_not_freeze_what_the_next_block_sees(db):
    # A statement left open holds its read snapshot: without the pool closing it, every later query
    # on this connection would see the database as it was when the cursor was opened.
    with db.conn() as c:
        cur = c.execute("SELECT id FROM events ORDER BY id")    # many rows, one read
        cur.fetchone()
    write_elsewhere(db.path, '{"v": 2}')
    assert db.kv_get("k") == {"v": 2}
    with pytest.raises(sqlite3.ProgrammingError):
        cur.fetchone()          # closed at the end of its block, as closing the connection did


def test_a_block_that_fails_rolls_back_and_its_connection_is_replaced(db):
    with pytest.raises(RuntimeError):
        with db.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            c.execute("UPDATE kv SET value='{\"v\": 9}' WHERE key='k'")
            raise RuntimeError("mid-write")
    assert db.kv_get("k") == {"v": 1}, "the half-done write was rolled back"
    with db.conn() as again:
        assert again is not c and not again.in_transaction
    write_elsewhere(db.path, '{"v": 3}')      # and nothing holds the write lock
    assert db.kv_get("k") == {"v": 3}


def test_a_transaction_left_open_is_rolled_back_not_carried_into_the_next_block(db):
    with db.conn() as c:
        c.execute("BEGIN IMMEDIATE")
        c.execute("UPDATE kv SET value='{\"v\": 7}' WHERE key='k'")
    assert db.kv_get("k") == {"v": 1}
    write_elsewhere(db.path, '{"v": 4}')
    assert db.kv_get("k") == {"v": 4}


def test_a_block_inside_a_block_gets_a_connection_of_its_own(db):
    with db.conn() as outer:
        outer.execute("BEGIN IMMEDIATE")
        outer.execute("UPDATE kv SET value='{\"v\": 5}' WHERE key='k'")
        with db.conn() as inner:
            assert inner is not outer
            # As before the pool: the inner block does not see the outer block's uncommitted write...
            assert inner.execute("SELECT value FROM kv WHERE key='k'").fetchone()[0] == '{"v": 1}'
        # ...and its end does not roll the outer block's transaction back.
        assert outer.in_transaction
        outer.execute("COMMIT")
    assert db.kv_get("k") == {"v": 5}


def test_a_generator_abandoned_mid_read_leaves_nothing_open(db):
    def lines():
        with db.conn() as c:
            yield from c.execute("SELECT id FROM events ORDER BY id")

    g = lines()
    next(g)
    g.close()
    write_elsewhere(db.path, '{"v": 6}')
    assert db.kv_get("k") == {"v": 6}


def test_a_forked_child_never_uses_its_parents_connection(db, monkeypatch):
    with db.conn() as parent:
        pass
    monkeypatch.setattr(os, "getpid", lambda: -1)
    with db.conn() as child:
        assert child is not parent
    assert parent in dbmod._FORKED_AWAY, "kept, not closed: closing it in the child is unsafe"
    dbmod._FORKED_AWAY.remove(parent)


def test_every_query_path_is_tracked(db):
    with db.conn() as c:
        cursors = [c.execute("SELECT 1"), c.executemany("UPDATE kv SET rev=rev WHERE key=?", [("k",)]),
                   c.executescript("SELECT 1;"), c.cursor()]
        assert all(cur in c.cursors for cur in cursors)


def test_a_block_finished_on_another_thread_frees_the_thread_it_began_on(db):
    """A generator holding a block can be resumed on another worker thread. The slot it took
    belongs to the thread it began on, which must not be left thinking it is still in use."""
    def lines():
        with db.conn() as c:
            yield c.execute("SELECT 1").fetchone()[0]
            yield 2

    g = lines()
    assert next(g) == 1                      # begun here
    t = threading.Thread(target=lambda: list(g))
    t.start()
    t.join()                                 # ended there
    with db.conn() as a:
        pass
    with db.conn() as b:
        pass
    assert a is b, "this thread reuses a connection again"
