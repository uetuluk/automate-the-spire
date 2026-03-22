from __future__ import annotations

from pydantic import BaseModel


# --- Game State Models (matching STS2-Agent HTTP API) ---


class Power(BaseModel):
    index: int
    power_id: str
    name: str
    amount: int | None = None
    is_debuff: bool = False


class HandCard(BaseModel):
    index: int
    card_id: str
    name: str
    upgraded: bool = False
    target_type: str = "None"
    requires_target: bool = False
    costs_x: bool = False
    star_costs_x: bool = False
    energy_cost: int = 0
    star_cost: int = 0
    playable: bool = False
    unplayable_reason: str | None = None


class IntentDetail(BaseModel):
    index: int
    intent_type: str
    label: str | None = None
    damage: int | None = None
    hits: int | None = None
    total_damage: int | None = None
    status_card_count: int | None = None


class Enemy(BaseModel):
    index: int
    enemy_id: str
    name: str
    current_hp: int
    max_hp: int
    block: int = 0
    is_alive: bool = True
    is_hittable: bool = True
    powers: list[Power] = []
    intent: str | None = None
    move_id: str | None = None
    intents: list[IntentDetail] = []


class Player(BaseModel):
    current_hp: int
    max_hp: int
    block: int = 0
    energy: int = 0
    stars: int = 0
    powers: list[Power] = []


class CombatState(BaseModel):
    player: Player
    hand: list[HandCard] = []
    enemies: list[Enemy] = []


class DeckCard(BaseModel):
    index: int
    card_id: str
    name: str
    upgraded: bool = False
    card_type: str = "Attack"
    rarity: str = "Common"
    costs_x: bool = False
    star_costs_x: bool = False
    energy_cost: int = 0
    star_cost: int = 0


class Relic(BaseModel):
    index: int
    relic_id: str
    name: str
    description: str | None = None
    stack: int | None = None
    is_melted: bool = False


class Potion(BaseModel):
    index: int
    potion_id: str | None = None
    name: str | None = None
    description: str | None = None
    rarity: str | None = None
    occupied: bool = False
    usage: str | None = None
    target_type: str | None = None
    is_queued: bool = False
    requires_target: bool = False
    can_use: bool = False
    can_discard: bool = False


class RunState(BaseModel):
    floor: int = 0
    current_hp: int = 0
    max_hp: int = 0
    gold: int = 0
    max_energy: int = 0
    deck: list[DeckCard] = []
    relics: list[Relic] = []
    potions: list[Potion] = []


class MapNode(BaseModel):
    index: int | None = None
    row: int
    col: int
    node_type: str
    state: str = ""
    visited: bool = False
    is_current: bool = False
    is_available: bool = False
    is_start: bool = False
    is_boss: bool = False
    is_second_boss: bool = False
    parents: list[dict] = []
    children: list[dict] = []


class MapState(BaseModel):
    current_node: dict | None = None
    is_travel_enabled: bool = False
    is_traveling: bool = False
    map_generation_count: int = 0
    rows: int = 0
    cols: int = 0
    starting_node: dict | None = None
    boss_node: dict | None = None
    second_boss_node: dict | None = None
    available_nodes: list[MapNode] = []
    nodes: list[MapNode] = []


class RewardItem(BaseModel):
    index: int
    reward_type: str
    description: str = ""
    claimable: bool = False


class CardOption(BaseModel):
    index: int
    card_id: str
    name: str
    upgraded: bool = False


class RewardState(BaseModel):
    pending_card_choice: bool = False
    can_proceed: bool = False
    rewards: list[RewardItem] = []
    card_options: list[CardOption] = []
    alternatives: list[dict] = []


class EventOption(BaseModel):
    index: int
    text_key: str = ""
    title: str = ""
    description: str = ""
    is_locked: bool = False
    is_proceed: bool = False
    will_kill_player: bool = False
    has_relic_preview: bool = False


class EventState(BaseModel):
    event_id: str = ""
    title: str = ""
    description: str = ""
    is_finished: bool = False
    options: list[EventOption] = []


