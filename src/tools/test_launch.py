"""Checks how a training run is named and how its launch waits for its own pod. Rents nothing.

    python src/tools/test_launch.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "src" / "scripts"
COMMIT = "abc1234def5678900000000000000000000000ff"
FIRST_LAUNCH = "51228618326"
SECOND_LAUNCH = "51228648660"
MANIFESTS = {
    "run-own": {"state": "starting", "git_sha": COMMIT, "machine": {"pod_id": "own", "gpu": "A100"}},
    "run-foreign": {"state": "running", "git_sha": COMMIT, "machine": {"pod_id": "other", "gpu": "A100"}},
    "run-anonymous": {"state": "running", "git_sha": COMMIT},
}
FAILURES: list[str] = []


def expect(what: str, holds: bool) -> None:
    print(f"  {'ok  ' if holds else 'FAIL'} {what}")
    if not holds:
        FAILURES.append(what)


def run_id_in_a_fixed_minute(launch: str | None) -> str:
    with tempfile.TemporaryDirectory() as folder:
        clock = Path(folder) / "date"
        clock.write_text("#!/bin/sh\necho 20260101-1200\n")
        clock.chmod(0o755)
        environment = {**os.environ, "PATH": f"{folder}{os.pathsep}{os.environ['PATH']}"}
        environment.pop("GITHUB_RUN_ID", None)
        if launch:
            environment["GITHUB_RUN_ID"] = launch
        return subprocess.run(["bash", str(SCRIPTS / "name_run.sh"), COMMIT], env=environment,
                              capture_output=True, text=True, check=True).stdout.strip()


class RunStore(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        run_id = self.path.split("/")[2]
        manifest = MANIFESTS.get(run_id)
        body = json.dumps(manifest).encode() if manifest else b""
        self.send_response(200 if manifest else 404)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:
        pass


def wait(run_id: str, endpoint: str, account: str = "account") -> subprocess.CompletedProcess:
    environment = {**os.environ, "AZURE_STORAGE_ACCOUNT": account, "AZURE_STORAGE_BLOB_ENDPOINT": endpoint,
                   "AZURE_STORAGE_CONTAINER": "training-runs", "AZURE_STORAGE_SAS_TOKEN": "sas"}
    return subprocess.run([sys.executable, str(SCRIPTS / "wait_for_run.py"), "--run-id", run_id,
                           "--pod-id", "own", "--timeout-minutes", "0.01", "--poll-seconds", "0.1"],
                          env=environment, capture_output=True, text=True)


def check_names() -> None:
    first = run_id_in_a_fixed_minute(FIRST_LAUNCH)
    second = run_id_in_a_fixed_minute(SECOND_LAUNCH)
    expect("a run id is date, time, commit and launch", first == "20260101-1200-abc1234-18326")
    expect("two launches in the same minute on the same commit get different ids", first != second)
    expect("a run on the desk has no launch in its id", run_id_in_a_fixed_minute(None) == "20260101-1200-abc1234")


def check_waiting() -> None:
    server = HTTPServer(("127.0.0.1", 0), RunStore)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    endpoint = f"http://127.0.0.1:{server.server_port}"

    own = wait("run-own", endpoint)
    expect("the manifest of the own pod is a sign of life", own.returncode == 0 and "alive" in own.stdout)
    foreign = wait("run-foreign", endpoint)
    expect("the manifest of another pod fails the launch and names both pods",
           foreign.returncode == 1 and "other" in foreign.stderr and "own" in foreign.stderr)
    expect("a manifest that names no pod fails the launch", wait("run-anonymous", endpoint).returncode == 1)
    absent = wait("run-absent", endpoint)
    expect("no manifest at all fails the launch", absent.returncode == 1 and "No manifest" in absent.stderr)
    expect("without a storage account there is nothing to wait for",
           wait("run-absent", endpoint, account="").returncode == 0)

    server.shutdown()
    server.server_close()


def main() -> int:
    check_names()
    check_waiting()
    print("\nall launch checks passed" if not FAILURES else f"\nFAILED: {len(FAILURES)}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main())
