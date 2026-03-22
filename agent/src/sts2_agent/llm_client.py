from __future__ import annotations

import json
import logging
from typing import Any, Callable

from openai import AsyncOpenAI

from .config import Config

logger = logging.getLogger(__name__)

# Tool definitions for the codex
CODEX_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "lookup_card",
            "description": "Look up a card's full details from the Spire Codex: description, cost, damage, block, type, rarity, powers applied.",
            "parameters": {
                "type": "object",
                "properties": {
                    "card_id": {
                        "type": "string",
                        "description": "The card's internal ID (e.g., 'STRIKE_IRONCLAD', 'BASH'). Use the card_id shown in the game state.",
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
            "description": "Look up a monster's details: HP ranges, move patterns, damage values, special abilities.",
            "parameters": {
                "type": "object",
                "properties": {
                    "enemy_id": {
                        "type": "string",
                        "description": "The monster's internal ID (e.g., 'CULTIST', 'JAW_WORM').",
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
            "description": "Look up a relic's details: what it does, when it triggers.",
            "parameters": {
                "type": "object",
                "properties": {
                    "relic_id": {
                        "type": "string",
                        "description": "The relic's internal ID (e.g., 'BURNING_BLOOD').",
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
            "description": "Look up a potion's details: what it does, combat/anytime usage.",
            "parameters": {
                "type": "object",
                "properties": {
                    "potion_id": {
                        "type": "string",
                        "description": "The potion's internal ID.",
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
            "description": "Look up an event's details: options, outcomes, risks.",
            "parameters": {
                "type": "object",
                "properties": {
                    "event_id": {
                        "type": "string",
                        "description": "The event's internal ID.",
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
            "description": "Search for cards by name substring.",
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
        self._client = AsyncOpenAI(
            api_key=config.openrouter_api_key,
            base_url="https://openrouter.ai/api/v1",
            timeout=60.0,
        )
        self._tool_handlers: dict[str, Callable[..., Any]] = {}
        self._on_tool_call: Callable[[str, dict, str], Any] | None = None
        self._on_stream_chunk: Callable[[str], Any] | None = None

    def register_tool(self, name: str, handler: Callable[..., Any]) -> None:
        self._tool_handlers[name] = handler

    def set_tool_call_listener(self, callback: Callable[[str, dict, str], Any]) -> None:
        self._on_tool_call = callback

    def set_stream_listener(self, callback: Callable[[str], Any]) -> None:
        self._on_stream_chunk = callback

    async def close(self) -> None:
        await self._client.close()

    async def chat(
        self,
        messages: list[dict],
        max_tokens: int = 500,
        reasoning_effort: str = "low",
        tools: list[dict] | None = None,
    ) -> str:
        """Chat completion with optional tool use loop."""
        msgs = list(messages)
        max_tool_rounds = 5

        for round_num in range(max_tool_rounds + 1):
            kwargs: dict[str, Any] = {
                "model": self._config.openrouter_model,
                "messages": msgs,
                "max_tokens": max_tokens,
                "temperature": 0.3,
            }

            if tools and round_num < max_tool_rounds:
                kwargs["tools"] = tools
            else:
                kwargs["response_format"] = {"type": "json_object"}

            logger.debug(
                "LLM request (round %d): model=%s, max_tokens=%d, tools=%s",
                round_num, self._config.openrouter_model, max_tokens, bool(tools),
            )

            try:
                response = await self._client.chat.completions.create(**kwargs)
            except Exception as e:
                # If json_object format fails, retry without it
                if "response_format" in kwargs:
                    logger.warning("API call failed with response_format, retrying without: %s", e)
                    kwargs.pop("response_format")
                    response = await self._client.chat.completions.create(**kwargs)
                else:
                    raise

            choice = response.choices[0]
            message = choice.message

            logger.debug(
                "API response: finish=%s, content=%s, tool_calls=%s",
                choice.finish_reason,
                (message.content or "")[:100],
                bool(message.tool_calls),
            )

            # Handle tool calls
            if message.tool_calls and choice.finish_reason == "tool_calls":
                msgs.append(message.model_dump())

                has_unknown = False
                for tc in message.tool_calls:
                    fn_name = tc.function.name
                    try:
                        fn_args = json.loads(tc.function.arguments)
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
                        "tool_call_id": tc.id,
                        "content": result_str,
                    })

                if has_unknown and round_num >= max_tool_rounds - 1:
                    tools = None
                continue

            # Return content
            content = message.content or ""
            logger.debug("LLM response: %s", content[:200])
            return content

        raise RuntimeError("Too many tool call rounds")

    async def chat_json(
        self,
        messages: list[dict],
        max_tokens: int = 500,
        reasoning_effort: str = "low",
        tools: list[dict] | None = None,
    ) -> dict:
        raw = await self.chat(messages, max_tokens, reasoning_effort=reasoning_effort, tools=tools)
        parsed = _try_parse_json(raw)
        if parsed is not None:
            return parsed

        logger.error("Failed to parse LLM response as JSON: %s", raw[:300])
        raise json.JSONDecodeError("Could not parse LLM response", raw[:100], 0)


def _try_parse_json(raw: str) -> dict | None:
    """Try to parse JSON from raw text, handling markdown code blocks and embedded JSON."""
    if not raw or not raw.strip():
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    # Try code blocks
    for marker in ("```json", "```"):
        if marker in raw:
            try:
                start = raw.index(marker) + len(marker)
                end = raw.index("```", start)
                return json.loads(raw[start:end].strip())
            except (ValueError, json.JSONDecodeError):
                pass
    # Try finding first { and matching to end
    for i, ch in enumerate(raw):
        if ch == "{":
            # Find the matching closing brace
            depth = 0
            for j in range(i, len(raw)):
                if raw[j] == "{":
                    depth += 1
                elif raw[j] == "}":
                    depth -= 1
                    if depth == 0:
                        try:
                            return json.loads(raw[i : j + 1])
                        except json.JSONDecodeError:
                            break
            break
    return None
