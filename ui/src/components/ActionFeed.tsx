import type { ActionLogEntry } from "../types/messages";

interface ActionFeedProps {
  entries: ActionLogEntry[];
}

export default function ActionFeed({ entries }: ActionFeedProps) {
  return (
    <div className="bg-gray-900 rounded-lg p-4 border border-gray-800 flex flex-col h-full">
      <h2 className="text-sm font-semibold text-gray-400 uppercase mb-2">
        Action Feed
      </h2>
      <div className="flex-1 overflow-y-auto space-y-2 min-h-0">
        {entries.length === 0 && (
          <p className="text-gray-500 text-sm">No actions yet...</p>
        )}
        {entries.map((entry) => (
          <div
            key={entry.id}
            className={`text-xs p-2 rounded border-l-2 ${
              entry.success === false
                ? "border-red-500 bg-red-950/30"
                : "border-green-600 bg-gray-800"
            }`}
          >
            <div className="flex items-center justify-between mb-1">
              <span className="font-mono text-blue-400">{entry.action}</span>
              <div className="flex items-center gap-2">
                <span className="text-gray-600">{entry.screen}</span>
                <span className="text-gray-600">
                  {entry.timestamp.toLocaleTimeString()}
                </span>
              </div>
            </div>
            {entry.reasoning && (
              <p className="text-gray-400 leading-snug">{entry.reasoning}</p>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
