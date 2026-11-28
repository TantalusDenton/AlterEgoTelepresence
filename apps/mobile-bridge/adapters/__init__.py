from adapters.base import Adapter
from adapters.dji_stub import DjiMobileSdkAdapter
from adapters.mock import MockAdapter
from state import StateStore


def get_adapter(kind: str, store: StateStore) -> Adapter:
    if kind == "mock":
        return MockAdapter(store)
    if kind == "dji_stub":
        return DjiMobileSdkAdapter()
    raise ValueError(f"Unknown adapter: {kind}")
