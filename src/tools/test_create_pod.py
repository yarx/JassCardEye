"""Checks how a GPU pod is rented, against a stand-in for RunPod's REST API v2. Rents nothing.

    python src/tools/test_create_pod.py
"""

from __future__ import annotations

import datetime
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "scripts"))
import create_pod  # noqa: E402

NOW = datetime.datetime(2026, 1, 1, 12, 0, tzinfo=datetime.timezone.utc)
ENVIRONMENT = {
    "RUN_ID": "20260101-1200-abc1234", "IMAGE_REF": "ghcr.io/owner/trainer:latest", "REPO_SLUG": "owner/repo",
    "REPO_TOKEN": "token", "GIT_SHA": "abc1234", "TRAIN_ARGS": "--variant c", "MAX_RUN_SECONDS": "7200",
    "SECRET_OF_THE_LAUNCHER": "must stay here",
}
FAILURES: list[str] = []


def expect(what: str, holds: bool) -> None:
    print(f"  {'ok  ' if holds else 'FAIL'} {what}")
    if not holds:
        FAILURES.append(what)


class FakeRunPod(BaseHTTPRequestHandler):
    answers: list[tuple[int, dict]] = []
    requests: list[tuple[str, str, dict]] = []

    def _answer(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length)) if length else {}
        FakeRunPod.requests.append((self.command, self.path, body))
        status, answer = FakeRunPod.answers.pop(0)
        raw = json.dumps(answer).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(0 if status == 204 else len(raw)))
        self.end_headers()
        if status != 204:
            self.wfile.write(raw)

    do_POST = do_DELETE = _answer

    def log_message(self, *args) -> None:
        pass


def given(*answers: tuple[int, dict]) -> None:
    FakeRunPod.answers = list(answers)
    FakeRunPod.requests = []


def offered() -> list[str]:
    return [body["gpu"]["id"] for _, _, body in FakeRunPod.requests]


def refusal(*answers: tuple[int, dict]) -> str | None:
    given(*answers)
    try:
        create_pod.create(ENVIRONMENT, "key", NOW, sleep=lambda _: None)
    except create_pod.NoPod as error:
        return str(error)
    return None


def main() -> int:
    server = HTTPServer(("127.0.0.1", 0), FakeRunPod)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    create_pod.RUNPOD_API = f"http://127.0.0.1:{server.server_port}/v2"
    full = (400, {"detail": "no capacity"})
    types = create_pod.GPU_TYPES

    given((201, {"id": "pod1", "cost": 1.6}))
    pod = create_pod.create(ENVIRONMENT, "key", NOW, sleep=lambda _: None)
    method, path, body = FakeRunPod.requests[0]
    expect("the first GPU type is taken when it is free", pod["id"] == "pod1" and offered() == types[:1])
    expect("the pod is created with POST /v2/pods", (method, path) == ("POST", "/v2/pods"))
    expect("the pod is named after its run", body["name"] == ENVIRONMENT["RUN_ID"])
    expect("nothing of the launcher leaks into the pod", "SECRET_OF_THE_LAUNCHER" not in body["env"])
    expect("a secret that is not configured arrives empty", body["env"]["TELEGRAM_BOT_TOKEN"] == "")
    expect("a container that ends takes its pod with it",
           body["restarts"] == {"policy": "NEVER", "terminateOnExit": True})
    expect("the pod is stopped an hour after its ceiling", body["stopAt"] == "2026-01-01T15:00:00Z")

    given(full, full, (201, {"id": "pod3"}))
    pod = create_pod.create(ENVIRONMENT, "key", NOW, sleep=lambda _: None)
    expect("a GPU type without capacity gives way to the next", pod["id"] == "pod3" and offered() == types[:3])

    given((429, {}), (503, {}), (201, {"id": "pod4"}))
    create_pod.create(ENVIRONMENT, "key", NOW, sleep=lambda _: None)
    expect("a busy API is asked again for the same type", offered() == types[:1] * 3)

    expect("no capacity anywhere is an error", "no capacity" in (refusal(*[full] * len(types)) or ""))
    expect("an empty balance ends the search", refusal((402, {"detail": "balance"})) == "HTTP 402: balance")
    expect("a rejected request names what is wrong with it",
           "additional property" in (refusal((422, {"detail": "invalid", "errors": ["additional property"]})) or ""))

    given((204, {}))
    expect("a pod is deleted", create_pod.terminate("pod1", "key", sleep=lambda _: None)
           and FakeRunPod.requests[0][:2] == ("DELETE", "/v2/pods/pod1"))
    given((404, {}))
    expect("a pod already gone counts as deleted", create_pod.terminate("pod1", "key", sleep=lambda _: None))
    given((403, {"detail": "forbidden"}))
    expect("a refused deletion is reported", not create_pod.terminate("pod1", "key", sleep=lambda _: None))

    server.shutdown()
    server.server_close()
    print("\nall pod creation checks passed" if not FAILURES else f"\nFAILED: {len(FAILURES)}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main())