class ShopCard(BaseModel):
    index: int
    card_id: str = ""
    name: str = ""
    price: int = 0
    available: bool = False
    upgraded: bool = False
    card_type: str = ""
    rarity: str = ""
    energy_cost: int = 0
    star_cost: int = 0


class ShopRelic(BaseModel):
    index: int
    name: str = ""
    price: int = 0
    available: bool = False


class ShopPotion(BaseModel):
    index: int
    name: str = ""
    price: int = 0
    available: bool = False


class ShopState(BaseModel):
    is_open: bool = False
    can_open: bool = False
    can_close: bool = False
    cards: list[ShopCard] = []
    relics: list[ShopRelic] = []
    potions: list[ShopPotion] = []
    card_removal: dict | None = None


class RestOption(BaseModel):
    index: int
    option_id: str
    title: str = ""
    description: str = ""
    is_enabled: bool = True


class RestState(BaseModel):
    options: list[RestOption] = []


class ChestRelicOption(BaseModel):
    index: int
    relic_id: str
    name: str
    rarity: str = ""


class ChestState(BaseModel):
    is_opened: bool = False
    has_relic_been_claimed: bool = False
    relic_options: list[ChestRelicOption] = []


class SelectionCard(BaseModel):
    index: int
    card_id: str
    name: str
    upgraded: bool = False
    card_type: str = ""
    rarity: str = ""
    energy_cost: int = 0
    star_cost: int = 0


class SelectionState(BaseModel):
    kind: str = ""
    prompt: str = ""
    cards: list[SelectionCard] = []


class ModalState(BaseModel):
    pass


class GameOverState(BaseModel):
    pass


class CharacterSelectState(BaseModel):
    pass


class GameState(BaseModel):
    state_version: int = 0
    run_id: str = ""
    screen: str = "UNKNOWN"
    in_combat: bool = False
    turn: int | None = None
    available_actions: list[str] = []
    combat: CombatState | None = None
    run: RunState | None = None
    map: MapState | None = None
    reward: RewardState | None = None
    selection: SelectionState | None = None
    chest: ChestState | None = None
    event: EventState | None = None
    shop: ShopState | None = None
    rest: RestState | None = None
    character_select: CharacterSelectState | None = None
    modal: ModalState | None = None
    game_over: GameOverState | None = None


# --- Action / Decision Models ---


class ActionRequest(BaseModel):
    action: str
    card_index: int | None = None
    target_index: int | None = None
    option_index: int | None = None


class ActionResult(BaseModel):
    action: str
    status: str = "completed"
    stable: bool = True
    message: str = ""
    state: GameState | None = None


class Decision(BaseModel):
    action: str
    card_index: int | None = None
    target_index: int | None = None
    option_index: int | None = None
    reasoning: str = ""
    thought_summary: str = ""

    def to_action_request(self) -> ActionRequest:
        return ActionRequest(
            action=self.action,
            card_index=self.card_index,
            target_index=self.target_index,
            option_index=self.option_index,
        )


# --- WebSocket Message Models ---


class WSStateUpdate(BaseModel):
    type: str = "state_update"
    screen: str = ""
    hp: str = ""
    gold: int = 0
    energy: int = 0
    floor: int = 0
    hand: list[str] = []
    enemies: list[dict] = []
    potions: list[dict] = []
    relics: list[str] = []
    available_actions: list[str] = []


class WSDecision(BaseModel):
    type: str = "decision"
    action: str
    reasoning: str = ""
    thought_summary: str = ""
    params: dict = {}


class WSActionResult(BaseModel):
    type: str = "action_result"
    success: bool = True
    action: str = ""
    new_screen: str = ""
    message: str = ""


class WSAgentStatus(BaseModel):
    type: str = "agent_status"
    status: str = "running"  # running, paused, waiting, error
    message: str = ""


class WSRecordingStatus(BaseModel):
    type: str = "recording_status"
    recording: bool = False
    duration: float = 0.0
