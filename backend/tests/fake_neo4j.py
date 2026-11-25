"""A recording stand-in for the Neo4j driver, used by unit tests (no Neo4j needed).

It models just what the storage code relies on: sessions, managed transactions that roll back when the work raises, and a result
object. It records every Cypher statement with its parameters so tests can check that data only ever travels as parameters."""
from contextlib import contextmanager


class _Counters:
    def __init__(self, nodes=0, rels=0):
        self.nodes_deleted, self.relationships_deleted = nodes, rels


class _Summary:
    def __init__(self, counters):
        self.counters = counters


class _Result:
    def __init__(self, rows):
        self.rows = rows

    def single(self):
        return self.rows[0] if self.rows else None

    def consume(self):
        return _Summary(_Counters())

    def __iter__(self):
        return iter(self.rows)


class FakeTx:
    def __init__(self, log, responder):
        self.log, self.responder = log, responder

    def run(self, query, **params):
        self.log.append((query, params))
        return _Result(self.responder(query, params))


class FakeSession:
    def __init__(self, driver):
        self.driver = driver

    def _run(self, work, *args, read=False):
        tx = FakeTx(self.driver.pending, self.driver.responder)
        self.driver.pending.clear()
        try:
            result = work(tx, *args)
        except Exception:
            self.driver.rolled_back.append(list(self.driver.pending))      # everything the failed transaction did is discarded
            self.driver.pending.clear()
            raise
        (self.driver.reads if read else self.driver.committed).append(list(self.driver.pending))
        self.driver.pending.clear()
        return result

    def execute_write(self, work, *args):
        return self._run(work, *args)

    def execute_read(self, work, *args):
        return self._run(work, *args, read=True)

    def run(self, query, parameters=None, **params):
        params = {**(parameters or {}), **params}
        self.driver.autocommit.append((query, params))
        return _Result(self.driver.responder(query, params))


class FakeDriver:
    """`responder(query, params) -> list of rows` decides what reads return. Defaults to an empty graph."""

    def __init__(self, responder=None):
        self.responder = responder or (lambda query, params: [])
        self.pending, self.committed, self.rolled_back, self.autocommit, self.reads = [], [], [], [], []
        self.opened = 0
        self.verify_error = None      # set to an exception to make verify_connectivity fail

    @contextmanager
    def session(self, database=None):
        self.opened += 1
        yield FakeSession(self)

    def verify_connectivity(self):
        if self.verify_error is not None:
            raise self.verify_error
        return None

    def close(self):
        pass

    @property
    def statements(self):
        return [q for tx in self.committed for q, _p in tx]
