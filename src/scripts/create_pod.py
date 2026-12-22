"""Rents the GPU pod a training run lives on, through RunPod's REST API v2.

    IMAGE_REF=ghcr.io/... RUN_ID=... GIT_SHA=... TRAIN_ARGS=... python src/scripts/create_pod.py
    RUN_ID=... POD_ID=... python src/scripts/create_pod.py --terminate

v2 places exactly one GPU type per request, so the types are offered one after another in the order of
GPU_TYPES until one is free. The pod runs docker/start.sh of the commit that trains, never restarts, is
deleted by RunPod the moment its container ends, and is stopped by RunPod if it outlives its ceiling.

Prints the pod id and, on GitHub, writes it to the step output `pod_id`. Standard library only.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import time
import urllib.error
import urllib.request

RUNPOD_API = os.environ.get("RUNPOD_API_BASE", "https://api.runpod.io/v2")

GPU_TYPES = [
    "NVIDIA A100 80GB PCIe",
    "NVIDIA H100 80GB HBM3",
    "NVIDIA H100 NVL",
    "NVIDIA H100 PCIe",
    "NVIDIA L40S",
]
CONTAINER_DISK_GB = 120
STOP_MARGIN_SECONDS = 3600
TRANSIENT_ATTEMPTS = 5

POD_ENVIRONMENT = [
    "RUN_ID", "REPO_SLUG", "REPO_TOKEN", "GIT_SHA", "TRAIN_ARGS", "MAX_RUN_SECONDS", "POD_TERMINATE_KEY",
    "AZURE_STORAGE_ACCOUNT", "AZURE_STORAGE_CONTAINER", "AZURE_STORAGE_SAS_TOKEN",
    "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "GITHUB_RUN_ID",
]

START_FROM_COMMIT = (
    'curl -fsSL --retry 5 -H "Authorization: Bearer ${REPO_TOKEN}" -H "Accept: application/vnd.github.raw" '
    '"https://api.github.com/repos/${REPO_SLUG}/contents/docker/start.sh?ref=${GIT_SHA}" -o /start.sh '
    "&& exec bash /start.sh"
)


class NoPod(Exception):
    pass


def request_body(gpu_type: str, environment: dict[str, str], now: datetime.datetime) -> dict:
    ceiling = int(environment["MAX_RUN_SECONDS"]) + STOP_MARGIN_SECONDS
    return {
        "name": environment["RUN_ID"],
        "image": environment["IMAGE_REF"],
        "cmd": ["bash", "-c", START_FROM_COMMIT],
        "gpu": {"id": gpu_type, "count": 1},
        "disk": CONTAINER_DISK_GB,
        "env": {name: environment.get(name, "") for name in POD_ENVIRONMENT},
        "restarts": {"policy": "NEVER", "terminateOnExit": True},
        "stopAt": (now + datetime.timedelta(seconds=ceiling)).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def send(method: str, path: str, key: str, body: dict | None = None) -> tuple[int, dict, dict]:
    request = urllib.request.Request(
        f"{RUNPOD_API}{path}", method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                 "User-Agent": "training-launcher"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, json.loads(response.read() or b"{}"), dict(response.headers)
    except urllib.error.HTTPError as error:
        raw = error.read()
        try:
            answer = json.loads(raw)
        except json.JSONDecodeError:
            answer = {"detail": raw[:200].decode(errors="replace")}
        return error.code, answer, dict(error.headers)
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        return 599, {"detail": str(error)}, {}


def send_patiently(method: str, path: str, key: str, body: dict | None = None,
                   sleep=time.sleep) -> tuple[int, dict]:
    for attempt in range(TRANSIENT_ATTEMPTS):
        status, answer, headers = send(method, path, key, body)
        if status == 429:
            sleep(int(headers.get("Retry-After", 5)))
        elif status >= 500:
            sleep(2 ** attempt)
        else:
            break
    return status, answer


def pods_already_rented(key: str) -> str:
    status, answer = send_patiently("GET", "/pods", key)
    if status != 200:
        return f"unknown, HTTP {status}"
    return ", ".join(f"{pod.get('name')} ({pod.get('status')})" for pod in answer.get("pods", [])) or "none"


def create(environment: dict[str, str], key: str, now: datetime.datetime, sleep=time.sleep) -> dict:
    last_refusal = "no GPU type offered"
    for gpu_type in GPU_TYPES:
        status, answer = send_patiently("POST", "/pods", key, request_body(gpu_type, environment, now), sleep)
        if status == 201 and answer.get("id"):
            return {"id": answer["id"], "gpu": gpu_type, "cost": answer.get("cost")}
        last_refusal = f"HTTP {status}: {answer.get('detail', '')} {' '.join(answer.get('errors') or [])}".strip()
        print(f"{gpu_type}: {last_refusal}", file=sys.stderr)
        if status in (401, 402, 422):
            break
    raise NoPod(last_refusal)


def terminate(pod_id: str, key: str, sleep=time.sleep) -> bool:
    status, _ = send_patiently("DELETE", f"/pods/{pod_id}", key, sleep=sleep)
    return status in (200, 202, 204, 404, 410)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--terminate", action="store_true", help="delete the pod named by POD_ID instead")
    arguments = parser.parse_args()
    key = os.environ["RUNPOD_API_KEY"]

    if arguments.terminate:
        if terminate(os.environ["POD_ID"], key):
            print("Pod removed.")
            return 0
        print("::error::The pod could not be removed. Terminate it in the RunPod console.")
        return 1

    print(f"Pods already rented: {pods_already_rented(key)}")
    try:
        pod = create(dict(os.environ), key, datetime.datetime.now(datetime.timezone.utc))
    except NoPod as refusal:
        print(f"::error::RunPod rented no pod. {refusal}")
        return 1

    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a") as handle:
            handle.write(f"pod_id={pod['id']}\ngpu={pod['gpu']}\ncost={pod['cost']}\n")
    print(f"Pod {pod['id']} created for run {os.environ['RUN_ID']} on {pod['gpu']} at {pod['cost']} USD per hour")
    return 0


if __name__ == "__main__":
    sys.exit(main())
