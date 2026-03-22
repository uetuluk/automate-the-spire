export interface WSStateUpdate {
  type: "state_update";
  screen: string;
  hp: string;
  gold: number;
  energy: number;
  floor: number;
  hand: string[];
  enemies: EnemyInfo[];
  available_actions: string[];
}

export interface EnemyInfo {
  name: string;
  hp: string;
  intent: string;
  alive: boolean;
}

export interface WSDecision {
  type: "decision";
  action: string;
  reasoning: string;
  thought_summary: string;
  params: Record<string, number>;
}

export interface WSActionResult {
  type: "action_result";
  success: boolean;
  action: string;
  new_screen: string;
  message: string;
}

export interface WSAgentStatus {
  type: "agent_status";
  status: "running" | "paused" | "waiting" | "error";
  message: string;
}

export interface WSRecordingStatus {
  type: "recording_status";
  recording: boolean;
  duration: number;
}

export type WSMessage =
  | WSStateUpdate
  | WSDecision
  | WSActionResult
  | WSAgentStatus
  | WSRecordingStatus;

export type UICommand =
  | { type: "pause" }
  | { type: "resume" }
  | { type: "set_speed"; delay_seconds: number }
  | { type: "start_recording" }
  | { type: "stop_recording" };

export interface ActionLogEntry {
  id: number;
  timestamp: Date;
  action: string;
  reasoning: string;
  success?: boolean;
  screen: string;
}
