from __future__ import annotations

import json
import logging
from typing import Any, Callable

import httpx

from .config import Config

logger = logging.getLogger(__name__)

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

# Tool definitions for the codex
CODEX_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "lookup_card",
            "description": "Look up a card's full details from the Spire Codex: description, cost, damage, block, type, rarity, powers applied. Use this to understand what a card does before deciding whether to play it, pick it as a reward, or buy it.",
            "parameters": {
                "type": "object",
                "properties": {
                    "card_id": {
                        "type": "string",
                        "description": "The card's internal ID (e.g., 'STRIKE_IRONCLAD', 'BASH', 'DEFEND_IRONCLAD'). Use the card_id shown in the game state.",
                    }
                },
                "required": ["card_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lookup_monster",
            "description": "Look up a monster's details from the Spire Codex: HP ranges, move patterns, damage values, special abilities. Use this to understand enemy behavior and plan combat strategy.",
            "parameters": {
                "type": "object",
                "properties": {
                    "enemy_id": {
                        "type": "string",
                        "description": "The monster's internal ID (e.g., 'CULTIST', 'JAW_WORM'). Use the enemy_id shown in the game state.",
                    }
                },
                "required": ["enemy_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lookup_relic",
            "description": "Look up a relic's details from the Spire Codex: what it does, when it triggers. Use this to understand relic synergies with your deck.",
            "parameters": {
                "type": "object",
                "properties": {
                    "relic_id": {
                        "type": "string",
                        "description": "The relic's internal ID (e.g., 'BURNING_BLOOD'). Use the relic_id from the game state.",
                    }
                },
                "required": ["relic_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lookup_potion",
            "description": "Look up a potion's details from the Spire Codex: what it does, combat/anytime usage.",
            "parameters": {
                "type": "object",
                "properties": {
                    "potion_id": {
                        "type": "string",
                        "description": "The potion's internal ID. Use the potion_id from the game state.",
                    }
                },
                "required": ["potion_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lookup_event",
            "description": "Look up an event's details from the Spire Codex: options, outcomes, risks. Use this to make informed event choices.",
            "parameters": {
                "type": "object",
                "properties": {
                    "event_id": {
                        "type": "string",
                        "description": "The event's internal ID. Use the event_id from the game state.",
                    }
                },
                "required": ["event_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_cards",
            "description": "Search for cards by name substring. Use this when you see a card name but don't know the exact ID, or want to find cards with certain keywords.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Search query — matches against card name (case-insensitive).",
                    }
                },
                "required": ["query"],
            },
        },
    },
]


class LLMClient:
    def __init__(self, config: Config) -> None:
        self._config = config
        self._client = httpx.AsyncClient(timeout=60.0)
        self._tool_handlers: dict[str, Callable[..., Any]] = {}
        self._on_tool_call: Callable[[str, dict, str], Any] | None = None
        self._on_stream_chunk: Callable[[str], Any] | None = None

    def register_tool(self, name: str, handler: Callable[..., Any]) -> None:
        """Register a function that handles a tool call."""
        self._tool_handlers[name] = handler

    def set_tool_call_listener(self, callback: Callable[[str, dict, str], Any]) -> None:
        """Set a callback for tool calls: (tool_name, args, result_preview)."""
        self._on_tool_call = callback

    def set_stream_listener(self, callback: Callable[[str], Any]) -> None:
        """Set a callback for streaming chunks: (chunk_text)."""
        self._on_stream_chunk = callback

    async def close(self) -> None:
        await self._client.aclose()

    async def chat(
        self,
        messages: list[dict],
        max_tokens: int = 500,
        reasoning_effort: str = "low",
        tools: list[dict] | None = None,
    ) -> str:
        """Chat completion with optional tool use loop."""
        headers = {
            "Authorization": f"Bearer {self._config.openrouter_api_key}",
            "Content-Type": "application/json",
        }

        # Work with a mutable copy of messages for the tool loop
        msgs = list(messages)
        max_tool_rounds = 5

        for round_num in range(max_tool_rounds + 1):
            payload: dict = {
                "model": self._config.openrouter_model,
                "messages": msgs,
                "max_tokens": max_tokens,
                "temperature": 0.3,
                "reasoning": {
                    "effort": reasoning_effort,
                    "exclude": True,
                },
                "provider": {
                    "sort": "throughput",
                },
            }
            if tools and round_num < max_tool_rounds:
                payload["tools"] = tools
            else:
                # Last round or no tools — force a direct response
                payload["response_format"] = {"type": "json_object"}

            logger.debug(
                "LLM request (round %d): model=%s, max_tokens=%d, tools=%s",
                round_num,
                self._config.openrouter_model,
                max_tokens,
                bool(tools),
            )

            # Non-streaming for tool calls (streaming + tools is complex)
            resp = await self._client.post(
                OPENROUTER_URL, headers=headers, json=payload
            )
            resp.raise_for_status()
            body = resp.json()

            if "error" in body:
                raise RuntimeError(f"OpenRouter error: {body['error']}")

            choice = body["choices"][0]
            message = choice["message"]
            finish_reason = choice.get("finish_reason", "")

            # If the model wants to call tools
            tool_calls = message.get("tool_calls")
            if tool_calls and finish_reason == "tool_calls":
                # Add assistant message with tool calls
                msgs.append(message)

                has_unknown = False
                for tc in tool_calls:
                    fn_name = tc["function"]["name"]
                    try:
                        fn_args = json.loads(tc["function"]["arguments"])
                    except json.JSONDecodeError:
                        fn_args = {}
                    logger.info("Tool call: %s(%s)", fn_name, fn_args)

                    handler = self._tool_handlers.get(fn_name)
                    if handler:
                        try:
                            result = handler(**fn_args)
                            result_str = json.dumps(result, ensure_ascii=False) if not isinstance(result, str) else result
                        except Exception as e:
                            result_str = json.dumps({"error": str(e)})
                    else:
                        result_str = json.dumps({
                            "error": f"'{fn_name}' is NOT a tool. It is a game action. "
                                     f"Use it in your JSON response as the 'action' field instead."
                        })
                        has_unknown = True

                    logger.info("Tool result: %s -> %s", fn_name, result_str[:200])
                    if self._on_tool_call:
                        self._on_tool_call(fn_name, fn_args, result_str[:150])

                    msgs.append({
                        "role": "tool",
                        "tool_call_id": tc["id"],
                        "content": result_str,
                    })

                # If all calls were to unknown tools, force a final round without tools
                if has_unknown and round_num >= max_tool_rounds - 1:
                    logger.warning("LLM keeps calling unknown tools, forcing final response")
                    tools = None
                continue  # Go to next round with tool results

            # No tool calls — return the content
            content = message.get("content") or ""
            logger.debug("LLM response: %s", content[:200])
            return content

        # Exhausted tool rounds
        raise RuntimeError("Too many tool call rounds")

    async def chat_streaming(
        self,
        messages: list[dict],
        max_tokens: int = 500,
        reasoning_effort: str = "low",
    ) -> str:
        """Chat with streaming — fires on_stream_chunk callback for each token. No tool support."""
        headers = {
            "Authorization": f"Bearer {self._config.openrouter_api_key}",
            "Content-Type": "application/json",
        }
        payload: dict = {
            "model": self._config.openrouter_model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": 0.3,
            "stream": True,
            "provider": {
                "sort": "throughput",
            },
        }

        logger.debug(
            "LLM streaming request: model=%s, max_tokens=%d",
            self._config.openrouter_model,
            max_tokens,
        )

        chunks: list[str] = []
        import asyncio
        try:
            async with asyncio.timeout(45):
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
                            # Content tokens (the actual response)
                            content = delta.get("content", "")
                            if content:
                                chunks.append(content)
                                if self._on_stream_chunk:
                                    self._on_stream_chunk(content)
                        except (json.JSONDecodeError, IndexError, KeyError):
                            continue
        except (asyncio.TimeoutError, TimeoutError):
            logger.warning("Stream timed out after 45s, using partial response")

        result = "".join(chunks)
        logger.debug("LLM streamed response (%d chars): %s", len(result), result[:200])
        return result

    async def chat_json_streaming(
        self,
        messages: list[dict],
        max_tokens: int = 500,
        reasoning_effort: str = "low",
    ) -> dict:
        """Chat with streaming, parse JSON result."""
        raw = await self.chat_streaming(messages, max_tokens, reasoning_effort=reasoning_effort)
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            if "```json" in raw:
                start = raw.index("```json") + 7
                end = raw.index("```", start)
                return json.loads(raw[start:end].strip())
            if "```" in raw:
                start = raw.index("```") + 3
                end = raw.index("```", start)
                return json.loads(raw[start:end].strip())
            logger.error("Failed to parse streamed LLM response: %s", raw[:300])
            raise

    async def chat_json(
        self,
        messages: list[dict],
        max_tokens: int = 500,
        reasoning_effort: str = "low",
        tools: list[dict] | None = None,
    ) -> dict:
        raw = await self.chat(
            messages, max_tokens,
            reasoning_effort=reasoning_effort,
            tools=tools,
        )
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
