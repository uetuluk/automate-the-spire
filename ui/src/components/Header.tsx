import type { UICommand } from "../types/messages";

interface HeaderProps {
  connected: boolean;
  agentStatus: string;
  recording: boolean;
  recordingDuration: number;
  speed: number;
  onCommand: (cmd: UICommand) => void;
  layoutMode?: "split" | "combined";
  onToggleLayout?: () => void;
}

export default function Header({
  connected,
  agentStatus,
  recording,
  recordingDuration,
  speed,
  onCommand,
  layoutMode,
  onToggleLayout,
}: HeaderProps) {
  const statusColor = {
    running: "bg-green-500",
    paused: "bg-yellow-500",
    waiting: "bg-blue-500",
    error: "bg-red-500",
    thinking: "bg-purple-500",
  }[agentStatus] ?? "bg-gray-500";

  const formatDuration = (seconds: number) => {
    const m = Math.floor(seconds / 60);
    const s = Math.floor(seconds % 60);
    return `${m}:${s.toString().padStart(2, "0")}`;
  };

  return (
    <header className="flex items-center justify-between px-4 py-3 bg-gray-900 border-b border-gray-800">
      <div className="flex items-center gap-3">
        <h1 className="text-lg font-bold text-white">Automate the Spire</h1>
        <span
          className={`inline-block w-2.5 h-2.5 rounded-full ${connected ? "bg-green-400" : "bg-red-500"}`}
          title={connected ? "Connected" : "Disconnected"}
        />
        <span
          className={`px-2 py-0.5 text-xs rounded-full text-white ${statusColor}`}
        >
          {agentStatus}
        </span>
      </div>

      <div className="flex items-center gap-4">
        {/* Speed Control */}
        <div className="flex items-center gap-2">
          <label className="text-xs text-gray-400">Speed</label>
          <input
            type="range"
            min="0.2"
            max="5"
            step="0.1"
            value={speed}
            onChange={(e) =>
              onCommand({
                type: "set_speed",
                delay_seconds: parseFloat(e.target.value),
              })
            }
            className="w-24 accent-blue-500"
          />
          <span className="text-xs text-gray-400 w-8">{speed.toFixed(1)}s</span>
        </div>

        {/* Pause / Resume */}
        <button
          onClick={() =>
            onCommand({ type: agentStatus === "paused" ? "resume" : "pause" })
          }
          className={`px-3 py-1 text-sm rounded ${
            agentStatus === "paused"
              ? "bg-green-600 hover:bg-green-700"
              : "bg-yellow-600 hover:bg-yellow-700"
          } text-white transition`}
        >
          {agentStatus === "paused" ? "Resume" : "Pause"}
        </button>

        {/* Recording */}
        <button
          onClick={() =>
            onCommand({ type: recording ? "stop_recording" : "start_recording" })
          }
          className={`px-3 py-1 text-sm rounded flex items-center gap-1.5 ${
            recording
              ? "bg-red-600 hover:bg-red-700"
              : "bg-gray-700 hover:bg-gray-600"
          } text-white transition`}
        >
          <span
            className={`w-2 h-2 rounded-full ${recording ? "bg-red-300 animate-pulse" : "bg-gray-400"}`}
          />
          {recording ? `REC ${formatDuration(recordingDuration)}` : "Record"}
        </button>

        {/* Layout Toggle */}
        {onToggleLayout && (
          <button
            onClick={onToggleLayout}
            className="px-3 py-1 text-sm rounded bg-gray-700 hover:bg-gray-600 text-white transition"
          >
            {layoutMode === "combined" ? "Split View" : "Game View"}
          </button>
        )}
      </div>
    </header>
  );
}
