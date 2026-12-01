"""Supervisor wake-up / serialization / event tests — fake clock, no OS deps."""

import queue
import threading
import unittest

from veracrypt_tk.backend import Backend, BackendError, BackendKind
from veracrypt_tk.supervisor import (BackendSupervisor, Event,
                                     SingleInstanceLock, State)


class FakeClock:
    def __init__(self):
        self.t = 0.0
        self.sleeps = []

    def now(self):
        return self.t

    def sleep(self, dt):
        self.sleeps.append(dt)
        self.t += dt


class FlakyProbe:
    """Backend double: probe fails `fail_times` then succeeds."""
    kind = BackendKind.TEXT

    def __init__(self, fail_times=0):
        self.fail_times = fail_times
        self.probes = 0

    def probe(self):
        self.probes += 1
        if self.fail_times > 0:
            self.fail_times -= 1
            raise BackendError("boom")
        return "1.26"


def make_sup(backend, clock=None):
    clock = clock or FakeClock()
    return BackendSupervisor(backend, max_probe_attempts=3,
                             backoff_base=0.5, probe_ttl=10.0,
                             now=clock.now, sleeper=clock.sleep), clock


class WakeTests(unittest.TestCase):
    def test_wake_success_marks_ready(self):
        sup, _ = make_sup(FlakyProbe())
        sup._wake()
        self.assertEqual(sup.state, State.READY)

    def test_wake_retries_with_backoff_then_succeeds(self):
        sup, clock = make_sup(FlakyProbe(fail_times=2))
        sup._wake()
        self.assertEqual(sup.state, State.READY)
        self.assertEqual(len(clock.sleeps), 2)
        self.assertGreaterEqual(clock.sleeps[0], 0.5)
        self.assertGreaterEqual(clock.sleeps[1], 1.0)

    def test_wake_exhausts_retries_raises_and_goes_down(self):
        sup, _ = make_sup(FlakyProbe(fail_times=99))
        with self.assertRaises(BackendError):
            sup._wake()
        self.assertEqual(sup.state, State.DOWN)

    def test_probe_cached_within_ttl(self):
        b = FlakyProbe()
        sup, _ = make_sup(b)
        sup._wake()
        sup._wake()
        self.assertEqual(b.probes, 1)

    def test_probe_repeated_after_ttl(self):
        b = FlakyProbe()
        sup, clock = make_sup(b)
        sup._wake()
        clock.t += 11.0
        sup._wake()
        self.assertEqual(b.probes, 2)


class WorkerTests(unittest.TestCase):
    def _drain_until(self, sup, pred, limit=2000):
        import time
        for _ in range(limit):
            try:
                ev = sup.events.get(timeout=0.05)
            except queue.Empty:
                continue
            if pred(ev):
                return ev
        raise AssertionError("event not observed")

    def test_job_runs_and_emits_result(self):
        sup, _ = make_sup(FlakyProbe())
        sup._ensure_worker()
        jid = sup.submit(lambda b: 42, "answer")
        ev = self._drain_until(
            sup, lambda e: e.kind == "result" and e.job_id == jid)
        self.assertEqual(ev.payload, 42)
        sup.stop()

    def test_job_error_becomes_event_not_crash(self):
        sup, _ = make_sup(FlakyProbe())
        sup._ensure_worker()

        def bad(b):
            raise BackendError("挂载失败：bad password")
        jid = sup.submit(bad, "mount")
        ev = self._drain_until(
            sup, lambda e: e.kind == "result" and e.job_id == jid)
        self.assertIsInstance(ev.payload, BackendError)
        sup.stop()
        self.assertEqual(sup.state, State.READY)

    def test_unexpected_exception_contained(self):
        sup, _ = make_sup(FlakyProbe())
        sup._ensure_worker()

        def boom(b):
            raise ValueError("weird")
        jid = sup.submit(boom, "boom")
        ev = self._drain_until(
            sup, lambda e: e.kind == "result" and e.job_id == jid)
        self.assertIsInstance(ev.payload, BackendError)
        sup.stop()

    def test_jobs_serialized(self):
        sup, _ = make_sup(FlakyProbe())
        sup._ensure_worker()
        order = []
        done = threading.Event()

        def mk(i):
            def op(b):
                order.append(i)
                if i == 4:
                    done.set()
                return i
            return op
        for i in range(5):
            sup.submit(mk(i), f"job{i}")
        self.assertTrue(done.wait(5))
        self.assertEqual(order, [0, 1, 2, 3, 4])
        sup.stop()


class LockTests(unittest.TestCase):
    def test_second_acquire_fails_first_release_recovers(self):
        a = SingleInstanceLock("vc_tk_test")
        b = SingleInstanceLock("vc_tk_test")
        self.assertTrue(a.acquire())
        self.assertFalse(b.acquire())
        a.release()
        self.assertTrue(b.acquire())
        b.release()


if __name__ == "__main__":
    unittest.main()
