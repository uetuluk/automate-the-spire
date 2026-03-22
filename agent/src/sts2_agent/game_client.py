from __future__ import annotations

import logging

import httpx

from .config import Config
from .models import ActionRequest, ActionResult, GameState

logger = logging.getLogger(__name__)


class GameClient:
    def __init__(self, config: Config) -> None:
        self._base_url = config.game_api_url
        self._client = httpx.AsyncClient(
            base_url=self._base_url, timeout=15.0
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def health(self) -> dict:
        resp = await self._client.get("/health")
        resp.raise_for_status()
        body = resp.json()
        if not body.get("ok"):
            raise RuntimeError(f"Health check failed: {body}")
        return body["data"]

    async def get_state(self) -> GameState:
        for attempt in range(3):
            resp = await self._client.get("/state")
            if resp.status_code == 503:
                logger.debug("State unavailable (attempt %d), retrying", attempt + 1)
                import asyncio
                await asyncio.sleep(0.5)
                continue
            resp.raise_for_status()
            body = resp.json()
            if not body.get("ok"):
                raise RuntimeError(f"State request failed: {body}")
            return GameState.model_validate(body["data"])
        raise RuntimeError("Game state unavailable after retries")

    async def execute_action(self, request: ActionRequest) -> ActionResult:
        payload = request.model_dump(exclude_none=True)
        logger.debug("Executing action: %s", payload)
        resp = await self._client.post("/action", json=payload)
        body = resp.json()
        if not body.get("ok"):
            error = body.get("error", {})
            code = error.get("code", "unknown")
            message = error.get("message", str(body))
            raise RuntimeError(f"Action failed ({code}): {message}")
        return ActionResult.model_validate(body["data"])
