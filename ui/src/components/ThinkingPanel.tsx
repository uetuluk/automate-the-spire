import type { WSDecision } from "../types/messages";

interface ThinkingPanelProps {
  decision: WSDecision | null;
}

export default function ThinkingPanel({ decision }: ThinkingPanelProps) {
  return (
    <div className="bg-gray-900 rounded-lg p-4 border border-gray-800">
      <h2 className="text-sm font-semibold text-gray-400 uppercase mb-2">
        Agent Thinking
      </h2>
      {!decision ? (
        <p className="text-gray-500 text-sm">Waiting for decision...</p>
      ) : (
        <div className="space-y-2">
          <div className="flex items-center gap-2">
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
          {decision.thought_summary !== decision.reasoning && (
            <p className="text-xs text-gray-500 italic">
              {decision.thought_summary}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
