interface GameViewProps {
  screenshot: string;
}

export default function GameView({ screenshot }: GameViewProps) {
  if (!screenshot) {
    return (
      <div className="w-full h-full flex items-center justify-center bg-gray-900 rounded-lg border border-gray-800">
        <div className="text-center">
          <div className="text-4xl mb-2 text-gray-700">🎮</div>
          <p className="text-gray-500 text-sm">Waiting for game capture...</p>
          <p className="text-gray-600 text-xs mt-1">
            Game window will appear here
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="w-full h-full flex items-center justify-center">
      <img
        src={`data:image/jpeg;base64,${screenshot}`}
        alt="Game Screen"
        className="max-w-full max-h-full object-contain rounded-lg shadow-2xl"
      />
    </div>
  );
}
