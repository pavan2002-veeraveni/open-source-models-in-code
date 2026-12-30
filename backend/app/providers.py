import os
import random
import time
from typing import Any
from urllib.parse import urlparse

from openai import APIConnectionError, APITimeoutError, InternalServerError, OpenAI, RateLimitError

from . import db
from .config import settings

TRANSIENT_TYPES = (APITimeoutError, APIConnectionError, RateLimitError, InternalServerError, TimeoutError, ConnectionError)
TRANSIENT_MARKERS = ("timeout", "temporarily", "connection", "429", "500", "502", "503")
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}
CLOUD_LOOPBACK_MSG = (
    "Local loopback endpoint ({url}) is unreachable from Vercel serverless. "
    "Set a publicly reachable OpenAI-compatible LOCAL_BASE_URL (plus LOCAL_API_KEY and LOCAL_MODEL) "
    "or configure HOSTED_API_KEY in Vercel Project Environment Variables."
)


class ProviderError(RuntimeError):
    pass


def _is_loopback_on_cloud(base_url: str) -> bool:
    if not os.getenv("VERCEL"):
        return False
    host = (urlparse(base_url).hostname or "").lower()
    return host in LOOPBACK_HOSTS


def _is_timeout_error(exc: Exception) -> bool:
    return (
        isinstance(exc, (APITimeoutError, TimeoutError))
        or "timeout" in type(exc).__name__.lower()
        or "timeout" in str(exc).lower()
    )


def _is_transient_error(exc: Exception) -> bool:
    if isinstance(exc, TRANSIENT_TYPES):
        return True
    status_code = getattr(exc, "status_code", None)
    if isinstance(status_code, int):
        return status_code in (429, 500, 502, 503, 504)
    return any(marker in str(exc).lower() for marker in TRANSIENT_MARKERS)


class ModelProvider:
    def __init__(self, name: str, base_url: str, api_key: str, model: str):
        self.name, self.base_url, self.api_key, self.model = name, base_url, api_key, model

    @property
    def configured(self) -> bool:
        if not (self.api_key and self.api_key.strip()):
            return False
        if self.name == "local" and _is_loopback_on_cloud(self.base_url):
            return False
        return True

    def complete(
        self,
        messages: list[dict[str, str]],
        run_id: str,
        response_format: dict[str, Any] | None = None,
        max_tokens: int = 400,
        extra_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if self.name == "local" and _is_loopback_on_cloud(self.base_url):
            db.trace(run_id, "provider_call_failed", {
                "provider": self.name,
                "reason": "cloud_loopback_unreachable",
            })
            raise ProviderError(CLOUD_LOOPBACK_MSG.format(url=self.base_url))
        if not self.configured:
            raise ProviderError(f"{self.name} provider is not configured")
        total_started = time.perf_counter()
        client = OpenAI(base_url=self.base_url, api_key=self.api_key, timeout=settings.timeout_seconds, max_retries=0)
        for attempt in range(settings.max_retries + 1):
            attempt_started = time.perf_counter()
            try:
                db.trace(run_id, "provider_call_started", {
                    "provider": self.name,
                    "model": self.model,
                    "attempt": attempt + 1,
                    "timeout_seconds": settings.timeout_seconds,
                    "has_grammar": bool(extra_body and "grammar" in extra_body),
                })
                kwargs: dict[str, Any] = {
                    "model": self.model,
                    "messages": messages,
                    "temperature": 0,
                    "max_tokens": max_tokens,
                }
                if response_format:
                    kwargs["response_format"] = response_format
                if extra_body:
                    kwargs["extra_body"] = extra_body
                response = client.chat.completions.create(**kwargs)
                elapsed_ms = (time.perf_counter() - attempt_started) * 1000
                total_elapsed_ms = (time.perf_counter() - total_started) * 1000
                choice = response.choices[0].message.content or ""
                usage = response.usage
                info: dict[str, Any] = {
                    "text": choice,
                    "latency_ms": elapsed_ms,
                    "total_elapsed_ms": total_elapsed_ms,
                    "input_tokens": getattr(usage, "prompt_tokens", None),
                    "output_tokens": getattr(usage, "completion_tokens", None),
                    "provider": self.name,
                    "model": self.model,
                    "attempt": attempt + 1,
                }
                if info["output_tokens"] and elapsed_ms > 0:
                    info["tokens_per_second"] = info["output_tokens"] / (elapsed_ms / 1000)
                else:
                    info["tokens_per_second"] = None
                db.trace(run_id, "provider_call_succeeded", {k: v for k, v in info.items() if k != "text"})
                return info
            except Exception as exc:
                is_timeout = _is_timeout_error(exc)
                if _is_transient_error(exc) and attempt < settings.max_retries:
                    delay = min(2 ** attempt + random.random() * 0.2, 4)
                    db.trace(run_id, "retry_scheduled", {
                        "provider": self.name,
                        "attempt": attempt + 1,
                        "delay_seconds": round(delay, 3),
                        "error_type": type(exc).__name__,
                    })
                    time.sleep(delay)
                    continue
                event = "timeout" if is_timeout else "provider_call_failed"
                db.trace(run_id, event, {
                    "provider": self.name,
                    "attempt": attempt + 1,
                    "error_type": type(exc).__name__,
                })
                raise ProviderError(f"{self.name} call failed: {type(exc).__name__}") from exc
        raise ProviderError(f"{self.name} call failed")


local = ModelProvider("local", settings.local_base_url, settings.local_api_key, settings.local_model)
hosted = ModelProvider("hosted", settings.hosted_base_url, settings.hosted_api_key, settings.hosted_model)


def ready(provider: ModelProvider) -> dict[str, Any]:
    info: dict[str, Any] = {"configured": provider.configured, "model": provider.model, "endpoint": provider.base_url}
    if provider.name == "local" and _is_loopback_on_cloud(provider.base_url):
        info["reason"] = CLOUD_LOOPBACK_MSG.format(url=provider.base_url)
    return info
