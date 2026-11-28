"""Locatan Earth API adapter."""

import asyncio
import logging
import os
from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from time import monotonic
from typing import Any, Literal, Self
from urllib.parse import urlparse
from uuid import uuid4

import httpx
from dotenv import load_dotenv

log = logging.getLogger(__name__)
DEFAULT_ORIGIN = "https://www.locatan.com"
TRANSIENT = {429, 500, 502, 503, 504}
SEARCH_CAP = 5
MAX_RETRY_DELAY = 15.0
LIVE_ATTEMPT_SECONDS = 12.0
MIN_RETRY_WINDOW_SECONDS = 3.0


class LocatanError(RuntimeError):
    """An API error whose text is safe to show in the local CLI."""

    def __init__(
        self, message: str, *, status_code: int | None = None, reason: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.reason = reason


def retry_delay(response: httpx.Response, attempt: int) -> float:
    retry_after = response.headers.get("Retry-After")
    if retry_after:
        try:
            return max(0, int(retry_after))
        except ValueError:
            try:
                date = parsedate_to_datetime(retry_after)
                return max(0.0, (date - datetime.now(UTC)).total_seconds())
            except (TypeError, ValueError):
                pass
    return 0.5 * 2**attempt


class LocatanClient:
    def __init__(
        self,
        *,
        env_path: Path | None = None,
        dry_run: bool = False,
        live: bool = False,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        env_path = env_path or Path(__file__).resolve().parents[3] / ".env"
        load_dotenv(env_path, override=False)
        base = os.environ.get("LOCATAN_API_BASE", DEFAULT_ORIGIN).rstrip("/")
        parsed = urlparse(base)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.path
            or parsed.query
            or parsed.fragment
        ):
            raise LocatanError("LOCATAN_API_BASE debe indicar un servidor HTTPS sin credenciales.")
        self.key = os.environ.get("LOCATAN_API_KEY", "").strip()
        self.dry_run = dry_run
        try:
            name, default = ("LOCATAN_LIVE_MAX_CONCURRENCY", "8") if live else ("LOCATAN_MAX_CONCURRENCY", "3")
            concurrency = int(os.environ.get(name, default))
            self.remaining_budget = int(os.environ.get("LOCATAN_BUDGET_EUR_CENTS", "0"))
        except ValueError:
            raise LocatanError("La concurrencia y el presupuesto de Locatan deben ser enteros.") from None
        if not 1 <= concurrency <= 20 or self.remaining_budget < 0:
            raise LocatanError(
                "La concurrencia debe estar entre 1 y 20 y el presupuesto debe ser positivo o cero."
            )
        self.semaphore = asyncio.Semaphore(concurrency)
        self.live = live
        self.live_retry_at = 0.0
        self.live_request_interval = 0.35
        self.http = httpx.AsyncClient(
            base_url=base,
            timeout=httpx.Timeout(12, connect=5),
            transport=transport,
            follow_redirects=False,
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        await self.http.aclose()

    async def _request(
        self,
        method: str,
        path: str,
        *,
        authenticated: bool = False,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
        cost: int = 0,
        timeout: httpx.Timeout | None = None,
        deadline_at: float | None = None,
        attempt_seconds: float = LIVE_ATTEMPT_SECONDS,
        on_attempt: Callable[[], None] | None = None,
        on_retry: Callable[[LocatanError], None] | None = None,
    ) -> dict[str, Any]:
        if self.dry_run:
            return {"dry_run": True, "method": method, "path": path, "cost_cap_eur_cents": cost}
        if authenticated and not self.key:
            raise LocatanError("Añade LOCATAN_API_KEY al archivo .env de la raíz.")
        headers = {"Authorization": f"Bearer {self.key}"} if authenticated else {}
        if cost:
            if cost > self.remaining_budget:
                raise LocatanError("El presupuesto de Locatan no cubre la operación.")
            # Reserve the worst-case charge even after a timeout or an ambiguous response.
            self.remaining_budget -= cost
            headers["Idempotency-Key"] = str(uuid4())
            body = {**(body or {}), "max_cost_eur_cents": cost}
        if self.live and deadline_at is None:
            deadline_at = monotonic() + 60
        attempts = 2 if deadline_at is not None else 3
        last_error: LocatanError | None = None

        def can_retry(attempt: int, pause: float) -> bool:
            return attempt + 1 < attempts and (
                deadline_at is None or monotonic() + pause + MIN_RETRY_WINDOW_SECONDS <= deadline_at
            )

        for attempt in range(attempts):
            try:
                async with self.semaphore:
                    remaining = None
                    if deadline_at is not None:
                        while (pause := self.live_retry_at - monotonic()) > 0:
                            if monotonic() + pause + MIN_RETRY_WINDOW_SECONDS > deadline_at:
                                raise last_error or LocatanError(
                                    "El lote quedó en cola tras un límite de frecuencia de Locatan.",
                                    reason="fetch_error_not_sent",
                                )
                            await asyncio.sleep(pause)
                        remaining = deadline_at - monotonic()
                        if remaining <= 0 or (attempt and remaining < MIN_RETRY_WINDOW_SECONDS):
                            raise last_error or LocatanError(
                                "El plazo del análisis terminó antes de enviar el lote.",
                                reason="fetch_error_not_sent",
                            )
                        remaining = min(attempt_seconds, remaining)
                    start = monotonic()
                    if self.live:
                        # Space requests even while earlier batches are still running.
                        self.live_retry_at = start + self.live_request_interval
                    if on_attempt:
                        on_attempt()
                    async with asyncio.timeout(remaining):
                        response = await self.http.request(
                            method,
                            path,
                            params=params,
                            json=body,
                            headers=headers,
                            timeout=timeout if timeout is not None else self.http.timeout,
                        )
                    if deadline_at is not None and response.status_code == 429:
                        self.live_retry_at = max(self.live_retry_at, monotonic() + retry_delay(response, attempt))
                        if self.live:
                            self.live_request_interval = min(1.5, self.live_request_interval * 1.5)
                    elif self.live and response.is_success:
                        self.live_request_interval = max(0.35, self.live_request_interval * 0.96)
            except (httpx.TransportError, TimeoutError) as exc:
                timed_out = isinstance(exc, (httpx.TimeoutException, TimeoutError))
                reason = "fetch_error_timeout" if timed_out else "fetch_error_network"
                log.warning("Locatan %s %s %s intento=%d", method, path, reason, attempt + 1)
                last_error = LocatanError(f"Locatan no respondió a {path}.", reason=reason)
                pause = 0.5 * 2**attempt
                if not can_retry(attempt, pause):
                    raise last_error from None
                if on_retry:
                    on_retry(last_error)
                await asyncio.sleep(pause)
                continue
            log.info(
                "Locatan %s %s status=%d duration_ms=%.1f",
                method,
                path,
                response.status_code,
                (monotonic() - start) * 1000,
            )
            if response.is_success:
                try:
                    result = response.json()
                    if isinstance(result, dict):
                        return result
                except ValueError:
                    pass
                raise LocatanError(
                    f"Locatan devolvió JSON incompatible en {path}.", reason="fetch_error_invalid_response",
                )
            if response.status_code in TRANSIENT:
                pause = retry_delay(response, attempt)
                if (pause <= MAX_RETRY_DELAY or (self.live and response.status_code == 429)) and can_retry(
                    attempt, pause,
                ):
                    last_error = LocatanError(
                        f"Locatan devolvió HTTP {response.status_code}.", status_code=response.status_code,
                    )
                    if on_retry:
                        on_retry(last_error)
                    await asyncio.sleep(pause)
                    continue
            try:
                payload = response.json()
            except ValueError:
                payload = {}
            error = payload.get("error", {}) if isinstance(payload, dict) else {}
            code = error.get("code") if isinstance(error, dict) else None
            detail = error.get("message") if isinstance(error, dict) else None
            suffix = f" ({code})" if isinstance(code, str) else ""
            log.error("Locatan endpoint=%s %s status=%d code=%s", method, path, response.status_code, code)
            message = f"Locatan respondió HTTP {response.status_code} en {method} {path}{suffix}."
            if isinstance(detail, str) and detail.strip():
                message += f" {detail.strip()}"
            if response.status_code == 404:
                message += (
                    " Un 404 indica que Locatan no encuentra esta ruta. La clave no suele "
                    "resolverlo. Comprueba el estado del endpoint con Locatan."
                )
            raise LocatanError(message, status_code=response.status_code)
        raise RuntimeError("Se agotaron los reintentos de Locatan.")

    async def openapi(self) -> dict[str, Any]:
        return await self._request("GET", "/docs/openapi.json")

    async def public_fields(self) -> dict[str, Any]:
        params: dict[str, Any] = {"kind": "fields", "limit": 200}
        result: dict[str, Any] | None = None
        fields: list[dict[str, Any]] = []
        seen: set[str] = set()
        for _ in range(25):
            page = await self._request("GET", "/v1/catalog", params=params)
            if self.dry_run:
                return page
            if not isinstance(page.get("fields"), list):
                raise LocatanError("El catálogo público no devolvió campos compatibles.")
            if result is None:
                result = dict(page)
            fields.extend(item for item in page["fields"] if isinstance(item, dict))
            cursor = page.get("next_cursor")
            if cursor is None:
                result["fields"] = fields
                result["next_cursor"] = None
                return result
            if not isinstance(cursor, str) or cursor in seen:
                raise LocatanError("Locatan devolvió un cursor de catálogo público inválido o repetido.")
            seen.add(cursor)
            params["cursor"] = cursor
        raise LocatanError("Se alcanzó el límite local de páginas del catálogo público.")

    async def coverage(self, country: str) -> dict[str, Any]:
        return await self._request("GET", "/v1/coverage/country", params={"country": country})

    async def catalog_fields(self, operation: Literal["fetch", "search", "enrich"]) -> list[dict[str, Any]]:
        fields: list[dict[str, Any]] = []
        seen: set[str] = set()
        params: dict[str, Any] = {
            "kind": "fields",
            "operation": operation,
            "limit": 200,
        }
        for _ in range(25):
            page = await self._request("GET", "/v1/catalog", authenticated=True, params=params)
            if self.dry_run:
                return [page]
            if not isinstance(page.get("fields"), list):
                raise LocatanError("El catálogo autenticado devolvió campos incompatibles.")
            fields.extend(page["fields"])
            cursor = page.get("next_cursor")
            if cursor is None:
                return fields
            if not isinstance(cursor, str) or cursor in seen:
                raise LocatanError("Locatan devolvió un cursor de catálogo inválido o repetido.")
            seen.add(cursor)
            params["cursor"] = cursor
        raise LocatanError("Se alcanzó el límite local de páginas del catálogo.")

    async def proximity_sets(self) -> dict[str, Any]:
        return await self._request(
            "GET", "/v1/catalog", authenticated=True, params={"kind": "sets"}
        )

    async def catalog_collections(self) -> dict[str, Any]:
        return await self._request(
            "GET", "/v1/catalog", authenticated=True, params={"kind": "collections"}
        )

    async def fetch(self, lat: float, lng: float, fields: list[str]) -> dict[str, Any]:
        return await self._request(
            "POST",
            "/v1/fetch",
            authenticated=True,
            body={"lat": lat, "lng": lng, "fields": fields},
        )

    async def fetch_batch(
        self, locations: list[dict[str, float]], fields: list[str],
        *,
        deadline_at: float | None = None,
        attempt_seconds: float = LIVE_ATTEMPT_SECONDS,
        on_attempt: Callable[[], None] | None = None,
        on_retry: Callable[[LocatanError], None] | None = None,
    ) -> dict[str, Any]:
        return await self._request(
            "POST", "/v1/fetch/batch", authenticated=True,
            body={"locations": locations, "fields": fields},
            timeout=httpx.Timeout(60, connect=5),
            deadline_at=deadline_at,
            attempt_seconds=attempt_seconds,
            on_attempt=on_attempt,
            on_retry=on_retry,
        )

    async def lookup_areas(self, country: str, query: str) -> dict[str, Any]:
        return await self._request(
            "GET",
            "/v1/areas/lookup",
            authenticated=True,
            params={"country": country, "q": query},
        )

    async def proximity(self, lat: float, lng: float, set_id: str) -> dict[str, Any]:
        return await self._request(
            "POST",
            "/v1/proximity",
            authenticated=True,
            body={
                "op": "nearest",
                "origin": {"lat": lat, "lng": lng},
                "set": set_id,
                "n": 1,
                "mode": "straightline",
                "max_cost_eur_cents": 0,
            },
        )

    async def search_areas(self, body: dict[str, Any], *, allow_paid: bool = False) -> dict[str, Any]:
        if not self.dry_run and not allow_paid:
            raise LocatanError("La búsqueda de áreas de pago requiere autorización explícita.")
        return await self._request("POST", "/v1/search", authenticated=True, body=body, cost=SEARCH_CAP)
