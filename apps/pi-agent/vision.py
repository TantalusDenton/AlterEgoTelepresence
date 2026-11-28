import time


class VisionSystem:
    def __init__(self) -> None:
        self._last_emit = 0.0

    def detect(self) -> list[dict]:
        now = time.time()
        if now - self._last_emit < 5.0:
            return []
        self._last_emit = now
        return [
            {"label": "tree", "confidence": 0.78},
            {"label": "car", "confidence": 0.64},
        ]
