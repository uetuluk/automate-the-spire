import { useCallback, useEffect, useRef, useState } from "react";
import { useWebSocket } from "./hooks/useWebSocket";
import { useTabRecorder } from "./hooks/useTabRecorder";
import Header from "./components/Header";
import GameStatePanel from "./components/GameStatePanel";
import ActionFeed from "./components/ActionFeed";
import ThinkingPanel from "./components/ThinkingPanel";
import RunStats from "./components/RunStats";
import GameView from "./components/GameView";
import type {
  ActionLogEntry,
  WSAgentStatus,
  WSDecision,
  WSStateUpdate,
} from "./types/messages";

type LayoutMode = "split" | "combined";

export default function App() {
  const { connected, lastMessage, send } = useWebSocket();
  const tabRecorder = useTabRecorder();

  const [layoutMode, setLayoutMode] = useState<LayoutMode>("combined");
  const [agentStatus, setAgentStatus] = useState<WSAgentStatus["status"]>("waiting");
  const [agentMessage, setAgentMessage] = useState("");
  const [gameState, setGameState] = useState<WSStateUpdate | null>(null);
  const [decision, setDecision] = useState<WSDecision | null>(null);
  const [toolCalls, setToolCalls] = useState<Array<{ tool: string; args: Record<string, string>; result: string }>>([]);
  const [streamText, setStreamText] = useState("");
  const [actionLog, setActionLog] = useState<ActionLogEntry[]>([]);
  const [agentRecording, setAgentRecording] = useState(false);
  const [agentRecordingDuration, setAgentRecordingDuration] = useState(0);
  const [speed, setSpeed] = useState(1.0);
  const [screenshot, setScreenshot] = useState("");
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
        setAgentRecording(lastMessage.recording);
        setAgentRecordingDuration(lastMessage.duration);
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
      case "screenshot":
        setScreenshot(lastMessage.image);
        break;
    }
  }, [lastMessage, gameState?.screen]);

  // In combined mode, recording captures the browser tab
  // In split mode, recording uses the agent's ffmpeg
  const isRecording = layoutMode === "combined" ? tabRecorder.recording : agentRecording;
  const recDuration = layoutMode === "combined" ? tabRecorder.duration : agentRecordingDuration;

  const handleCommand = useCallback(
    (cmd: Parameters<typeof send>[0]) => {
      if (cmd.type === "set_speed") {
        setSpeed(cmd.delay_seconds);
      }
      // Intercept recording commands in combined mode
      if (cmd.type === "start_recording" && layoutMode === "combined") {
        tabRecorder.start();
        return;
      }
      if (cmd.type === "stop_recording" && layoutMode === "combined") {
        tabRecorder.stop();
        return;
      }
      send(cmd);
    },
    [send, layoutMode, tabRecorder],
  );

  if (layoutMode === "combined") {
    return (
      <div className="h-screen bg-gray-950 text-gray-100 flex flex-col overflow-hidden">
        <Header
          connected={connected}
          agentStatus={agentStatus}
          recording={isRecording}
          recordingDuration={recDuration}
          speed={speed}
          onCommand={handleCommand}
          layoutMode={layoutMode}
          onToggleLayout={() => setLayoutMode("split")}
        />

        <main className="flex-1 grid grid-cols-[280px_1fr_320px] grid-rows-[1fr_auto] gap-2 p-2 min-h-0">
          {/* Left sidebar: Game State */}
          <div className="flex flex-col gap-2 overflow-y-auto min-h-0">
            <GameStatePanel state={gameState} />
            <RunStats
              floor={gameState?.floor ?? 0}
              actionsCount={actionLog.length}
              screen={gameState?.screen ?? "N/A"}
            />
          </div>

          {/* Center: Game Screen */}
          <div className="min-h-0 flex items-center justify-center">
            <GameView screenshot={screenshot} />
          </div>

          {/* Right sidebar: Thinking + Actions */}
          <div className="flex flex-col gap-2 overflow-hidden min-h-0">
            <ThinkingPanel
              decision={decision}
              isThinking={agentStatus === "thinking"}
              thinkingMessage={agentMessage}
              toolCalls={toolCalls}
              streamText={streamText}
            />
            <div className="flex-1 min-h-0">
              <ActionFeed entries={actionLog} />
            </div>
          </div>
        </main>
      </div>
    );
  }

  // Split mode (original layout, no game view)
  return (
    <div className="min-h-screen bg-gray-950 text-gray-100 flex flex-col">
      <Header
        connected={connected}
        agentStatus={agentStatus}
        recording={isRecording}
        recordingDuration={recDuration}
        speed={speed}
        onCommand={handleCommand}
        layoutMode={layoutMode}
        onToggleLayout={() => setLayoutMode("combined")}
      />

      <main className="flex-1 p-4 grid grid-cols-2 grid-rows-[1fr_auto] gap-4 min-h-0">
        <div className="flex flex-col gap-4">
          <GameStatePanel state={gameState} />
          <ThinkingPanel decision={decision} isThinking={agentStatus === "thinking"} thinkingMessage={agentMessage} toolCalls={toolCalls} streamText={streamText} />
        </div>

        <div className="flex flex-col gap-4 min-h-0">
          <div className="flex-1 min-h-0">
            <ActionFeed entries={actionLog} />
          </div>
        </div>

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
