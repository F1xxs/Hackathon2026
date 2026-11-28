"""Bounded provider retries. Logs token/image usage without document contents."""

import logging
import time

import httpx
import psycopg
from psycopg_pool import PoolTimeout

from backend.core.config import Settings

logger = logging.getLogger(__name__)


def request_json(
    client: httpx.Client,
    url: str,
    payload: dict,
    settings: Settings,
    *,
    task: str,
    model: str,
    database=None,
    material_id=None,
    analysis_id=None,
    image_count: int = 0,
    headers: dict | None = None,
) -> dict:
    for attempt in range(1, settings.provider_attempts + 1):
        response = None
        usage = {}
        try:
            response = client.post(url, json=payload, headers=headers)
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict):
                raise TypeError("Provider response must be an object")
            raw_usage = data.get("usage") or {}
            usage = (
                {
                    name: value
                    for name, value in raw_usage.items()
                    if name in ("prompt_tokens", "completion_tokens")
                    and type(value) is int
                    and value >= 0
                }
                if isinstance(raw_usage, dict)
                else {}
            )
            return data
        except (httpx.TimeoutException, httpx.HTTPStatusError, httpx.TransportError):
            status = response.status_code if response is not None else 0
            if attempt == settings.provider_attempts or status not in (
                0,
                429,
                500,
                502,
                503,
                504,
            ):
                raise
            retry_after = (
                response.headers.get("retry-after", "0")
                if response is not None
                else "0"
            )
            try:
                delay = min(
                    10.0,
                    max(
                        float(retry_after),
                        settings.provider_backoff_seconds * 2 ** (attempt - 1),
                    ),
                )
            except ValueError:
                delay = min(
                    10.0, settings.provider_backoff_seconds * 2 ** (attempt - 1)
                )
            time.sleep(delay)
        finally:
            status = response.status_code if response is not None else 0
            logger.info(
                "ai_usage task=%s model=%s status=%s attempt=%s images=%s tokens=%s",
                task,
                model,
                status,
                attempt,
                image_count,
                usage,
            )
            if database is not None:
                try:
                    with database.pool.connection(timeout=0.01) as conn:
                        conn.execute(
                            """INSERT INTO ai_usage(task,model,material_id,analysis_id,input_tokens,output_tokens,image_count,attempt,status)
                            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                            (
                                task,
                                model,
                                material_id,
                                analysis_id,
                                usage.get("prompt_tokens"),
                                usage.get("completion_tokens"),
                                image_count,
                                attempt,
                                status,
                            ),
                        )
                except (psycopg.Error, PoolTimeout):
                    logger.warning(
                        "ai_usage database unavailable task=%s model=%s status=%s attempt=%s images=%s tokens=%s",
                        task,
                        model,
                        status,
                        attempt,
                        image_count,
                        usage,
                    )
    raise RuntimeError("Provider retry budget exhausted")
