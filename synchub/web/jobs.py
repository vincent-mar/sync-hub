"""One active operation, with bounded progress replay and cooperative stop."""

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
from uuid import uuid4

from ..safety import Blocked


class Jobs:
    def __init__(self):
        self.lock = Lock()
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.jobs = {}
        self.requests = {}

    def start(self, action, task, execute, *, key=None, binding=None):
        with self.lock:
            if key in self.requests:
                previous, previous_binding = self.requests[key]
                if previous_binding != binding:
                    raise Blocked("request_conflict")
                return {"id": previous}
            if any(job["state"] == "running" for job in self.jobs.values()):
                raise Blocked("busy")
            if len(self.jobs) >= 100:
                oldest = next(iter(self.jobs))
                self.jobs.pop(oldest)
                for request, (id, _) in list(self.requests.items()):
                    if id == oldest:
                        self.requests.pop(request)
            id = str(uuid4())
            job = {
                "id": id, "action": action, "task": task, "state": "running", "stop": Event(),
                "events": deque(maxlen=256), "sequence": 0, "data": None, "code": None,
            }
            self.jobs[id] = job
            if key is not None:
                self.requests[key] = (id, binding)
            self.executor.submit(self.perform, job, execute)
            return {"id": id}

    def perform(self, job, execute):
        def emit(event):
            with self.lock:
                job["sequence"] += 1
                job["events"].append({"seq": job["sequence"], **event})

        try:
            data = execute(emit, job["stop"].is_set)
            state = data.get("state", "succeeded") if job["action"] in {"run", "compare", "restore"} else "succeeded"
            final = {"state": state, "data": data, "code": data.get("code")}
        except Blocked as exc:
            final = {"state": "failed", "code": exc.code}
        except KeyboardInterrupt:
            final = {"state": "cancelled", "code": "cancelled"}
        except Exception:
            final = {"state": "failed", "code": "io_failed"}
        with self.lock:
            job.update(final)

    def snapshot(self, id, after):
        with self.lock:
            job = self.jobs.get(id)
            if job is None:
                raise Blocked("unknown_id")
            fields = ("id", "action", "task", "state", "sequence", "data", "code")
            return dict({key: job[key] for key in fields},
                        events=[event for event in job["events"] if event["seq"] > after])

    def active(self):
        with self.lock:
            return next((
                {key: job[key] for key in ("id", "action", "task")}
                for job in self.jobs.values() if job["state"] == "running"
            ), None)

    def stop(self, id):
        with self.lock:
            job = self.jobs.get(id)
            if job is None or job["action"] not in {"run", "compare", "restore"}:
                raise Blocked("unknown_id")
            job["stop"].set()

    def close(self):
        with self.lock:
            for job in self.jobs.values():
                job["stop"].set()
        self.executor.shutdown(wait=True)
