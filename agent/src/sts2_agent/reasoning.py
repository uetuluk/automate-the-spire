from __future__ import annotations

import logging

from .config import Config
from .llm_client import LLMClient
from .models import Decision, GameState

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """\
You are an expert Slay the Spire 2 player AI. Analyze the game state and choose the optimal action.

RULES:
- You MUST choose from the available_actions list only.
- For play_card: provide card_index AND target_index if requires_target is true. Cards that say "requires_target: true" NEED target_index.
- For actions with choices (map, rewards, events, shop, rest, chest, selection): provide option_index.
- Check RECENT ACTIONS. Do NOT repeat a successfully completed action. Progress to the next step.
- CHARACTER_SELECT flow: select_character(option_index) -> embark.

Respond with JSON:
{"action": "<name>", "card_index": <int|null>, "target_index": <int|null>, "option_index": <int|null>, "reasoning": "<brief>"}
"""

COMBAT_SYSTEM_PROMPT = """\
You are an expert Slay the Spire 2 combat AI. Plan the ENTIRE turn — all cards to play and then end_turn.

STRATEGY:
- Calculate total incoming damage from enemy intents
- If incoming damage > 0: prioritize enough Block to survive, then deal damage
- Play Power cards first (they have lasting effects)
- Play Attack cards on the highest-threat enemy (most damage intent, or lowest HP for lethal)
- Use all energy efficiently — don't waste energy by ending turn early
- If a card requires_target, you MUST specify target_index (enemy index)
- Only play cards where playable=true

Respond with a JSON object containing a "plan" array of actions to execute in order, and overall "reasoning":
{
  "reasoning": "<overall turn strategy>",
  "plan": [
    {"action": "play_card", "card_index": 0, "target_index": 0},
    {"action": "play_card", "card_index": 2},
    {"action": "end_turn"}
  ]
}
"""


def _format_combat_state(state: GameState) -> str:
    assert state.combat is not None
    p = state.combat.player
    lines = [
        f"SCREEN: COMBAT (Turn {state.turn})",
        f"Player: {p.current_hp}/{p.max_hp} HP, {p.block} Block, {p.energy} Energy, {p.stars} Stars",
    ]
    if p.powers:
        powers = ", ".join(
            f"{pw.name}({pw.amount})" for pw in p.powers
        )
        lines.append(f"Player Powers: {powers}")

    lines.append("\nHAND:")
    for card in state.combat.hand:
        target = f" (needs target)" if card.requires_target else ""
        playable = " [PLAYABLE]" if card.playable else f" [UNPLAYABLE: {card.unplayable_reason}]"
        lines.append(
            f"  [{card.index}] {card.name} - Cost: {card.energy_cost}E/{card.star_cost}S{target}{playable}"
        )

    lines.append("\nENEMIES:")
    for enemy in state.combat.enemies:
        if not enemy.is_alive:
            continue
        intent_str = ""
        if enemy.intents:
            parts = []
            for intent in enemy.intents:
                if intent.intent_type == "Attack":
                    dmg = f"{intent.damage}x{intent.hits}" if (intent.hits or 0) > 1 else str(intent.damage)
                    parts.append(f"Attack({dmg})")
                else:
                    parts.append(intent.intent_type)
            intent_str = " | Intent: " + ", ".join(parts)
        powers_str = ""
        if enemy.powers:
            powers_str = " | Powers: " + ", ".join(
                f"{pw.name}({pw.amount})" for pw in enemy.powers
            )
        lines.append(
            f"  [{enemy.index}] {enemy.name}: {enemy.current_hp}/{enemy.max_hp} HP, "
            f"{enemy.block} Block{intent_str}{powers_str}"
        )

    return "\n".join(lines)


def _format_map_state(state: GameState) -> str:
    assert state.map is not None
    lines = ["SCREEN: MAP"]
    if state.map.current_node:
        lines.append(
            f"Current position: row {state.map.current_node.get('row')}, col {state.map.current_node.get('col')}"
        )
    lines.append("\nAVAILABLE NODES:")
    for node in state.map.available_nodes:
        lines.append(
            f"  [{node.index}] {node.node_type} at row {node.row}, col {node.col}"
        )
    return "\n".join(lines)


def _format_reward_state(state: GameState) -> str:
    assert state.reward is not None
    lines = ["SCREEN: REWARD"]
    if state.reward.pending_card_choice:
        lines.append("CARD CHOICE:")
        for card in state.reward.card_options:
            lines.append(f"  [{card.index}] {card.name} (upgraded={card.upgraded})")
        if state.reward.alternatives:
            lines.append("  [skip] Skip card reward")
    else:
        lines.append("REWARDS:")
        for reward in state.reward.rewards:
            claimable = " [CLAIMABLE]" if reward.claimable else ""
            lines.append(f"  [{reward.index}] {reward.reward_type}: {reward.description}{claimable}")
        if state.reward.can_proceed:
            lines.append("  -> Can proceed (action: proceed)")
    return "\n".join(lines)


