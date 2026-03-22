interface RunStatsProps {
  floor: number;
  actionsCount: number;
  screen: string;
}

export default function RunStats({ floor, actionsCount, screen }: RunStatsProps) {
  return (
    <div className="bg-gray-900 rounded-lg p-4 border border-gray-800">
      <h2 className="text-sm font-semibold text-gray-400 uppercase mb-2">
        Run Statistics
      </h2>
      <div className="grid grid-cols-3 gap-3">
        <StatBox label="Floor" value={floor.toString()} />
        <StatBox label="Actions" value={actionsCount.toString()} />
        <StatBox label="Screen" value={screen} />
      </div>
    </div>
  );
}

function StatBox({ label, value }: { label: string; value: string }) {
  return (
    <div className="bg-gray-800 rounded px-3 py-2 text-center">
      <div className="text-xs text-gray-500">{label}</div>
      <div className="text-lg font-mono text-gray-200">{value}</div>
    </div>
  );
}
