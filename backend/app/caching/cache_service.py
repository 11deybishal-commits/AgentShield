import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional
import fakeredis
import redis
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import CacheMetadata, WorkspaceSetting

logger = logging.getLogger(__name__)

_redis_client = None


def get_redis_client():
    global _redis_client
    if _redis_client is not None:
        return _redis_client

    settings = get_settings()
    url = (settings.redis_url or "").strip()
    if url.startswith("redis://") or url.startswith("rediss://"):
        try:
            client = redis.Redis.from_url(url, decode_responses=True, socket_connect_timeout=1.5)
            client.ping()
            _redis_client = client
            logger.info("Connected to Redis cache backend.")
            return _redis_client
        except Exception as exc:
            logger.warning("Redis unavailable (%s); falling back to in-memory FakeRedis.", exc)

    _redis_client = fakeredis.FakeRedis(decode_responses=True)
    return _redis_client


def reset_redis_client_for_tests() -> None:
    global _redis_client
    _redis_client = fakeredis.FakeRedis(decode_responses=True)


def get_versions(db: Session) -> Dict[str, int]:
    dv = db.query(WorkspaceSetting).filter_by(key="data_version").first()
    pv = db.query(WorkspaceSetting).filter_by(key="policy_version").first()
    return {
        "data_version": int((dv.value_json or {}).get("version", 1)) if dv else 1,
        "policy_version": int((pv.value_json or {}).get("version", 1)) if pv else 1,
    }


def bump_version(db: Session, key: str) -> int:
    setting = db.query(WorkspaceSetting).filter_by(key=key).first()
    if not setting:
        setting = WorkspaceSetting(key=key, value_json={"version": 2})
        db.add(setting)
        db.commit()
        return 2
    current = int((setting.value_json or {}).get("version", 1))
    new_ver = current + 1
    setting.value_json = {"version": new_ver}
    db.commit()
    return new_ver


class CacheService:
    """
    Permission-scoped, version-aware exact caching engine backed by Redis (with FakeRedis fallback).
    Never caches mutating tool executions or cross-user private responses.
    """

    def __init__(self) -> None:
        self.client = get_redis_client()

    @staticmethod
    def normalize_query(query: str) -> str:
        return " ".join(query.strip().lower().split())

    def build_execution_key(
        self,
        agent_id: str,
        user_id: str,
        user_role: str,
        query: str,
        model_identifier: str,
        data_version: int,
        policy_version: int,
    ) -> str:
        norm = self.normalize_query(query)
        q_hash = hashlib.sha256(norm.encode("utf-8")).hexdigest()[:24]
        return (
            f"agentshield:v1:exec:{agent_id}:u:{user_id}:r:{user_role}:"
            f"dv:{data_version}:pv:{policy_version}:m:{model_identifier}:q:{q_hash}"
        )

    def get_cached_execution(self, db: Session, cache_key: str) -> Optional[Dict[str, Any]]:
        try:
            raw = self.client.get(cache_key)
            if not raw:
                return None
            payload = json.loads(raw)
            meta = db.query(CacheMetadata).filter_by(cache_key=cache_key).first()
            if meta:
                meta.hit_count += 1
                meta.last_hit_at = datetime.now(timezone.utc)
                db.commit()
            return payload
        except Exception as exc:
            logger.warning("Cache read error: %s", exc)
            return None

    def set_cached_execution(
        self,
        db: Session,
        cache_key: str,
        agent_id: str,
        user_scope: str,
        normalized_query: str,
        data_version: int,
        policy_version: int,
        ttl_seconds: int,
        payload: Dict[str, Any],
    ) -> None:
        try:
            self.client.setex(cache_key, ttl_seconds, json.dumps(payload, default=str))
            now = datetime.now(timezone.utc)
            expires = now + timedelta(seconds=ttl_seconds)
            existing = db.query(CacheMetadata).filter_by(cache_key=cache_key).first()
            if existing:
                existing.ttl_seconds = ttl_seconds
                existing.expires_at = expires
            else:
                db.add(
                    CacheMetadata(
                        cache_key=cache_key,
                        agent_id=agent_id,
                        user_scope=user_scope,
                        normalized_query=normalized_query[:500],
                        data_version=data_version,
                        policy_version=policy_version,
                        hit_count=0,
                        ttl_seconds=ttl_seconds,
                        expires_at=expires,
                    )
                )
            db.commit()
        except Exception as exc:
            logger.warning("Cache write error: %s", exc)

    def get_cached_eval(self, eval_key: str) -> Optional[Dict[str, Any]]:
        try:
            raw = self.client.get(eval_key)
            return json.loads(raw) if raw else None
        except Exception:
            return None

    def set_cached_eval(self, eval_key: str, payload: Dict[str, Any], ttl_seconds: int = 300) -> None:
        try:
            self.client.setex(eval_key, ttl_seconds, json.dumps(payload, default=str))
        except Exception:
            pass

    def clear_all(self) -> int:
        try:
            keys = list(self.client.scan_iter("agentshield:*"))
            if keys:
                return int(self.client.delete(*keys))
            return 0
        except Exception:
            return 0