def _format_event_state(state: GameState) -> str:
    assert state.event is not None
    lines = [
        f"SCREEN: EVENT - {state.event.title}",
        f"Description: {state.event.description}",
        "\nOPTIONS:",
    ]
    for opt in state.event.options:
        locked = " [LOCKED]" if opt.is_locked else ""
        proceed = " [PROCEED]" if opt.is_proceed else ""
        lines.append(
            f"  [{opt.index}] {opt.title}: {opt.description}{locked}{proceed}"
        )
    return "\n".join(lines)


def _format_shop_state(state: GameState) -> str:
    assert state.shop is not None
    lines = ["SCREEN: SHOP"]
    if not state.shop.is_open:
        lines.append("Shop inventory is closed. Action: open_shop_inventory")
        return "\n".join(lines)
    if state.shop.cards:
        lines.append("CARDS:")
        for card in state.shop.cards:
            avail = " [AVAILABLE]" if card.available else " [SOLD]"
            lines.append(f"  [{card.index}] {card.name} - {card.price}g{avail}")
    if state.shop.relics:
        lines.append("RELICS:")
        for relic in state.shop.relics:
            avail = " [AVAILABLE]" if relic.available else " [SOLD]"
            lines.append(f"  [{relic.index}] {relic.name} - {relic.price}g{avail}")
    if state.shop.potions:
        lines.append("POTIONS:")
        for potion in state.shop.potions:
            avail = " [AVAILABLE]" if potion.available else " [SOLD]"
            lines.append(f"  [{potion.index}] {potion.name} - {potion.price}g{avail}")
    if state.shop.card_removal:
        cr = state.shop.card_removal
        avail = " [AVAILABLE]" if cr.get("available") else ""
        lines.append(f"CARD REMOVAL: {cr.get('price', '?')}g{avail}")
    return "\n".join(lines)


def _format_rest_state(state: GameState) -> str:
    assert state.rest is not None
    lines = ["SCREEN: REST SITE", "OPTIONS:"]
    for opt in state.rest.options:
        enabled = "" if opt.is_enabled else " [DISABLED]"
        lines.append(f"  [{opt.index}] {opt.option_id}: {opt.title} - {opt.description}{enabled}")
    return "\n".join(lines)


def _format_chest_state(state: GameState) -> str:
    assert state.chest is not None
    lines = ["SCREEN: CHEST"]
    if not state.chest.is_opened:
        lines.append("Chest is closed. Action: open_chest")
    elif state.chest.relic_options:
        lines.append("RELIC OPTIONS:")
        for relic in state.chest.relic_options:
            lines.append(f"  [{relic.index}] {relic.name} ({relic.rarity})")
    return "\n".join(lines)


def _format_selection_state(state: GameState) -> str:
    assert state.selection is not None
    lines = [
        f"SCREEN: CARD SELECTION ({state.selection.kind})",
        f"Prompt: {state.selection.prompt}",
        "CARDS:",
    ]
    for card in state.selection.cards:
        lines.append(
            f"  [{card.index}] {card.name} ({card.card_type}, {card.rarity})"
        )
    return "\n".join(lines)


def _format_run_info(state: GameState) -> str:
    if not state.run:
        return ""
    r = state.run
    lines = [
        f"\nRUN INFO: Floor {r.floor}, {r.current_hp}/{r.max_hp} HP, {r.gold} Gold, {r.max_energy} Energy",
        f"Deck size: {len(r.deck)} cards",
    ]
    return "\n".join(lines)


def _format_character_select(state: GameState) -> str:
    lines = [
        "SCREEN: CHARACTER_SELECT",
        "Flow: 1) select_character(option_index=<character>) to pick a character",
        "      2) embark to start the run",
        "If you already used select_character, now use embark.",
    ]
    return "\n".join(lines)


def _format_main_menu(state: GameState) -> str:
    lines = [
        "SCREEN: MAIN_MENU",
        "Use open_character_select to start a new run.",
        "Use continue_run if a run is already in progress.",
    ]
    return "\n".join(lines)


def _format_modal(state: GameState) -> str:
    lines = ["SCREEN: MODAL (blocking popup)"]
    if state.modal:
        lines.append("A popup is blocking. Use proceed/confirm_modal/dismiss_modal to continue.")
    return "\n".join(lines)


def _format_game_over(state: GameState) -> str:
    lines = [
        "SCREEN: GAME_OVER",
        "The run has ended. Use proceed or return_to_main_menu.",
    ]
    return "\n".join(lines)


