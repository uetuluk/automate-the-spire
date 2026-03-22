from __future__ import annotations

import json
import logging
from pathlib import Path

from .config import Config
from .models import GameState

logger = logging.getLogger(__name__)


class KnowledgeBase:
    def __init__(self, config: Config) -> None:
        self._data_dir = config.data_dir
        self._cards: dict[str, dict] = {}
        self._relics: dict[str, dict] = {}
        self._monsters: dict[str, dict] = {}
        self._potions: dict[str, dict] = {}
        self._events: dict[str, dict] = {}

    def load(self) -> None:
        self._cards = self._load_indexed("cards.json", "id")
        self._relics = self._load_indexed("relics.json", "id")
        self._monsters = self._load_indexed("monsters.json", "id")
        self._potions = self._load_indexed("potions.json", "id")
        self._events = self._load_indexed("events.json", "id")
        logger.info(
            "Knowledge loaded: %d cards, %d relics, %d monsters, %d potions, %d events",
            len(self._cards),
            len(self._relics),
            len(self._monsters),
            len(self._potions),
            len(self._events),
        )

    def _load_indexed(self, filename: str, key_field: str) -> dict[str, dict]:
        path = self._data_dir / filename
        if not path.exists():
            logger.warning("Knowledge file not found: %s", path)
            return {}
        data = json.loads(path.read_text())
        if isinstance(data, list):
            return {item.get(key_field, str(i)): item for i, item in enumerate(data)}
        if isinstance(data, dict):
            return data
        return {}

    def lookup_card(self, card_id: str) -> dict | None:
        return self._cards.get(card_id)

    def lookup_relic(self, relic_id: str) -> dict | None:
        return self._relics.get(relic_id)

    def lookup_monster(self, enemy_id: str) -> dict | None:
        return self._monsters.get(enemy_id)

    def lookup_potion(self, potion_id: str) -> dict | None:
        return self._potions.get(potion_id)

    def lookup_event(self, event_id: str) -> dict | None:
        return self._events.get(event_id)

    def search_cards(self, query: str) -> list[dict]:
        """Search cards by name substring (case-insensitive). Returns up to 10 matches."""
        q = query.lower()
        results = []
        for card in self._cards.values():
            if q in card.get("name", "").lower() or q in card.get("id", "").lower():
                results.append({
                    "id": card.get("id"),
                    "name": card.get("name"),
                    "description": card.get("description"),
                    "cost": card.get("cost"),
                    "type": card.get("type"),
                    "rarity": card.get("rarity"),
                })
                if len(results) >= 10:
                    break
        return results

    def get_context_for_state(self, state: GameState) -> str:
        """Build a knowledge context string relevant to the current game state."""
        sections: list[str] = []

        # Card descriptions for hand
        if state.combat and state.combat.hand:
            card_infos = []
            for card in state.combat.hand:
                info = self.lookup_card(card.card_id)
                if info:
                    desc = info.get("description", "")
                    card_infos.append(f"- {card.name}: {desc}")
            if card_infos:
                sections.append("CARD DETAILS:\n" + "\n".join(card_infos))

        # Enemy info
        if state.combat and state.combat.enemies:
            enemy_infos = []
            for enemy in state.combat.enemies:
                if not enemy.is_alive:
                    continue
                info = self.lookup_monster(enemy.enemy_id)
                if info:
                    moves = info.get("moves", info.get("move_patterns", ""))
                    enemy_infos.append(
                        f"- {enemy.name}: {info.get('description', '')} "
                        f"Moves: {moves}"
                    )
            if enemy_infos:
                sections.append("ENEMY DETAILS:\n" + "\n".join(enemy_infos))

        # Relic descriptions
        if state.run and state.run.relics:
            relic_infos = []
            for relic in state.run.relics:
                info = self.lookup_relic(relic.relic_id)
                if info:
                    relic_infos.append(
                        f"- {relic.name}: {info.get('description', '')}"
                    )
            if relic_infos:
                sections.append("YOUR RELICS:\n" + "\n".join(relic_infos))

        # Potion descriptions
        if state.run and state.run.potions:
            potion_infos = []
            for potion in state.run.potions:
                if not potion.occupied or not potion.potion_id:
                    continue
                info = self.lookup_potion(potion.potion_id)
                if info:
                    potion_infos.append(
                        f"- {potion.name}: {info.get('description', '')}"
                    )
            if potion_infos:
                sections.append("YOUR POTIONS:\n" + "\n".join(potion_infos))

        # Event info
        if state.event:
            info = self.lookup_event(state.event.event_id)
            if info:
                sections.append(
                    f"EVENT INFO:\n{info.get('description', '')}"
                )

        # Card choice context for rewards/selection
        card_choice_ctx = self._get_card_choice_context(state)
        if card_choice_ctx:
            sections.append(card_choice_ctx)

        return "\n\n".join(sections) if sections else ""

    def _get_card_choice_context(self, state: GameState) -> str:
        """Rich context for card reward/selection screens."""
        parts: list[str] = []

        # Deck analysis
        if state.run and state.run.deck:
            deck = state.run.deck
            attacks = sum(1 for c in deck if c.card_type == "Attack")
            skills = sum(1 for c in deck if c.card_type == "Skill")
            powers = sum(1 for c in deck if c.card_type == "Power")
            avg_cost = sum(c.energy_cost for c in deck) / max(len(deck), 1)
            deck_names = [c.name for c in deck]
            parts.append(
                f"DECK ANALYSIS: {len(deck)} cards "
                f"({attacks} Attacks, {skills} Skills, {powers} Powers), "
                f"avg cost {avg_cost:.1f}E\n"
                f"Cards: {', '.join(deck_names)}"
            )

        # Card option details from codex
        options: list[str] = []
        if state.reward and state.reward.pending_card_choice and state.reward.card_options:
            for card in state.reward.card_options:
                info = self.lookup_card(card.card_id)
                if info:
                    desc = info.get("description", "")
                    cost = info.get("cost", "?")
                    ctype = info.get("type", "?")
                    rarity = info.get("rarity", "?")
                    dmg = info.get("damage")
                    blk = info.get("block")
                    extras = []
                    if dmg:
                        extras.append(f"Damage: {dmg}")
                    if blk:
                        extras.append(f"Block: {blk}")
                    extra_str = f" | {', '.join(extras)}" if extras else ""
                    options.append(
                        f"- [{card.index}] {card.name}: {desc} "
                        f"(Cost: {cost}E, {ctype}, {rarity}{extra_str})"
                    )

        if state.selection and state.selection.cards:
            for card in state.selection.cards:
                info = self.lookup_card(card.card_id)
                if info:
                    desc = info.get("description", "")
                    cost = info.get("cost", "?")
                    ctype = info.get("type", "?")
                    options.append(
                        f"- [{card.index}] {card.name}: {desc} "
                        f"(Cost: {cost}E, {ctype})"
                    )

        if options:
            parts.append("CARD OPTIONS (from codex):\n" + "\n".join(options))

        return "\n\n".join(parts) if parts else ""
