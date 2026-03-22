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

        return "\n\n".join(sections) if sections else ""