def format_state_for_llm(state: GameState) -> str:
    """Format the game state into a human-readable string for the LLM."""
    screen_formatters = {
        "COMBAT": _format_combat_state,
        "MAP": _format_map_state,
        "REWARD": _format_reward_state,
        "EVENT": _format_event_state,
        "SHOP": _format_shop_state,
        "REST": _format_rest_state,
        "CHEST": _format_chest_state,
        "CARD_SELECTION": _format_selection_state,
        "CHARACTER_SELECT": _format_character_select,
        "MAIN_MENU": _format_main_menu,
        "MODAL": _format_modal,
        "GAME_OVER": _format_game_over,
    }

    formatter = screen_formatters.get(state.screen)
    if formatter:
        text = formatter(state)
    else:
        text = f"SCREEN: {state.screen}"

    text += _format_run_info(state)
    text += f"\n\nAVAILABLE ACTIONS: {', '.join(state.available_actions)}"
    return text


# Safe fallback actions per screen type
_SAFE_FALLBACKS: dict[str, str] = {
    "COMBAT": "end_turn",
    "MAP": "choose_map_node",
    "REWARD": "proceed",
    "EVENT": "choose_event_option",
    "REST": "choose_rest_option",
    "SHOP": "proceed",
    "CHEST": "proceed",
    "CARD_SELECTION": "select_deck_card",
    "MODAL": "proceed",
    "GAME_OVER": "proceed",
    "CHARACTER_SELECT": "proceed",
}


def _make_fallback(state: GameState) -> Decision:
    """Create a safe fallback decision when LLM fails."""
    action = _SAFE_FALLBACKS.get(state.screen, "proceed")
    # Use first available action if fallback isn't available
    if action not in state.available_actions and state.available_actions:
        action = state.available_actions[0]
    return Decision(
        action=action,
        option_index=0 if action != "end_turn" else None,
        reasoning="Fallback action (LLM response could not be parsed)",
        thought_summary="Using fallback action",
    )


async def decide(
    llm: LLMClient,
    config: Config,
    state: GameState,
    knowledge_context: str,
    recent_actions: list[dict] | None = None,
) -> Decision:
    """Use the LLM to decide the next action."""
    state_text = format_state_for_llm(state)
    max_tokens = config.max_tokens_for_screen(state.screen)

    user_content = state_text
    if knowledge_context:
        user_content = f"{knowledge_context}\n\n---\n\n{state_text}"

    # Add recent action history so the LLM doesn't repeat itself
    if recent_actions:
        history_lines = []
        for entry in recent_actions[-10:]:
            result_str = "OK" if entry.get("success", True) else "FAILED"
            history_lines.append(
                f"  - {entry['action']}({entry.get('params', {})}) -> {result_str}"
            )
        user_content += "\n\nRECENT ACTIONS (most recent last):\n" + "\n".join(history_lines)

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]

    try:
        result = await llm.chat_json(messages, max_tokens=max_tokens)
    except Exception:
        logger.exception("LLM call failed, using fallback")
        return _make_fallback(state)

    action = result.get("action", "")
    if action not in state.available_actions:
        logger.warning(
            "LLM chose unavailable action '%s', available: %s",
            action,
            state.available_actions,
        )
        return _make_fallback(state)

    return Decision(
        action=action,
        card_index=result.get("card_index"),
        target_index=result.get("target_index"),
        option_index=result.get("option_index"),
        reasoning=result.get("reasoning", ""),
        thought_summary=result.get("reasoning", "")[:120],
    )


async def decide_combat_turn(
    llm: LLMClient,
    config: Config,
    state: GameState,
    knowledge_context: str,
) -> list[Decision]:
    """Plan an entire combat turn — returns a list of actions to execute sequentially."""
    state_text = format_state_for_llm(state)

    user_content = state_text
    if knowledge_context:
        user_content = f"{knowledge_context}\n\n---\n\n{state_text}"

    messages = [
        {"role": "system", "content": COMBAT_SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]

    try:
        result = await llm.chat_json(messages, max_tokens=config.max_tokens_combat)
    except Exception:
        logger.exception("Combat LLM call failed, ending turn")
        return [Decision(action="end_turn", reasoning="LLM failed", thought_summary="Fallback: end turn")]

    reasoning = result.get("reasoning", "")
    plan = result.get("plan", [])

    if not plan:
        logger.warning("LLM returned empty combat plan")
        return [Decision(action="end_turn", reasoning=reasoning, thought_summary=reasoning[:120])]

    decisions = []
    for step in plan:
        action = step.get("action", "")
        if action not in ("play_card", "end_turn", "use_potion", "discard_potion"):
            logger.warning("Skipping invalid combat action: %s", action)
            continue
        decisions.append(Decision(
            action=action,
            card_index=step.get("card_index"),
            target_index=step.get("target_index"),
            option_index=step.get("option_index"),
            reasoning=reasoning,
            thought_summary=reasoning[:120],
        ))

    # Always ensure turn ends
    if not decisions or decisions[-1].action != "end_turn":
        decisions.append(Decision(action="end_turn", reasoning="End turn", thought_summary="End turn"))

    return decisions
