from __future__ import annotations

import asyncio
import json
import logging
import time

from .config import Config
from .game_client import GameClient
from .knowledge import KnowledgeBase
from .llm_client import LLMClient
from .logger import ActionLog, setup_logging
from .models import Decision, WSAgentStatus, WSDecision, WSActionResult, WSStateUpdate
from .reasoning import decide, decide_combat_turn, format_state_for_llm
from .recorder import Recorder
from .screenshot import ScreenshotCapture
from .websocket_server import manager, run_server

logger = logging.getLogger(__name__)


class Agent:
    def __init__(self) -> None:
        self.config = Config()
        self.game = GameClient(self.config)
        self.llm = LLMClient(self.config)
        self.knowledge = KnowledgeBase(self.config)
        self.action_log = ActionLog(self.config)
        self.recorder = Recorder(self.config)
        self.screenshot = ScreenshotCapture(
            fps=self.config.screenshot_fps,
            jpeg_quality=self.config.screenshot_quality,
        )

        self._paused = False
        self._action_delay = self.config.action_delay
        self._running = True
        self._recent_actions: list[dict] = []

    async def start(self) -> None:
        setup_logging(self.config)
        self.knowledge.load()
        self._register_codex_tools()
        manager.set_command_handler(self._handle_ui_command)

        logger.info("Starting agent with model: %s", self.config.openrouter_model)
        logger.info("Game API: %s", self.config.game_api_url)

        # Run WebSocket server, game loop, and screenshot capture concurrently
        await asyncio.gather(
            run_server(self.config.ws_host, self.config.ws_port),
            self._game_loop(),
            self.screenshot.start(manager.broadcast),
        )

    def _register_codex_tools(self) -> None:
        """Register knowledge base lookups as LLM tools."""
        kb = self.knowledge

        def _fmt(data: dict | list | None, fallback: str = "Not found") -> str:
            if data is None:
                return fallback
            return json.dumps(data, ensure_ascii=False, indent=1)

        self.llm.register_tool("lookup_card", lambda card_id: _fmt(kb.lookup_card(card_id), f"Card '{card_id}' not found"))
        self.llm.register_tool("lookup_monster", lambda enemy_id: _fmt(kb.lookup_monster(enemy_id), f"Monster '{enemy_id}' not found"))
        self.llm.register_tool("lookup_relic", lambda relic_id: _fmt(kb.lookup_relic(relic_id), f"Relic '{relic_id}' not found"))
        self.llm.register_tool("lookup_potion", lambda potion_id: _fmt(kb.lookup_potion(potion_id), f"Potion '{potion_id}' not found"))
        self.llm.register_tool("lookup_event", lambda event_id: _fmt(kb.lookup_event(event_id), f"Event '{event_id}' not found"))
        self.llm.register_tool("search_cards", lambda query: _fmt(kb.search_cards(query), "No cards found"))

        # Broadcast tool calls to UI
        def _on_tool_call(tool_name: str, args: dict, result_preview: str) -> None:
            import asyncio
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(manager.broadcast({
                    "type": "tool_call",
                    "tool": tool_name,
                    "args": args,
                    "result_preview": result_preview,
                }))
            except RuntimeError:
                pass  # no event loop

        self.llm.set_tool_call_listener(_on_tool_call)

        # Broadcast LLM stream chunks to UI
        def _on_stream_chunk(chunk: str) -> None:
            import asyncio
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(manager.broadcast({
                    "type": "stream_chunk",
                    "content": chunk,
                }))
            except RuntimeError:
                pass

        self.llm.set_stream_listener(_on_stream_chunk)

    async def stop(self) -> None:
        self._running = False
        self.recorder.stop()
        await self.game.close()
        await self.llm.close()

    async def _game_loop(self) -> None:
        # Wait for game to be ready
        logger.info("Waiting for game connection...")
        while self._running:
            try:
                health = await self.game.health()
                logger.info("Game connected: %s", health)
                break
            except Exception:
                await asyncio.sleep(2)

        await manager.broadcast(
            WSAgentStatus(status="running", message="Connected to game").model_dump()
        )

        while self._running:
            try:
                await self._tick()
            except Exception:
                logger.exception("Error in game loop tick")
                await manager.broadcast(
                    WSAgentStatus(status="error", message="Game loop error").model_dump()
                )
                await asyncio.sleep(2)

    async def _tick(self) -> None:
        if self._paused:
            await asyncio.sleep(0.2)
            return

        state = await self.game.get_state()
        logger.info(
            "Screen: %s | Actions: %s",
            state.screen,
            state.available_actions,
        )

        # Broadcast state update
        state_msg = self._make_state_update(state)
        await manager.broadcast(state_msg.model_dump())

        # On screens with no available actions, wait
        if not state.available_actions:
            await manager.broadcast(
                WSAgentStatus(
                    status="waiting",
                    message=f"Screen: {state.screen} (no actions available)",
                ).model_dump()
            )
            await asyncio.sleep(1)
            return

        knowledge_ctx = self.knowledge.get_context_for_state(state)

        # Combat: plan the entire turn at once
        if state.screen == "COMBAT" and "play_card" in state.available_actions:
            await self._execute_combat_turn(state, knowledge_ctx)
        else:
            # Non-combat: single action
            thinking_msg = {
                "REWARD": "Evaluating rewards...",
                "MAP": "Choosing path...",
                "EVENT": "Considering event options...",
                "SHOP": "Browsing shop...",
                "REST": "Deciding rest action...",
                "CARD_SELECTION": "Evaluating card options...",
            }.get(state.screen, f"Deciding ({state.screen})...")
            await manager.broadcast(
                WSAgentStatus(status="thinking", message=thinking_msg).model_dump()
            )

            decision = await decide(
                self.llm, self.config, state, knowledge_ctx,
                recent_actions=self._recent_actions,
            )
            await self._execute_single(decision, state)

        # Broadcast recording status
        if self.recorder.is_recording:
            await manager.broadcast(
                {"type": "recording_status", "recording": True, "duration": self.recorder.duration}
            )

        await asyncio.sleep(self._action_delay)

    async def _execute_combat_turn(self, state: GameState, knowledge_ctx: str) -> None:
        """Plan and execute an entire combat turn."""
        # Show thinking status
        await manager.broadcast(
            WSAgentStatus(status="thinking", message="Planning combat turn...").model_dump()
        )

        # Snapshot the original hand so we can map planned indices to card_ids
        original_hand = {c.index: c.card_id for c in state.combat.hand} if state.combat else {}

        plan = await decide_combat_turn(
            self.llm, self.config, state, knowledge_ctx
        )
        logger.info("Combat plan: %d actions", len(plan))

        # Broadcast the overall plan reasoning
        if plan:
            await manager.broadcast(
                WSDecision(
                    action="combat_plan",
                    reasoning=plan[0].reasoning,
                    thought_summary=plan[0].thought_summary,
                    params={"steps": len(plan)},
                ).model_dump()
            )

        played_card_ids: list[str] = []  # track played cards to handle duplicates

        for i, decision in enumerate(plan):
            if self._paused:
                break

            # Re-read state before each action to check if combat ended
            state = await self.game.get_state()
            if state.screen != "COMBAT":
                logger.info("Combat ended mid-turn at step %d", i)
                break

            # Skip actions that aren't available anymore
            if decision.action not in state.available_actions:
                logger.info(
                    "Skipping %s — not in available actions: %s",
                    decision.action, state.available_actions,
                )
                continue

            # Remap card index: the LLM planned with original indices, but the
            # hand shifts after each play. Find the card by card_id in the current hand.
            if decision.action == "play_card" and decision.card_index is not None and state.combat:
                planned_card_id = original_hand.get(decision.card_index)
                if planned_card_id:
                    # Find this card in the current hand, skipping already-played duplicates
                    current_index = None
                    for c in state.combat.hand:
                        if c.card_id == planned_card_id and c.playable:
                            current_index = c.index
                            break
                    if current_index is not None:
                        if current_index != decision.card_index:
                            logger.info(
                                "Remapped card %s: index %d -> %d",
                                planned_card_id, decision.card_index, current_index,
                            )
                        decision = Decision(
                            action=decision.action,
                            card_index=current_index,
                            target_index=decision.target_index,
                            option_index=decision.option_index,
                            reasoning=decision.reasoning,
                            thought_summary=decision.thought_summary,
                        )
                        played_card_ids.append(planned_card_id)
                    else:
                        logger.warning(
                            "Card %s no longer playable in hand, skipping",
                            planned_card_id,
                        )
                        continue

            await self._execute_single(decision, state)

            # Short delay between card plays (just for animation), not full action_delay
            if decision.action == "play_card":
                await asyncio.sleep(0.3)

        # Update state after turn
        await manager.broadcast(self._make_state_update(state).model_dump())

    async def _execute_single(self, decision, state) -> None:
        """Execute a single decision and track it."""
        # Broadcast decision
        await manager.broadcast(
            WSDecision(
                action=decision.action,
                reasoning=decision.reasoning,
                thought_summary=decision.thought_summary,
                params={
                    k: v
                    for k, v in {
                        "card_index": decision.card_index,
                        "target_index": decision.target_index,
                        "option_index": decision.option_index,
                    }.items()
                    if v is not None
                },
            ).model_dump()
        )

        # Execute
        action_entry = {
            "action": decision.action,
            "params": {
                k: v
                for k, v in {
                    "card_index": decision.card_index,
                    "target_index": decision.target_index,
                    "option_index": decision.option_index,
                }.items()
                if v is not None
            },
            "success": True,
        }
        try:
            result = await self.game.execute_action(decision.to_action_request())
            new_screen = result.state.screen if result.state else state.screen
            await manager.broadcast(
                WSActionResult(
                    success=True,
                    action=decision.action,
                    new_screen=new_screen,
                    message=result.message,
                ).model_dump()
            )
        except Exception as e:
            logger.error("Action '%s' failed: %s", decision.action, e)
            action_entry["success"] = False
            action_entry["error"] = str(e)
            await manager.broadcast(
                WSActionResult(
                    success=False,
                    action=decision.action,
                    new_screen=state.screen,
                    message=str(e),
                ).model_dump()
            )

        # Track
        self._recent_actions.append(action_entry)
        self._recent_actions = self._recent_actions[-20:]

        self.action_log.append(
            {
                "timestamp": time.time(),
                "screen": state.screen,
                "action": decision.action,
                "params": action_entry["params"],
                "reasoning": decision.reasoning,
            }
        )

    def _make_state_update(self, state) -> WSStateUpdate:
        hand = []
        enemies = []
        potions = []
        relics = []
        hp = ""
        energy = 0
        gold = 0
        floor = 0

        if state.run:
            hp = f"{state.run.current_hp}/{state.run.max_hp}"
            gold = state.run.gold
            floor = state.run.floor
            potions = [
                {"name": p.name, "slot": p.index, "can_use": p.can_use}
                for p in state.run.potions
                if p.occupied and p.name
            ]
            relics = [r.name for r in state.run.relics]

        if state.combat:
            energy = state.combat.player.energy
            hand = [
                f"{c.name} ({c.energy_cost}E)" + (" [playable]" if c.playable else "")
                for c in state.combat.hand
            ]
            enemies = [
                {
                    "name": e.name,
                    "hp": f"{e.current_hp}/{e.max_hp}",
                    "intent": e.intents[0].intent_type if e.intents else "?",
                    "alive": e.is_alive,
                }
                for e in state.combat.enemies
            ]

        return WSStateUpdate(
            screen=state.screen,
            hp=hp,
            gold=gold,
            energy=energy,
            floor=floor,
            hand=hand,
            enemies=enemies,
            potions=potions,
            relics=relics,
            available_actions=state.available_actions,
        )

    async def _handle_ui_command(self, command: dict) -> None:
        cmd_type = command.get("type", "")
        logger.info("UI command: %s", cmd_type)

        if cmd_type == "pause":
            self._paused = True
            await manager.broadcast(
                WSAgentStatus(status="paused", message="Paused by user").model_dump()
            )
        elif cmd_type == "resume":
            self._paused = False
            await manager.broadcast(
                WSAgentStatus(status="running", message="Resumed").model_dump()
            )
        elif cmd_type == "set_speed":
            self._action_delay = max(0.2, float(command.get("delay_seconds", 1.0)))
            logger.info("Action delay set to %.1fs", self._action_delay)
        elif cmd_type == "start_recording":
            self.recorder.start(
                screen1=self.config.recording_screen_1,
                screen2=self.config.recording_screen_2,
            )
            await manager.broadcast(
                {"type": "recording_status", "recording": self.recorder.is_recording, "duration": 0}
            )
        elif cmd_type == "stop_recording":
            self.recorder.stop()
            await manager.broadcast(
                {"type": "recording_status", "recording": False, "duration": 0}
            )


def main() -> None:
    agent = Agent()
    try:
        asyncio.run(agent.start())
    except KeyboardInterrupt:
        logger.info("Shutting down...")


if __name__ == "__main__":
    main()
