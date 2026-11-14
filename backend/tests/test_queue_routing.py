from contextlib import contextmanager

from app.core import queueing
from app.pipeline import runner


class FakeChannel:
    def __init__(self):
        self.published = []

    def queue_declare(self, *args, **kwargs):
        pass

    def basic_publish(self, exchange, routing_key, body, properties):
        self.published.append((routing_key, body, properties))


class FakeConnection:
    def __init__(self, channel):
        self._channel = channel

    def channel(self):
        return self._channel

    def close(self):
        pass


class FakeCtx:
    job_id = 7
    version_id = 3
    meta: dict = {}
    job = {"retry_count": 0}

    def __init__(self):
        self.events = []

    def set_job(self, **fields):
        pass

    def reload(self):
        pass

    def event(self, stage, status, message=None, duration_ms=None):
        self.events.append((stage, status))

    def info(self, stage, message):
        self.events.append((stage, f"INFO {message}"))


@contextmanager
def fake_db():
    yield None


def setup_pipeline(monkeypatch, finished, routes, ran):
    handler = lambda name: (lambda ctx: ran.append(name))  # noqa: E731
    monkeypatch.setattr(runner, "STAGES", [(n, handler(n)) for n in ("A", "B", "C")])
    monkeypatch.setattr(runner, "STAGE_STATUS", {"A": "X", "B": "X", "C": "X"})
    monkeypatch.setattr(runner, "db", fake_db)
    monkeypatch.setattr(runner, "done_stages", lambda conn, job_id: set(finished))
    monkeypatch.setattr(runner, "queue_for", lambda stage: routes.get(stage, queueing.JOBS_QUEUE))
    monkeypatch.setattr(runner, "stage_is_noop", lambda ctx, name: False)
    monkeypatch.setattr(runner, "finish", lambda *args: ran.append("finish"))


def test_publish_job_defaults_to_main_queue_and_accepts_a_target(monkeypatch):
    channel = FakeChannel()
    monkeypatch.setattr(queueing, "connect", lambda: FakeConnection(channel))
    queueing.publish_job(5)
    queueing.publish_job(6, queueing.OCR_QUEUE)
    assert [p[0] for p in channel.published] == [queueing.JOBS_QUEUE, queueing.OCR_QUEUE]
    assert channel.published[1][1] == b'{"job_id": 6}'


def test_retry_delay_is_jittered_within_the_queue_delay():
    for attempt, delay in ((1, 10_000), (2, 40_000), (3, 160_000), (9, 160_000)):
        for _ in range(50):
            assert delay * 0.5 <= queueing.retry_expiration_ms(attempt) <= delay


def test_pipeline_stops_at_a_stage_owned_by_another_queue(monkeypatch):
    ran = []
    setup_pipeline(monkeypatch, [], {"B": queueing.OCR_QUEUE}, ran)
    ctx = FakeCtx()
    assert runner.run_pipeline(ctx, queueing.JOBS_QUEUE) == queueing.OCR_QUEUE
    assert ran == ["A"]  # only the stage before the hand-off ran
    assert ("B", "INFO queued for ingest.ocr") in ctx.events


def test_pipeline_continues_on_the_owning_queue_then_hands_back(monkeypatch):
    ran = []
    setup_pipeline(monkeypatch, ["A"], {"B": queueing.OCR_QUEUE}, ran)
    assert runner.run_pipeline(FakeCtx(), queueing.OCR_QUEUE) == queueing.JOBS_QUEUE
    assert ran == ["B"]  # C belongs to the main queue


def test_noop_stage_runs_in_place_instead_of_hopping(monkeypatch):
    ran = []
    setup_pipeline(monkeypatch, [], {"B": queueing.OCR_QUEUE}, ran)
    monkeypatch.setattr(runner, "stage_is_noop", lambda ctx, name: name == "B")  # native-text file: no OCR pages
    assert runner.run_pipeline(FakeCtx(), queueing.JOBS_QUEUE) is None
    assert ran == ["A", "B", "C", "finish"]


def test_hand_off_is_published_after_the_lock_is_released(monkeypatch):
    order = []
    monkeypatch.setattr(runner, "acquire_lock", lambda name: True)
    monkeypatch.setattr(runner, "release_lock", lambda name: order.append("unlock"))
    monkeypatch.setattr(runner, "JobContext", lambda job_id: type("C", (), {"job": {"status": "QUEUED"}})())
    monkeypatch.setattr(runner, "run_pipeline", lambda ctx, queue: queueing.EMBED_QUEUE)
    monkeypatch.setattr(runner, "publish_job", lambda job_id, queue: order.append(f"publish {queue}"))
    assert runner.run_job(9) is True
    assert order == ["unlock", "publish ingest.embed"]
