export type CustomerId = 'C1' | 'C2' | 'C3' | 'C4';

export const CUSTOMER_IDS: readonly CustomerId[] = ['C1', 'C2', 'C3', 'C4'];

export interface TimelineStep {
  id: string;
  step: string;
  name?: string;
  timestamp: number;
}

export type AgentMessageStatus =
  | 'streaming'
  | 'awaiting_approval'
  | 'done'
  | 'error';

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  customerId: CustomerId;
  content: string;
  createdAt: number;
  steps?: TimelineStep[];
  status?: AgentMessageStatus;
  threadId?: string;
  errorMessage?: string;
  durationMs?: number;
}

export interface ApprovalTicket {
  id: number;
  order_id: string;
  amount: number;
  reason: string;
}

export interface SessionMetrics {
  requestCount: number;
  completedCount: number;
  totalResponseTimeMs: number;
  toolCallCount: number;
  decisionsApproved: number;
  decisionsRejected: number;
}

export type ServerHealthStatus =
  | 'checking'
  | 'waking'
  | 'ready'
  | 'error'
  | 'unconfigured';

export interface SseStepEvent {
  step: string;
  name?: string;
}

export interface SseFinalEvent {
  step: 'final';
  reply: string;
  status: 'done' | 'awaiting_approval';
  thread_id: string;
}

export interface ThreadStatusResponse {
  status: 'awaiting_approval' | 'done';
  reply: string;
}

export interface ScenarioPrompt {
  id: string;
  label: string;
  message: string;
  hint: string;
}
