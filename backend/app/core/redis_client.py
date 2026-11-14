import json
import time
from importlib import import_module
from typing import Any, Optional

from app.core.config import settings

_client: Optional[Any] = None


def get_redis() -> Any:
    global _client
    if _client is None:
        redis_module = import_module("redis")
        _client = redis_module.Redis.from_url(settings.redis_url)
    return _client


LOCK_TTL_SECONDS = 120  # short on purpose: a crashed worker's lock frees itself; live workers renew it


def acquire_lock(name: str, ttl_seconds: int = LOCK_TTL_SECONDS) -> bool:
    return bool(get_redis().set(f"lock:{name}", "1", nx=True, ex=ttl_seconds))


def refresh_lock(name: str, ttl_seconds: int = LOCK_TTL_SECONDS) -> None:
    get_redis().expire(f"lock:{name}", ttl_seconds)


def release_lock(name: str) -> None:
    get_redis().delete(f"lock:{name}")


def heartbeat(worker_name: str, status: str, job_id: Optional[int] = None) -> None:
    payload = {"name": worker_name, "status": status, "job_id": job_id, "last_seen": time.time()}
    get_redis().set(f"worker:{worker_name}", json.dumps(payload), ex=60)


def list_workers() -> list:
    client = get_redis()
    return [json.loads(client.get(key)) for key in client.scan_iter("worker:*") if client.get(key)]
