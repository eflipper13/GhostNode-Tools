"""One collection shared across both listener event loops; no worker queue."""
from __future__ import annotations

import asyncio
from concurrent.futures import Future
from copy import deepcopy
import logging
import threading
import time

LOG = logging.getLogger(__name__)


class SnapshotFlight:
    """At most one worker, 2s HTTP wait, 2s cache; hung work is never replaced.

    Individual collectors retain their subprocess timeouts. HTTP cancellation
    cannot cancel or duplicate the shared worker. A genuinely hung collector
    holds the one slot until it exits; subsequent requests report UNKNOWN.
    """

    def __init__(self, collect, wait_seconds=2.0, cache_seconds=2.0):
        self.collect = collect
        self.wait_seconds = wait_seconds
        self.cache_seconds = cache_seconds
        self.lock = threading.Lock()
        self.flight = None
        self.latest = None
        self.completed_at = 0.0

    def _collect(self, future):
        try:
            snapshot = self.collect()
            with self.lock:
                self.latest = snapshot
                self.completed_at = time.monotonic()
            future.set_result(snapshot)
        except Exception:
            LOG.exception("Dashboard snapshot collection failed")
            future.set_result(None)

    def unavailable(self):
        with self.lock:
            snapshot = deepcopy(self.latest)
        message = "Dashboard collection unavailable or exceeded the 2s HTTP wait budget"
        if snapshot is None:
            snapshot = {"updated_at": None, "data": {
                name: {"status": "UNKNOWN", "data": {}, "message": message}
                for name in ("status", "network", "service", "system", "wallet", "staking")
            }, "alerts": []}
            snapshot["data"]["first_run"] = {"status": "UNKNOWN", "read_only": True}
        # Never pass cached successful badges off as current data.
        snapshot["status"] = "UNKNOWN"
        snapshot["stale"] = snapshot["updated_at"] is not None
        snapshot["collection_status"] = "UNAVAILABLE"
        for item in snapshot["data"].values():
            item["status"] = "UNKNOWN"
        snapshot["alerts"].append({"source": "collection", "status": "UNKNOWN", "message": message})
        return snapshot

    async def get(self):
        with self.lock:
            if self.latest is not None and time.monotonic() - self.completed_at < self.cache_seconds:
                return deepcopy(self.latest)
            if self.flight is None or self.flight.done():
                self.flight = Future()
                threading.Thread(target=self._collect, args=(self.flight,),
                                 name="dashboard-snapshot", daemon=True).start()
            future = self.flight
        try:
            snapshot = await asyncio.wait_for(asyncio.shield(asyncio.wrap_future(future)), self.wait_seconds)
        except asyncio.TimeoutError:
            return self.unavailable()
        return deepcopy(snapshot) if snapshot is not None else self.unavailable()
