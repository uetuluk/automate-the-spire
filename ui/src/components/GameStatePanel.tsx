import type { WSStateUpdate } from "../types/messages";

interface GameStatePanelProps {
  state: WSStateUpdate | null;
}

export default function GameStatePanel({ state }: GameStatePanelProps) {
  if (!state) {
    return (
      <div className="bg-gray-900 rounded-lg p-4 border border-gray-800">
        <h2 className="text-sm font-semibold text-gray-400 uppercase mb-2">
          Game State
        </h2>
        <p className="text-gray-500">Waiting for game data...</p>
      </div>
    );
  }

  return (
    <div className="bg-gray-900 rounded-lg p-4 border border-gray-800 space-y-3">
      <h2 className="text-sm font-semibold text-gray-400 uppercase">
        Game State
      </h2>

      {/* Screen + Floor */}
      <div className="flex items-center gap-3">
        <span className="px-2 py-0.5 text-xs rounded bg-purple-900 text-purple-200">
          {state.screen}
        </span>
        {state.floor > 0 && (
          <span className="text-xs text-gray-400">Floor {state.floor}</span>
        )}
      </div>

      {/* HP / Energy / Gold */}
      <div className="grid grid-cols-3 gap-2">
        {state.hp && (
          <Stat label="HP" value={state.hp} color="text-red-400" />
        )}
        {state.energy > 0 && (
          <Stat
            label="Energy"
            value={state.energy.toString()}
            color="text-yellow-400"
          />
        )}
        <Stat label="Gold" value={state.gold.toString()} color="text-amber-400" />
      </div>

      {/* Hand */}
      {state.hand.length > 0 && (
        <div>
          <h3 className="text-xs text-gray-500 mb-1">Hand</h3>
          <div className="space-y-0.5">
            {state.hand.map((card, i) => (
              <div
                key={i}
                className={`text-xs px-2 py-1 rounded ${
                  card.includes("[playable]")
                    ? "bg-gray-800 text-gray-200"
                    : "bg-gray-850 text-gray-500"
                }`}
              >
                {card}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Enemies */}
      {state.enemies.length > 0 && (
        <div>
          <h3 className="text-xs text-gray-500 mb-1">Enemies</h3>
          <div className="space-y-1">
            {state.enemies.map((enemy, i) => (
              <div
                key={i}
                className={`text-xs px-2 py-1 rounded bg-gray-800 flex justify-between ${
                  enemy.alive ? "text-gray-200" : "text-gray-600 line-through"
                }`}
              >
                <span>{enemy.name}</span>
                <span>
                  {enemy.hp}{" "}
                  <span className="text-orange-400">[{enemy.intent}]</span>
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Potions */}
      {state.potions.length > 0 && (
        <div>
          <h3 className="text-xs text-gray-500 mb-1">Potions</h3>
          <div className="flex flex-wrap gap-1">
            {state.potions.map((potion, i) => (
              <span
                key={i}
                className={`text-xs px-2 py-1 rounded ${
                  potion.can_use
                    ? "bg-emerald-900/50 text-emerald-300"
                    : "bg-gray-800 text-gray-500"
                }`}
              >
                {potion.name}
              </span>
            ))}
          </div>
        </div>
      )}

      {/* Relics */}
      {state.relics.length > 0 && (
        <div>
          <h3 className="text-xs text-gray-500 mb-1">Relics</h3>
          <div className="flex flex-wrap gap-1">
            {state.relics.map((relic, i) => (
              <span
                key={i}
                className="text-xs px-1.5 py-0.5 rounded bg-amber-900/30 text-amber-300"
              >
                {relic}
              </span>
            ))}
          </div>
        </div>
      )}

      {/* Available Actions */}
      <div>
        <h3 className="text-xs text-gray-500 mb-1">Actions</h3>
        <div className="flex flex-wrap gap-1">
          {state.available_actions.map((action) => (
            <span
              key={action}
              className="text-xs px-1.5 py-0.5 rounded bg-gray-800 text-gray-400"
            >
              {action}
            </span>
          ))}
        </div>
      </div>
    </div>
  );
}

function Stat({
  label,
  value,
  color,
}: {
  label: string;
  value: string;
  color: string;
}) {
  return (
    <div className="bg-gray-800 rounded px-2 py-1">
      <div className="text-xs text-gray-500">{label}</div>
      <div className={`text-sm font-mono ${color}`}>{value}</div>
    </div>
  );
}
