"""The one Run button's planning rule."""
from app.services.pipeline_control import pick_documents_to_rerun


def test_documents_are_rerun_once_and_never_while_a_job_is_working_on_them():
    assert pick_documents_to_rerun([10, 12, 13], already_done={12}, busy={13}) == [10]


def test_nothing_to_rerun_when_nothing_is_flagged():
    assert pick_documents_to_rerun([], already_done=set(), busy=set()) == []


def test_the_same_document_flagged_twice_is_rerun_once():
    assert pick_documents_to_rerun([5, 5, 7], already_done=set(), busy=set()) == [5, 7]


def test_a_job_a_worker_is_holding_is_never_called_stuck():
    from app.services.pipeline_control import without_working_jobs

    jobs = [{"id": 34, "file_name": "big.pdf"}, {"id": 40, "file_name": "lost.docx"}]
    assert without_working_jobs(jobs, {34}) == [{"id": 40, "file_name": "lost.docx"}]
    assert without_working_jobs(jobs, set()) == jobs


def test_batch_size_is_capped_but_can_be_large():
    from app.services import pipeline_control

    assert pipeline_control.BATCH_MAX >= 3200  # "all remaining" of the full case-file set must be selectable


def test_a_missing_job_queue_is_reported_not_crashed(monkeypatch):
    from redis.exceptions import ConnectionError as RedisDown

    from app.services import pipeline_control

    class Down:
        def ping(self):
            raise RedisDown("no queue")

    monkeypatch.setattr(pipeline_control, "get_redis", lambda: Down())
    monkeypatch.setattr(pipeline_control, "list_workers", lambda: (_ for _ in ()).throw(RedisDown("no queue")))
    assert pipeline_control.queue_reachable() is False
    monkeypatch.setitem(pipeline_control._queue, "ok", True)  # restored after the test; even when the cheap check was not run first, a lookup never raises
    assert pipeline_control.working_job_ids() == set()
    monkeypatch.setitem(pipeline_control._queue, "ok", False)
    assert pipeline_control.working_job_ids() == set()
