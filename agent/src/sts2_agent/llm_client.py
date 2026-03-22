from __future__ import annotations

import json
import logging

import httpx

from .config import Config

logger = logging.getLogger(__name__)

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


class LLMClient:
    def __init__(self, config: Config) -> None:
        self._config = config
        self._client = httpx.AsyncClient(timeout=60.0)

    async def close(self) -> None:
        await self._client.aclose()

    async def chat(
        self,
        messages: list[dict[str, str]],
        max_tokens: int = 500,
    ) -> str:
        headers = {
            "Authorization": f"Bearer {self._config.openrouter_api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self._config.openrouter_model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": 0.3,
            "response_format": {"type": "json_object"},
            "stream": True,
        }

        logger.debug(
            "LLM request: model=%s, max_tokens=%d, messages=%d",
            self._config.openrouter_model,
            max_tokens,
            len(messages),
        )

        # Stream the response for faster time-to-first-token
        chunks: list[str] = []
        async with self._client.stream(
            "POST", OPENROUTER_URL, headers=headers, json=payload
        ) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line.startswith("data: "):
                    continue
                data = line[6:]
                if data.strip() == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                    delta = chunk.get("choices", [{}])[0].get("delta", {})
                    content = delta.get("content", "")
                    if content:
                        chunks.append(content)
                except (json.JSONDecodeError, IndexError, KeyError):
                    continue

        result = "".join(chunks)
        logger.debug("LLM response: %s", result[:200])
        return result

    async def chat_json(
        self,
        messages: list[dict[str, str]],
        max_tokens: int = 500,
    ) -> dict:
        raw = await self.chat(messages, max_tokens)
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            # Try to extract JSON from markdown code blocks
            if "```json" in raw:
                start = raw.index("```json") + 7
                end = raw.index("```", start)
                return json.loads(raw[start:end].strip())
            if "```" in raw:
                start = raw.index("```") + 3
                end = raw.index("```", start)
                return json.loads(raw[start:end].strip())
            logger.error("Failed to parse LLM response as JSON: %s", raw[:300])
            raise
