"""Operation-result recovery: no silently lost outcomes, no duplicate execution.

The agent writes the outcome to a durable store *before* attempting delivery.
If delivery fails, the outcome is retried on later cycles and after a process
restart. A redelivered operation resubmits its stored outcome with the fresh
claim generation instead of running Docker a second time.

Docker side effects are NOT claimed to be exactly-once: a crash between the
executor returning and the write-ahead record can still requeue the operation.
"""

from __future__ import annotations

import pytest

from agent.nimbusops_agent.worker import CommandWorker, FileOutcomeStore

COMMAND = {
    "id": "op-recovery-1",
    "deployment_id": "dep-1",
    "host_id": "host-1",
    "op_type": "DEPLOY",
    "claim_generation": 1,
    "template": {
        "key": "nginx-demo",
        "image": "nginx@sha256:62223d644fa234c3a1cc785ee14242ec47a77364226f1c811d2f669f96dc2ac8",
        "container_port": 80,
        "host_port": 18080,
        "container_name": "nimbusops-nginx-demo-abc12345",
    },
}


class FakeHttp:
    def __init__(self, polls=None, results=None):
        self.polls = list(polls or [])
        self.results = list(results or [])
        self.result_calls: list[tuple[str, dict]] = []
        self.docker_enabled = True

    def poll(self) -> dict:
        return self.polls.pop(0) if self.polls else {"commands": []}

    def submit_result(self, operation_id, payload):
        self.result_calls.append((operation_id, payload))
        return self.results.pop(0) if self.results else (True, "ok")


class NoopExecutor:
    def __init__(self):
        self.executed: list[str] = []

    def execute(self, command):
        self.executed.append(command["id"])
        return {
            "status": "SUCCEEDED",
            "result": {"container_state": "RUNNING", "http_ok": True},
        }


class InMemoryOutcomeStore:
    """Test double shared across workers to emulate a durable store."""

    def __init__(self):
        self._data: dict[str, dict] = {}

    def pending(self) -> dict[str, dict]:
        return dict(self._data)

    def put(self, operation_id, result):
        self._data[operation_id] = result

    def remove(self, operation_id):
        self._data.pop(operation_id, None)


def _worker(http, executor, store):
    return CommandWorker(
        http=http,
        executor=executor,
        outcome_store=store,
        poll_retry=3,
        sleep_fn=lambda _: None,
    )


def test_failed_result_delivery_is_persisted_and_retried():
    store = InMemoryOutcomeStore()
    http = FakeHttp(
        polls=[{"commands": [dict(COMMAND)]}],
        results=[(False, "network loss")] * 3,
    )
    ex = NoopExecutor()
    worker = _worker(http, ex, store)

    worker.poll_once()

    assert ex.executed == ["op-recovery-1"], "execute exactly once"
    assert len(http.result_calls) == 3
    assert "op-recovery-1" in store.pending(), "undelivered outcome must be durable"

    http.results = [(True, "ok")]
    worker.poll_once()

    assert len(http.result_calls) == 4
    assert "op-recovery-1" not in store.pending(), "delivered outcome must be cleared"
    assert http.result_calls[-1][1]["status"] == "SUCCEEDED"


def test_redelivered_operation_resubmits_stored_result_without_reexecuting():
    store = InMemoryOutcomeStore()
    redelivered = dict(COMMAND, claim_generation=2)
    http = FakeHttp(
        polls=[{"commands": [dict(COMMAND)]}, {"commands": [redelivered]}],
        # 3 attempts for the initial delivery, 3 for the cycle-start flush,
        # then the redelivery reconciliation succeeds.
        results=[(False, "loss")] * 6 + [(True, "ok")],
    )
    ex = NoopExecutor()
    worker = _worker(http, ex, store)

    worker.poll_once()  # execute + 3 failed submissions
    worker.poll_once()  # flush retry fails, then redelivery refreshes generation

    assert ex.executed == ["op-recovery-1"], "redelivery must not re-run Docker"
    assert http.result_calls[-1][0] == "op-recovery-1"
    assert http.result_calls[-1][1]["claim_generation"] == 2
    assert "op-recovery-1" not in store.pending()


def test_worker_restart_recovers_pending_outcome_without_reexecuting():
    store = InMemoryOutcomeStore()
    http1 = FakeHttp(
        polls=[{"commands": [dict(COMMAND)]}], results=[(False, "loss")] * 3
    )
    ex1 = NoopExecutor()
    _worker(http1, ex1, store).poll_once()
    assert "op-recovery-1" in store.pending()

    # Fresh process: new worker/http/executor, same durable store.
    http2 = FakeHttp()
    ex2 = NoopExecutor()
    worker2 = _worker(http2, ex2, store)
    worker2.poll_once()

    assert ex2.executed == [], "restart must resubmit, never re-execute"
    assert len(http2.result_calls) == 1
    assert http2.result_calls[0][1]["status"] == "SUCCEEDED"
    assert "op-recovery-1" not in store.pending()


