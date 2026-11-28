import time
from typing import Any, Dict

from state import DroneState, StateStore


class TelemetryPublisher:
    def __init__(self, transport, prefix: str) -> None:
        self._transport = transport
        self._prefix = prefix.rstrip("/")

    def publish(self, suffix: str, payload: Dict[str, Any]) -> None:
        self._transport.publish(f"{self._prefix}/{suffix}", payload)

    def publish_location(self, state: DroneState) -> None:
        self.publish(
            "telemetry/location",
            {
                "lat": state.lat,
                "lon": state.lon,
                "alt_m": state.alt_m,
                "speed_mps": state.speed_mps,
            },
        )

    def publish_status(self, state: DroneState, link: str = "ok") -> None:
        self.publish(
            "telemetry/status",
            {
                "mode": state.mode,
                "battery_pct": round(state.battery_pct, 1),
                "link": link,
                "in_air": state.in_air,
            },
        )

    def publish_snapshot(self, state: DroneState, link: str = "ok") -> None:
        self.publish_location(state)
        self.publish_status(state, link=link)


class MockTelemetryLoop:
    def __init__(
        self,
        store: StateStore,
        publisher: TelemetryPublisher,
        interval_s: float = 1.0,
    ) -> None:
        self._store = store
        self._publisher = publisher
        self._interval_s = max(0.1, interval_s)
        self._running = True
        self._last = time.time()

    def stop(self) -> None:
        self._running = False

    def run(self) -> None:
        while self._running:
            now = time.time()
            dt = max(0.0, now - self._last)
            self._last = now
            self._tick(dt)
            snapshot = self._store.snapshot()
            self._publisher.publish_snapshot(snapshot)
            time.sleep(self._interval_s)

    def _tick(self, dt_s: float) -> None:
        dt_min = dt_s / 60.0

        def updater(state: DroneState) -> None:
            drain_rate = 1.2 if state.in_air else 0.2
            state.battery_pct = max(0.0, state.battery_pct - drain_rate * dt_min)
            if not state.in_air:
                state.speed_mps = 0.0

        self._store.update(updater)
