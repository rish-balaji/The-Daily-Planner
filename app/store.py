from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from typing import Any, Optional


@dataclass
class _StoredItem:
    value: Any
    created_at: float


class InMemoryPlanStore:
    def __init__(self, ttl_seconds: int = 3600) -> None:
        self._ttl = ttl_seconds
        self._items: dict[str, _StoredItem] = {}

    def put(self, value: Any) -> str:
        self._cleanup()
        plan_id = uuid.uuid4().hex
        self._items[plan_id] = _StoredItem(value=value, created_at=time.time())
        return plan_id

    def get(self, plan_id: str) -> Optional[Any]:
        self._cleanup()
        item = self._items.get(plan_id)
        if not item:
            return None
        return item.value

    def _cleanup(self) -> None:
        now = time.time()
        expired = [k for k, v in self._items.items() if (now - v.created_at) > self._ttl]
        for k in expired:
            self._items.pop(k, None)


daily_plan_store = InMemoryPlanStore(ttl_seconds=3600)

