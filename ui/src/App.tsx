import { useCallback, useEffect, useRef, useState } from "react";
import { useWebSocket } from "./hooks/useWebSocket";
import Header from "./components/Header";
import GameStatePanel from "./components/GameStatePanel";
import ActionFeed from "./components/ActionFeed";
import ThinkingPanel from "./components/ThinkingPanel";
import RunStats from "./components/RunStats";
import type {
  ActionLogEntry,
  WSAgentStatus,
  WSDecision,
  WSStateUpdate,
} from "./types/messages";

export default function App() {
  const { connected, lastMessage, send } = useWebSocket();

  const [agentStatus, setAgentStatus] = useState<WSAgentStatus["status"]>("waiting");
  const [agentMessage, setAgentMessage] = useState("");
  const [gameState, setGameState] = useState<WSStateUpdate | null>(null);
  const [decision, setDecision] = useState<WSDecision | null>(null);
  const [toolCalls, setToolCalls] = useState<Array<{ tool: string; args: Record<string, string>; result: string }>>([]);
  const [streamText, setStreamText] = useState("");
  const [actionLog, setActionLog] = useState<ActionLogEntry[]>([]);
  const [recording, setRecording] = useState(false);
  const [recordingDuration, setRecordingDuration] = useState(0);
  const [speed, setSpeed] = useState(1.0);
  const nextId = useRef(0);

  useEffect(() => {
    if (!lastMessage) return;

    switch (lastMessage.type) {
      case "state_update":
        setGameState(lastMessage);
        break;
      case "decision":
        setDecision(lastMessage);
        setToolCalls([]);
        setStreamText("");
        setActionLog((prev) => [
          {
            id: nextId.current++,
            timestamp: new Date(),
            action: lastMessage.action,
            reasoning: lastMessage.reasoning,
            screen: gameState?.screen ?? "",
          },
          ...prev.slice(0, 99),
        ]);
        break;
      case "action_result":
        setActionLog((prev) => {
          if (prev.length === 0) return prev;
          const updated = [...prev];
          updated[0] = { ...updated[0], success: lastMessage.success };
          return updated;
        });
        break;
      case "agent_status":
        setAgentStatus(lastMessage.status);
        setAgentMessage(lastMessage.message);
        if (lastMessage.status === "thinking") {
          setStreamText("");
        }
        break;
      case "recording_status":
        setRecording(lastMessage.recording);
        setRecordingDuration(lastMessage.duration);
        break;
      case "tool_call":
        setToolCalls((prev) => [
          ...prev.slice(-4),
          { tool: lastMessage.tool, args: lastMessage.args, result: lastMessage.result_preview },
        ]);
        break;
      case "stream_chunk":
        setStreamText((prev) => prev + lastMessage.content);
        break;
    }
  }, [lastMessage, gameState?.screen]);

  const handleCommand = useCallback(
    (cmd: Parameters<typeof send>[0]) => {
      if (cmd.type === "set_speed") {
        setSpeed(cmd.delay_seconds);
      }
      send(cmd);
    },
    [send],
  );

  return (
    <div className="min-h-screen bg-gray-950 text-gray-100 flex flex-col">
      <Header
        connected={connected}
        agentStatus={agentStatus}
        recording={recording}
        recordingDuration={recordingDuration}
        speed={speed}
        onCommand={handleCommand}
      />

      <main className="flex-1 p-4 grid grid-cols-2 grid-rows-[1fr_auto] gap-4 min-h-0">
        {/* Left column */}
        <div className="flex flex-col gap-4">
          <GameStatePanel state={gameState} />
          <ThinkingPanel decision={decision} isThinking={agentStatus === "thinking"} thinkingMessage={agentMessage} toolCalls={toolCalls} streamText={streamText} />
        </div>

        {/* Right column */}
        <div className="flex flex-col gap-4 min-h-0">
          <div className="flex-1 min-h-0">
            <ActionFeed entries={actionLog} />
          </div>
        </div>

        {/* Bottom: stats */}
        <div className="col-span-2">
          <RunStats
            floor={gameState?.floor ?? 0}
            actionsCount={actionLog.length}
            screen={gameState?.screen ?? "N/A"}
          />
        </div>
      </main>
    </div>
  );
}