def test_pending_outcome_is_written_before_delivery_is_attempted():
    store = InMemoryOutcomeStore()
    seen_at_submit: list[bool] = []

    class CheckHttp(FakeHttp):
        def submit_result(self, operation_id, payload):
            seen_at_submit.append(operation_id in store.pending())
            return super().submit_result(operation_id, payload)

    http = CheckHttp(polls=[{"commands": [dict(COMMAND)]}])
    _worker(http, NoopExecutor(), store).poll_once()

    assert seen_at_submit and all(
        seen_at_submit
    ), "write-ahead record missing at submit time"


def test_file_outcome_store_survives_new_instance(tmp_path):
    path = tmp_path / "pending_results.json"

    first = FileOutcomeStore(path)
    first.put("op-file-1", {"status": "SUCCEEDED", "claim_generation": 4})

    second = FileOutcomeStore(path)
    assert second.pending()["op-file-1"]["status"] == "SUCCEEDED"

    second.remove("op-file-1")
    assert FileOutcomeStore(path).pending() == {}


@pytest.mark.parametrize("content", ["{broken", "[]", '{"op-1": {"unexpected": true}}'])
def test_corrupt_outcome_journal_is_quarantined(tmp_path, content):
    """Audit fix: corrupt journal is quarantined and a fresh journal starts,
    so telemetry keeps running instead of the agent dying at startup."""
    path = tmp_path / "pending_results.json"
    path.write_text(content, encoding="utf-8")
    store = FileOutcomeStore(path)
    assert store.pending() == {}
    assert store.healthy is True
    assert store.quarantined_path is not None
    assert ".corrupt-" in store.quarantined_path.name
    assert store.quarantined_path.read_text(encoding="utf-8") == content
    # Fresh journal is writable and durable.
    store.put("op-new", {"status": "SUCCEEDED"})
    assert FileOutcomeStore(path).pending()["op-new"]["status"] == "SUCCEEDED"


def test_unreadable_outcome_journal_fails_closed(tmp_path, monkeypatch):
    path = tmp_path / "pending_results.json"

    def denied(*args, **kwargs):
        raise PermissionError("sensitive filesystem detail")

    monkeypatch.setattr(type(path), "read_text", denied)
    with pytest.raises(RuntimeError, match="^OUTCOME_JOURNAL_UNREADABLE$"):
        FileOutcomeStore(path)


def test_http_200_rejected_result_keeps_journal_until_accepted(tmp_path):
    """A stale-generation 200 rejection must not discard the only outcome."""
    import json

    import httpx

    from agent.nimbusops_agent.client import Sender
    from agent.nimbusops_agent.worker import SenderCommandAdapter

    calls = {"poll": 0, "result": []}
    store = FileOutcomeStore(tmp_path / "pending_results.json")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/commands/poll"):
            calls["poll"] += 1
            generation = 1 if calls["poll"] == 1 else 2
            return httpx.Response(200, json={"commands": [dict(COMMAND, claim_generation=generation)]})
        if request.url.path.endswith("/result"):
            payload = json.loads(request.content)
            calls["result"].append(payload)
            if payload.get("claim_generation") == 2:
                return httpx.Response(
                    200,
                    json={"operation_id": COMMAND["id"], "status": "SUCCEEDED", "accepted": True},
                )
            return httpx.Response(
                200,
                json={"operation_id": COMMAND["id"], "status": "RUNNING", "accepted": False},
            )
        raise AssertionError(request.url.path)

    sender = Sender("https://test", "host-1", "tok", max_retries=1, sleep_fn=lambda _: None)
    sender._client = httpx.Client(transport=httpx.MockTransport(handler))
    sender.docker_enabled = True
    ex = NoopExecutor()
    worker = CommandWorker(
        http=SenderCommandAdapter(sender),
        executor=ex,
        outcome_store=store,
        poll_retry=3,
        sleep_fn=lambda _: None,
    )

    worker.poll_once()
    assert ex.executed == [COMMAND["id"]]
    assert COMMAND["id"] in store.pending(), "rejected 200 must keep the durable outcome"
    assert all(item.get("claim_generation") == 1 for item in calls["result"])

    worker.poll_once()
    assert ex.executed == [COMMAND["id"]], "redelivery must never re-run Docker"
    assert calls["result"][-1]["claim_generation"] == 2
    assert COMMAND["id"] not in store.pending()
