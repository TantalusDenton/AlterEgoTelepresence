import json
from typing import Any, Dict
from urllib import request
from urllib.error import URLError, HTTPError

from control.base import ControlInterface


class HttpBridgeControl(ControlInterface):
    def __init__(self, base_url: str, token: str, timeout_s: float = 3.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._token = token
        self._timeout_s = timeout_s
        self._status = "unknown"

    def send_command(self, name: str, payload: Dict[str, Any]) -> bool:
        url = f"{self._base_url}/command/{name}"
        data = json.dumps(payload).encode("utf-8")
        req = request.Request(url, data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        if self._token:
            req.add_header("Authorization", f"Bearer {self._token}")
        try:
            with request.urlopen(req, timeout=self._timeout_s) as resp:
                code = resp.getcode()
                ok = 200 <= code < 300
                self._status = "ok" if ok else "error"
                return ok
        except (HTTPError, URLError):
            self._status = "error"
            return False

    def link_status(self) -> str:
        return self._status
