import type {
  ApprovalTicket,
  CustomerId,
  SseFinalEvent,
  SseStepEvent,
  ThreadStatusResponse,
} from '../types';

export function getEnvApiUrl(): string {
  const raw =
    import.meta.env.NEXT_PUBLIC_API_URL ??
    import.meta.env.VITE_API_URL ??
    '';
  return String(raw).trim().replace(/\/+$/, '');
}

export function normalizeApiUrl(url: string): string {
  return url.trim().replace(/\/+$/, '');
}

export function formatINR(amount: number): string {
  const isWhole = Math.abs(amount - Math.round(amount)) < 0.001;
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    minimumFractionDigits: isWhole ? 0 : 2,
    maximumFractionDigits: isWhole ? 0 : 2,
  }).format(amount);
}

export function formatDuration(ms: number): string {
  if (ms < 1000) {
    return `${Math.round(ms)}ms`;
  }
  return `${(ms / 1000).toFixed(2)}s`;
}

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

async function readErrorMessage(response: Response): Promise<string> {
  try {
    const text = await response.text();
    if (!text) return `Request failed with status ${response.status}`;
    try {
      const json = JSON.parse(text) as {detail?: string; message?: string};
      return json.detail || json.message || text;
    } catch {
      return text;
    }
  } catch {
    return `Request failed with status ${response.status}`;
  }
}

export async function checkHealth(
  baseUrl: string,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch(`${baseUrl}/health`, {
    method: 'GET',
    signal,
  });
  if (!response.ok) {
    const msg = await readErrorMessage(response);
    throw new ApiError(msg, response.status);
  }
}

export interface StreamChatHandlers {
  onStep: (event: SseStepEvent) => void;
  onFinal: (event: SseFinalEvent) => void;
}

export async function streamChat(
  baseUrl: string,
  customerId: CustomerId,
  message: string,
  handlers: StreamChatHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch(`${baseUrl}/chat`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'text/event-stream',
      'X-Customer-Id': customerId,
    },
    body: JSON.stringify({message}),
    signal,
  });

  if (!response.ok) {
    const msg = await readErrorMessage(response);
    throw new ApiError(msg, response.status);
  }

  if (!response.body) {
    throw new Error('Streaming response body is unavailable.');
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';
  let receivedFinal = false;

  const processFrame = (rawFrame: string) => {
    const lines = rawFrame.split('\n');
    const dataLines: string[] = [];

    for (const line of lines) {
      if (line.startsWith('data:')) {
        dataLines.push(line.slice(5).trimStart());
      }
    }

    if (dataLines.length === 0) return;

    const payloadText = dataLines.join('\n').trim();
    if (!payloadText || payloadText === '[DONE]') return;

    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(payloadText) as Record<string, unknown>;
    } catch {
      return;
    }

    if (parsed.step === 'final') {
      receivedFinal = true;
      handlers.onFinal({
        step: 'final',
        reply: typeof parsed.reply === 'string' ? parsed.reply : '',
        status:
          parsed.status === 'awaiting_approval' ? 'awaiting_approval' : 'done',
        thread_id: typeof parsed.thread_id === 'string' ? parsed.thread_id : '',
      });
    } else if (typeof parsed.step === 'string') {
      handlers.onStep({
        step: parsed.step,
        name: typeof parsed.name === 'string' ? parsed.name : undefined,
      });
    }
  };

  while (true) {
    const {done, value} = await reader.read();
    if (done) {
      buffer += decoder.decode();
      break;
    }

    buffer += decoder.decode(value, {stream: true}).replace(/\r\n/g, '\n');

    let separatorIndex = buffer.indexOf('\n\n');
    while (separatorIndex !== -1) {
      const frame = buffer.slice(0, separatorIndex);
      buffer = buffer.slice(separatorIndex + 2);
      if (frame.trim()) {
        processFrame(frame);
      }
      separatorIndex = buffer.indexOf('\n\n');
    }
  }

  if (buffer.trim()) {
    processFrame(buffer.replace(/\r\n/g, '\n'));
  }

  if (!receivedFinal) {
    throw new Error('Stream ended before receiving a final response.');
  }
}

export async function fetchThreadStatus(
  baseUrl: string,
  threadId: string,
  customerId: CustomerId,
  signal?: AbortSignal,
): Promise<ThreadStatusResponse> {
  const response = await fetch(
    `${baseUrl}/threads/${encodeURIComponent(threadId)}`,
    {
      method: 'GET',
      headers: {
        'X-Customer-Id': customerId,
      },
      signal,
    },
  );

  if (!response.ok) {
    const msg = await readErrorMessage(response);
    throw new ApiError(msg, response.status);
  }

  return (await response.json()) as ThreadStatusResponse;
}

export async function fetchApprovals(
  baseUrl: string,
  adminKey: string,
  signal?: AbortSignal,
): Promise<ApprovalTicket[]> {
  const response = await fetch(`${baseUrl}/admin/approvals`, {
    method: 'GET',
    headers: {
      'X-Admin-Key': adminKey,
    },
    signal,
  });

  if (!response.ok) {
    const msg = await readErrorMessage(response);
    throw new ApiError(msg, response.status);
  }

  const data = (await response.json()) as unknown;
  return Array.isArray(data) ? (data as ApprovalTicket[]) : [];
}

export async function submitApprovalDecision(
  baseUrl: string,
  adminKey: string,
  ticketId: number,
  approved: boolean,
): Promise<void> {
  const response = await fetch(
    `${baseUrl}/admin/approvals/${encodeURIComponent(String(ticketId))}/decision`,
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Admin-Key': adminKey,
      },
      body: JSON.stringify({approved}),
    },
  );

  if (!response.ok) {
    const msg = await readErrorMessage(response);
    throw new ApiError(msg, response.status);
  }
}
