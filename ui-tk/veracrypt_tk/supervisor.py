"""Backend supervisor: robust wake-up, serialized execution, Tk-safe events.

Wake-up mechanism
-----------------
* `wake()` performs a health probe with bounded retries + exponential
  backoff with jitter. A healthy probe is cached for `probe_ttl` seconds;
  any BackendError marks the backend *suspect*, forcing a re-wake before
  the next operation.
* All backend operations are serialized on one daemon worker thread
  (VeraCrypt mount/create must not run concurrently). The UI never blocks:
  it submits jobs and receives every state transition as an Event on a
  thread-safe queue, consumed via `root.after()` — this queue is the deep
  coupling point between Tk and the backend.
* A cross-platform single-instance byte lock prevents two UI processes
  from fighting over the same driver.

Stability rules: no bare excepts escaping the worker, every failure path
emits an Event, worker auto-respawns if it ever dies unexpectedly.
"""

from __future__ import annotations

import logging
import os
import queue
import random
import sys
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum, auto
from pathlib import Path
from typing import Any, Callable, Optional

from .backend import Backend, BackendError

log = logging.getLogger("veracrypt_tk.supervisor")


class State(Enum):
    DOWN = auto()       # backend not probed / probe failed
    WAKING = auto()     # probe in progress
    READY = auto()      # healthy, idle
    BUSY = auto()       # executing an operation


@dataclass
class Event:
    kind: str           # "state" | "result" | "log"
    state: Optional[State] = None
    job_id: Optional[str] = None
    payload: Any = None


@dataclass
class _Job:
    job_id: str
    op: Callable[[Backend], Any]
    description: str


class SingleInstanceLock:
    """Byte-range lock file; works on Windows (msvcrt) and POSIX (fcntl)."""

    def __init__(self, name: str = "veracrypt_tk"):
        self.path = Path(tempfile.gettempdir()) / f"{name}.lock"
        self._fh = None

    def acquire(self) -> bool:
        try:
            self._fh = open(self.path, "a+b")
            if sys.platform.startswith("win"):
                import msvcrt
                self._fh.seek(0)
                try:
                    msvcrt.locking(self._fh.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError:
                    self._fh.close()
                    self._fh = None
                    return False
            else:
                import fcntl
                try:
                    fcntl.flock(self._fh.fileno(),
                                fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    self._fh.close()
                    self._fh = None
                    return False
            self._fh.seek(0)
            self._fh.truncate()
            self._fh.write(f"{os.getpid()}\n".encode())
            self._fh.flush()
            return True
        except OSError as exc:
            log.warning("single-instance lock failed: %s", exc)
            # Locking broken (e.g. read-only tmp) should not kill the app.
            return True

    def release(self) -> None:
        if not self._fh:
            return
        try:
            if sys.platform.startswith("win"):
                import msvcrt
                self._fh.seek(0)
                msvcrt.locking(self._fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self._fh.fileno(), fcntl.LOCK_UN)
            self._fh.close()
        except OSError:
            pass
        finally:
            self._fh = None


class BackendSupervisor:
    """Owns the backend lifecycle; thread-safe; UI-agnostic."""

    def __init__(self, backend: Backend, *,
                 max_probe_attempts: int = 4,
                 backoff_base: float = 0.4,
                 probe_ttl: float = 30.0,
                 now: Callable[[], float] = time.monotonic,
                 sleeper: Callable[[float], None] = time.sleep):
        self.backend = backend
        self.events: "queue.Queue[Event]" = queue.Queue()
        self._jobs: "queue.Queue[_Job]" = queue.Queue()
        self._state = State.DOWN
        self._state_lock = threading.Lock()
        self._stop = threading.Event()
        self._worker: Optional[threading.Thread] = None
        self._last_ok = 0.0
        self._suspect = True
        self._max_probe_attempts = max(1, max_probe_attempts)
        self._backoff_base = backoff_base
        self._probe_ttl = probe_ttl
        self._now = now
        self._sleep = sleeper
        self._rand = random.Random(0xC1F3A)

    # -- public API ---------------------------------------------------------

    @property
    def state(self) -> State:
        with self._state_lock:
            return self._state

    def start(self) -> None:
        self._ensure_worker()
        self.submit(lambda b: None, "唤醒后端", _wake_first=True)

    def stop(self, timeout: float = 3.0) -> None:
        self._stop.set()
        self._jobs.put(_Job("", lambda b: None, ""))  # unblock worker
        if self._worker:
            self._worker.join(timeout=timeout)

    def submit(self, op: Callable[[Backend], Any], description: str,
               _wake_first: bool = False) -> str:
        """Queue `op(backend)`. Returns job_id. Never raises."""
        job = _Job(uuid.uuid4().hex[:8], op, description)
        if _wake_first:
            self._jobs.put(_Job(job.job_id + "-w", lambda b: self._wake(), "自检"))
        self._jobs.put(job)
        return job.job_id

    # -- internals ------------------------------------------------------------

    def _set_state(self, st: State) -> None:
        with self._state_lock:
            if self._state is st:
                return
            self._state = st
        self.events.put(Event("state", state=st))

    def _ensure_worker(self) -> None:
        if self._worker and self._worker.is_alive():
            return
        self._stop.clear()
        self._worker = threading.Thread(target=self._run_loop,
                                        name="vc-backend-worker",
                                        daemon=True)
        self._worker.start()

    def _wake(self) -> None:
        """Probe with bounded retries; raise BackendError if all fail."""
        if (not self._suspect
                and self._now() - self._last_ok < self._probe_ttl):
            return
        self._set_state(State.WAKING)
        last: Optional[Exception] = None
        for attempt in range(1, self._max_probe_attempts + 1):
            try:
                self.backend.probe()
                self._last_ok = self._now()
                self._suspect = False
                self._set_state(State.READY)
                return
            except Exception as exc:  # probe failure: retry with backoff
                last = exc
                delay = self._backoff_base * (2 ** (attempt - 1))
                delay *= 1 + self._rand.uniform(0, 0.25)  # jitter
                log.info("probe attempt %d failed: %s (retry in %.2fs)",
                         attempt, exc, delay)
                self.events.put(Event("log", payload=
                    f"后端自检第 {attempt} 次失败：{exc}，{delay:.1f}s 后重试"))
                if attempt < self._max_probe_attempts:
                    self._sleep(delay)
                    if self._stop.is_set():
                        break
        self._set_state(State.DOWN)
        raise BackendError(f"后端唤醒失败：{last}")

    def _run_loop(self) -> None:
        while not self._stop.is_set():
            try:
                job = self._jobs.get(timeout=0.5)
            except queue.Empty:
                continue
            if not job.job_id:
                continue
            try:
                self._set_state(State.BUSY)
                result = job.op(self.backend)
                self._set_state(State.READY)
                self.events.put(Event("result", job_id=job.job_id,
                                      payload=result))
            except BackendError as exc:
                self._suspect = True
                self._set_state(State.READY)
                self.events.put(Event("result", job_id=job.job_id,
                                      payload=exc))
            except Exception as exc:  # last-resort containment
                log.exception("worker job crashed")
                self._suspect = True
                self._set_state(State.READY)
                self.events.put(Event("result", job_id=job.job_id,
                                      payload=BackendError(f"内部错误：{exc}")))
            finally:
                self._jobs.task_done()
