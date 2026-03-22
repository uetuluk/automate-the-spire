from __future__ import annotations

import asyncio
import logging
import time

from .config import Config
from .game_client import GameClient
from .knowledge import KnowledgeBase
from .llm_client import LLMClient
from .logger import ActionLog, setup_logging
from .models import WSAgentStatus, WSDecision, WSActionResult, WSStateUpdate
from .reasoning import decide, decide_combat_turn, format_state_for_llm
from .recorder import Recorder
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

        self._paused = False
        self._action_delay = self.config.action_delay
        self._running = True
        self._recent_actions: list[dict] = []

    async def start(self) -> None:
        setup_logging(self.config)
        self.knowledge.load()
        manager.set_command_handler(self._handle_ui_command)

        logger.info("Starting agent with model: %s", self.config.openrouter_model)
        logger.info("Game API: %s", self.config.game_api_url)

        # Run WebSocket server and game loop concurrently
        await asyncio.gather(
            run_server(self.config.ws_host, self.config.ws_port),
            self._game_loop(),
        )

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

        for i, decision in enumerate(plan):
            if self._paused:
                break

            await self._execute_single(decision, state)

            # Re-read state after each card play to check if combat ended
            if decision.action == "play_card":
                await asyncio.sleep(0.3)  # let animation settle
                state = await self.game.get_state()
                if state.screen != "COMBAT":
                    logger.info("Combat ended mid-turn at step %d", i)
                    break
                # Update state broadcast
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
        hp = ""
        energy = 0
        gold = 0
        floor = 0

        if state.run:
            hp = f"{state.run.current_hp}/{state.run.max_hp}"
            gold = state.run.gold
            floor = state.run.floor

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
