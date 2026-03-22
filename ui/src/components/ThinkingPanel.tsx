import { useEffect, useRef } from "react";
import type { WSDecision } from "../types/messages";

interface ToolCallEntry {
  tool: string;
  args: Record<string, string>;
  result: string;
}

interface ThinkingPanelProps {
  decision: WSDecision | null;
  isThinking: boolean;
  thinkingMessage: string;
  toolCalls: ToolCallEntry[];
  streamText: string;
}

export default function ThinkingPanel({
  decision,
  isThinking,
  thinkingMessage,
  toolCalls,
  streamText,
}: ThinkingPanelProps) {
  const streamRef = useRef<HTMLPreElement>(null);

  // Auto-scroll stream text
  useEffect(() => {
    if (streamRef.current) {
      streamRef.current.scrollTop = streamRef.current.scrollHeight;
    }
  }, [streamText]);

  return (
    <div className="bg-gray-900 rounded-lg p-4 border border-gray-800">
      <h2 className="text-sm font-semibold text-gray-400 uppercase mb-2">
        Agent Thinking
      </h2>

      {isThinking && (
        <div className="flex items-center gap-2 mb-3 p-2 rounded bg-blue-950/40 border border-blue-800/30">
          <span className="w-2 h-2 rounded-full bg-blue-400 animate-pulse" />
          <span className="text-sm text-blue-300">
            {thinkingMessage || "Thinking..."}
          </span>
        </div>
      )}

      {/* Streaming LLM output */}
      {streamText && (
        <pre
          ref={streamRef}
          className="mb-3 p-2 rounded bg-gray-800/50 border border-gray-700/30 text-xs text-green-400 font-mono whitespace-pre-wrap max-h-32 overflow-y-auto"
        >
          {streamText}
        </pre>
      )}

      {/* Tool calls */}
      {toolCalls.length > 0 && (
        <div className="mb-3 space-y-1">
          {toolCalls.map((tc, i) => (
            <div
              key={i}
              className="text-xs p-2 rounded bg-violet-950/30 border border-violet-800/20"
            >
              <div className="flex items-center gap-1.5 mb-0.5">
                <span className="text-violet-400 font-mono">{tc.tool}</span>
                <span className="text-gray-500">
                  (
                  {Object.entries(tc.args)
                    .map(([k, v]) => `${k}="${v}"`)
                    .join(", ")}
                  )
                </span>
              </div>
              <p className="text-gray-400 truncate">{tc.result}</p>
            </div>
          ))}
        </div>
      )}

      {!decision && !isThinking && toolCalls.length === 0 && !streamText ? (
        <p className="text-gray-500 text-sm">Waiting for decision...</p>
      ) : decision ? (
        <div className="space-y-2">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="text-xs px-2 py-0.5 rounded bg-blue-900 text-blue-200 font-mono">
              {decision.action}
            </span>
            {Object.entries(decision.params).map(([k, v]) => (
              <span
                key={k}
                className="text-xs px-1.5 py-0.5 rounded bg-gray-800 text-gray-400"
              >
                {k}={v}
              </span>
            ))}
          </div>
          <p className="text-sm text-gray-300 leading-relaxed">
            {decision.reasoning}
          </p>
        </div>
      ) : null}
    </div>
  );
}
