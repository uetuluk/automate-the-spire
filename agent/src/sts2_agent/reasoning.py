from __future__ import annotations

import logging

from .config import Config
from .llm_client import CODEX_TOOLS, LLMClient
from .models import Decision, GameState

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """\
You are an expert Slay the Spire 2 player AI. You understand deck building, card synergies, and game strategy deeply.

Analyze the full game context — your character, deck composition, relics, and the current situation — to make the best decision.

You have access to the Spire Codex tools to look up card details, monster patterns, relic effects, and event outcomes. USE THEM when making strategic decisions like choosing card rewards, evaluating shop items, or understanding events. Do not guess — look things up.

FORMAT RULES:
- You MUST choose from the available_actions list only.
- For play_card: provide card_index AND target_index if requires_target is true.
- For actions with choices (map, rewards, events, shop, rest, chest, selection): provide option_index.
- For skip_reward_cards: no parameters needed.
- Check RECENT ACTIONS. Do NOT repeat a successfully completed action. Progress to the next step.
- CHARACTER_SELECT flow: select_character(option_index) -> embark.

Respond with JSON:
{"action": "<name>", "card_index": <int|null>, "target_index": <int|null>, "option_index": <int|null>, "reasoning": "<brief>"}
"""

COMBAT_SYSTEM_PROMPT = """\
You are an expert Slay the Spire 2 combat AI. Plan the ENTIRE turn — all cards to play.

You have full knowledge of your deck, relics, and character. Use that context to decide the best play order.
Consider your deck's archetype and win condition when choosing targets and card order.

FORMAT RULES:
1. You MUST spend ALL available energy. Do NOT leave energy unspent.
2. If a card has requires_target=true, you MUST provide target_index (enemy index).
3. Only play cards where playable=true.
4. Plan using the card indices shown. The system handles index shifts after each play.
5. For potions: use {"action": "use_potion", "option_index": <slot>, "target_index": <enemy>}. Potions are free (no energy cost). Include target_index if the potion requires_target.

Respond with JSON:
{"reasoning": "<your strategic thinking based on your deck, relics, and the situation>", "plan": [{"action": "play_card", "card_index": 0, "target_index": 0}, ...]}
Do NOT include end_turn — it is added automatically.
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

    # Energy budget summary (context, not strategy)
    playable_cards = [c for c in state.combat.hand if c.playable]
    playable_summary = ", ".join(f"{c.name}({c.energy_cost}E)" for c in playable_cards)
    total_incoming = sum(
        intent.total_damage or 0
        for e in state.combat.enemies if e.is_alive
        for intent in e.intents if intent.intent_type == "Attack"
    )
    lines.append(f"\nENERGY: {p.energy}E available. Playable cards: {playable_summary}")
    lines.append(f"INCOMING DAMAGE THIS TURN: {total_incoming}")

    lines.append("\nHAND:")
    for card in state.combat.hand:
        target = " (requires_target=true)" if card.requires_target else ""
        playable = " [PLAYABLE]" if card.playable else f" [UNPLAYABLE: {card.unplayable_reason}]"
        lines.append(
            f"  [{card.index}] {card.name} - {card.energy_cost}E{target}{playable}"
        )

    # Usable potions
    if state.run and state.run.potions:
        usable = [p for p in state.run.potions if p.occupied and p.can_use]
        if usable:
            lines.append("\nPOTIONS (use with action 'use_potion', option_index=potion slot index):")
            for pot in usable:
                target = f" (requires_target=true)" if pot.requires_target else ""
                lines.append(
                    f"  [option_index={pot.index}] {pot.name}: {pot.description or ''}{target}"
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
    ]

    # Deck composition
    if r.deck:
        attacks = sum(1 for c in r.deck if c.card_type == "Attack")
        skills = sum(1 for c in r.deck if c.card_type == "Skill")
        powers = sum(1 for c in r.deck if c.card_type == "Power")
        deck_names = [f"{c.name}{'(+)' if c.upgraded else ''}" for c in r.deck]
        lines.append(
            f"Deck ({len(r.deck)} cards: {attacks}A/{skills}S/{powers}P): "
            + ", ".join(deck_names)
        )

    # Relics
    if r.relics:
        relic_names = [rel.name for rel in r.relics]
        lines.append(f"Relics: {', '.join(relic_names)}")

    # Potions
    active_potions = [p for p in r.potions if p.occupied and p.name]
    if active_potions:
        potion_names = [p.name for p in active_potions]
        lines.append(f"Potions: {', '.join(potion_names)}")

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
            if entry.get("success", True):
                history_lines.append(
                    f"  - {entry['action']}({entry.get('params', {})}) -> OK"
                )
            else:
                err = entry.get("error", "unknown error")
                history_lines.append(
                    f"  - {entry['action']}({entry.get('params', {})}) -> FAILED: {err}"
                )
        user_content += "\n\nRECENT ACTIONS (most recent last):\n" + "\n".join(history_lines)

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]

    # Use codex tools for strategic screens where looking things up helps
    use_tools = state.screen in ("REWARD", "CARD_SELECTION", "EVENT", "SHOP", "REST", "MAP", "CHEST")
    tools = CODEX_TOOLS if use_tools else None
    reasoning_effort = "medium" if use_tools else "low"

    try:
        result = await llm.chat_json(messages, max_tokens=max_tokens, tools=tools, reasoning_effort=reasoning_effort)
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

    card_index = result.get("card_index")
    target_index = result.get("target_index")
    option_index = result.get("option_index")

    # Fix common LLM confusion: some actions need option_index but LLM sends card_index
    option_actions = {
        "select_deck_card", "choose_map_node", "choose_event_option",
        "choose_rest_option", "claim_reward", "choose_reward_card",
        "buy_card", "buy_relic", "buy_potion", "choose_treasure_relic",
        "use_potion", "discard_potion", "select_character",
    }
    if action in option_actions and option_index is None:
        if card_index is not None:
            logger.info("Remapping card_index=%d to option_index for %s", card_index, action)
            option_index = card_index
            card_index = None
        elif target_index is not None:
            option_index = target_index
            target_index = None

    return Decision(
        action=action,
        card_index=card_index,
        target_index=target_index,
        option_index=option_index,
        reasoning=result.get("reasoning", ""),
        thought_summary=result.get("reasoning", "")[:120],
    )


# Cache of strategies per enemy combination
_enemy_strategy_cache: dict[str, str] = {}


def _get_enemy_key(state: GameState) -> str:
    """Create a key from the set of alive enemies."""
    if not state.combat:
        return ""
    enemies = sorted(e.enemy_id for e in state.combat.enemies if e.is_alive)
    return "|".join(enemies)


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

    # Check if we've fought these enemies before — inject prior strategy
    enemy_key = _get_enemy_key(state)
    cached_strategy = _enemy_strategy_cache.get(enemy_key)
    is_first_encounter = cached_strategy is None
    reasoning_effort = "low"

    if cached_strategy:
        user_content += f"\n\nPRIOR STRATEGY vs these enemies (adapt to current hand):\n{cached_strategy}"
        reasoning_effort = "minimal"
        logger.info("Using cached strategy for %s", enemy_key)
    elif state.turn and state.turn > 1:
        # Not first turn but no cache — still use low effort
        reasoning_effort = "low"
    else:
        # First encounter, first turn — think a bit more
        reasoning_effort = "low"

    messages = [
        {"role": "system", "content": COMBAT_SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]

    try:
        result = await llm.chat_json(
            messages, max_tokens=config.max_tokens_combat,
            reasoning_effort=reasoning_effort,
        )
    except Exception:
        logger.exception("Combat LLM call failed, ending turn")
        return [Decision(action="end_turn", reasoning="LLM failed", thought_summary="Fallback: end turn")]

    reasoning = result.get("reasoning", "")
    plan = result.get("plan", [])

    # Cache strategy for this enemy combination on first encounter
    if is_first_encounter and reasoning and enemy_key:
        _enemy_strategy_cache[enemy_key] = reasoning[:300]
        logger.info("Cached strategy for %s: %s", enemy_key, reasoning[:80])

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

    # Safety net: fill unused energy with remaining playable cards
    if state.combat:
        decisions = _fill_unused_energy(decisions, state, reasoning)

    # Always ensure turn ends
    if not decisions or decisions[-1].action != "end_turn":
        decisions.append(Decision(action="end_turn", reasoning="End turn", thought_summary="End turn"))

    return decisions


def _fill_unused_energy(
    plan: list[Decision], state: GameState, reasoning: str
) -> list[Decision]:
    """Safety net: if the LLM left energy unspent, add remaining playable cards."""
    if not state.combat:
        return plan

    used_indices = {d.card_index for d in plan if d.action == "play_card" and d.card_index is not None}
    energy_used = 0
    for d in plan:
        if d.action == "play_card" and d.card_index is not None:
            for c in state.combat.hand:
                if c.index == d.card_index:
                    energy_used += c.energy_cost
                    break

    remaining = state.combat.player.energy - energy_used
    if remaining <= 0:
        return plan

    logger.info("LLM left %dE unspent, filling with remaining cards", remaining)

    # Find playable cards not in the plan
    available = [
        c for c in state.combat.hand
        if c.playable and c.index not in used_indices and c.energy_cost <= remaining
    ]

    # Remove end_turn from plan, we'll re-add it
    card_plays = [d for d in plan if d.action != "end_turn"]

    for card in available:
        if card.energy_cost > remaining:
            continue
        # Pick first alive enemy for targeted cards
        target = None
        if card.requires_target:
            alive = [e for e in state.combat.enemies if e.is_alive]
            target = alive[0].index if alive else 0
        card_plays.append(Decision(
            action="play_card",
            card_index=card.index,
            target_index=target,
            reasoning=f"(auto) Using remaining {remaining}E on {card.name}",
            thought_summary=f"Filling energy: {card.name}",
        ))
        remaining -= card.energy_cost

    return card_plays
