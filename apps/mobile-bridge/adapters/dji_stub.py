from typing import Any, Dict

from adapters.base import Adapter


class DjiMobileSdkAdapter(Adapter):
    def __init__(self) -> None:
        super().__init__()

    def send_command(self, name: str, payload: Dict[str, Any]) -> bool:
        raise RuntimeError(
            "DJI Mini 4K flight control is unsupported in this repository. "
            "This legacy placeholder is not used by the view-only telepresence MVP. "
            "Use the physical DJI controller."
        )
