import {AlertCircle, Loader2, RefreshCw} from 'lucide-react';
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
} from 'react';
import {AdminConsolePane} from './components/AdminConsolePane';
import {CustomerChatPane} from './components/CustomerChatPane';
import {TopBar} from './components/TopBar';
import {
  ApiError,
  checkHealth,
  fetchApprovals,
  fetchThreadStatus,
  getEnvApiUrl,
  normalizeApiUrl,
  streamChat,
  submitApprovalDecision,
} from './lib/api';
import {
  CUSTOMER_IDS,
  type ApprovalTicket,
  type ChatMessage,
  type CustomerId,
  type ServerHealthStatus,
  type SessionMetrics,
} from './types';

function createInitialMessages(): Record<CustomerId, ChatMessage[]> {
  return {
    C1: [],
    C2: [],
    C3: [],
    C4: [],
  };
}

function makeId(prefix: string): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) {
    return `${prefix}_${crypto.randomUUID()}`;
  }
  return `${prefix}_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
}

export default function App() {
  const [theme, setTheme] = useState<'light' | 'dark'>(() => {
    if (typeof window === 'undefined') return 'dark';
    const saved = window.localStorage.getItem('opspilot-theme');
    if (saved === 'light' || saved === 'dark') return saved;
    return 'dark';
  });

  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark');
    try {
      window.localStorage.setItem('opspilot-theme', theme);
    } catch {
      // Ignore storage failures
    }
  }, [theme]);

  const envApiUrl = useMemo(() => getEnvApiUrl(), []);
  const [apiUrl, setApiUrl] = useState<string>(envApiUrl);
  const [manualUrlDraft, setManualUrlDraft] = useState<string>(envApiUrl);

  const [healthStatus, setHealthStatus] = useState<ServerHealthStatus>(
    envApiUrl ? 'checking' : 'unconfigured',
  );
  const [healthError, setHealthError] = useState<string | null>(null);
  const [wakingSeconds, setWakingSeconds] = useState<number>(0);
  const [healthCheckNonce, setHealthCheckNonce] = useState<number>(0);

  const [activeCustomer, setActiveCustomer] = useState<CustomerId>('C1');
  const [messagesByCustomer, setMessagesByCustomer] = useState<
    Record<CustomerId, ChatMessage[]>
  >(createInitialMessages);
  const [streamingByCustomer, setStreamingByCustomer] = useState<
    Record<CustomerId, boolean>
  >({
    C1: false,
    C2: false,
    C3: false,
    C4: false,
  });

  // Kept strictly in memory (never written to localStorage/sessionStorage)
  const [adminKey, setAdminKey] = useState<string>('');
  const [tickets, setTickets] = useState<ApprovalTicket[]>([]);
  const [isLoadingQueue, setIsLoadingQueue] = useState<boolean>(false);
  const [queueError, setQueueError] = useState<string | null>(null);
  const [decisionError, setDecisionError] = useState<string | null>(null);
  const [queuePollNonce, setQueuePollNonce] = useState<number>(0);
  const pendingDecisionIdsRef = useRef<Set<number>>(new Set());

  const [metrics, setMetrics] = useState<SessionMetrics>({
    requestCount: 0,
    completedCount: 0,
    totalResponseTimeMs: 0,
    toolCallCount: 0,
    decisionsApproved: 0,
    decisionsRejected: 0,
  });

  // Health monitoring with friendly ~60s cold-start wake-up banner
  useEffect(() => {
    if (!apiUrl) {
      setHealthStatus('unconfigured');
      setHealthError(null);
      return;
    }

    let cancelled = false;
    const controller = new AbortController();
    const startMs = Date.now();
    setHealthStatus('checking');
    setHealthError(null);
    setWakingSeconds(0);

    const wakeTimer = window.setInterval(() => {
      if (cancelled) return;
      const elapsed = Math.floor((Date.now() - startMs) / 1000);
      setWakingSeconds(elapsed);
      if (elapsed >= 2) {
        setHealthStatus((prev) => (prev === 'ready' ? 'ready' : 'waking'));
      }
    }, 1000);

    const runCheck = async () => {
      while (!cancelled) {
        try {
          await checkHealth(apiUrl, controller.signal);
          if (!cancelled) {
            setHealthStatus('ready');
            setHealthError(null);
          }
          return;
        } catch (err) {
          if (cancelled || controller.signal.aborted) return;
          const elapsed = (Date.now() - startMs) / 1000;
          if (elapsed < 60) {
            setHealthStatus('waking');
            await new Promise((resolve) => window.setTimeout(resolve, 3000));
            continue;
          }
          const message =
            err instanceof Error
              ? err.message
              : 'Unable to reach backend /health endpoint.';
          setHealthStatus('error');
          setHealthError(message);
          return;
        }
      }
    };

    void runCheck();

    return () => {
      cancelled = true;
      controller.abort();
      window.clearInterval(wakeTimer);
    };
  }, [apiUrl, healthCheckNonce]);

  // Identify all awaiting-approval threads across customers
  const awaitingThreads = useMemo(() => {
    const items: Array<{
      messageId: string;
      threadId: string;
      customerId: CustomerId;
    }> = [];
    for (const cid of CUSTOMER_IDS) {
      for (const msg of messagesByCustomer[cid]) {
        if (msg.status === 'awaiting_approval' && msg.threadId) {
          items.push({
            messageId: msg.id,
            threadId: msg.threadId,
            customerId: cid,
          });
        }
      }
    }
    return items;
  }, [messagesByCustomer]);

  const awaitingCountsByCustomer = useMemo(() => {
    const counts: Record<CustomerId, number> = {C1: 0, C2: 0, C3: 0, C4: 0};
    for (const item of awaitingThreads) {
      counts[item.customerId] += 1;
    }
    return counts;
  }, [awaitingThreads]);

  const pollPendingThreadsNow = useCallback(
    async (signal?: AbortSignal) => {
      if (!apiUrl || awaitingThreads.length === 0) return;

      await Promise.all(
        awaitingThreads.map(async (item) => {
          try {
            const res = await fetchThreadStatus(
              apiUrl,
              item.threadId,
              item.customerId,
              signal,
            );
            if (res.status === 'done') {
              setMessagesByCustomer((prev) => ({
                ...prev,
                [item.customerId]: prev[item.customerId].map((m) =>
                  m.id === item.messageId
                    ? {
                        ...m,
                        status: 'done',
                        content: res.reply || m.content,
                      }
                    : m,
                ),
              }));
            }
          } catch {
            // Keep polling on next 2s interval
          }
        }),
      );
    },
    [apiUrl, awaitingThreads],
  );

  // Poll GET /threads/{thread_id} every 2s for awaiting_approval chats
  useEffect(() => {
    if (!apiUrl || awaitingThreads.length === 0) return;

    const controller = new AbortController();
    const intervalId = window.setInterval(() => {
      void pollPendingThreadsNow(controller.signal);
    }, 2000);

    return () => {
      controller.abort();
      window.clearInterval(intervalId);
    };
  }, [apiUrl, awaitingThreads.length, pollPendingThreadsNow]);

  // Poll GET /admin/approvals every 2s when adminKey is present
  useEffect(() => {
    const trimmedKey = adminKey.trim();
    if (!apiUrl || !trimmedKey) {
      setTickets([]);
      setQueueError(null);
      setIsLoadingQueue(false);
      return;
    }

    let cancelled = false;
    let authFailed = false;
    const controller = new AbortController();
    setIsLoadingQueue(true);
    setQueueError(null);

    const loadQueue = async () => {
      if (cancelled || authFailed) return;
      try {
        const list = await fetchApprovals(
          apiUrl,
          trimmedKey,
          controller.signal,
        );
        if (cancelled) return;
        const filtered = list.filter(
          (item) => !pendingDecisionIdsRef.current.has(item.id),
        );
        setTickets(filtered);
        setQueueError(null);
      } catch (err) {
        if (cancelled || controller.signal.aborted) return;
        if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
          authFailed = true;
          setQueueError(
            `Invalid admin key (HTTP ${err.status}). Verify X-Admin-Key and try again.`,
          );
        } else {
          setQueueError(
            err instanceof Error
              ? err.message
              : 'Failed to fetch pending approvals.',
          );
        }
      } finally {
        if (!cancelled) {
          setIsLoadingQueue(false);
        }
      }
    };

    void loadQueue();
    const intervalId = window.setInterval(() => {
      void loadQueue();
    }, 2000);

    return () => {
      cancelled = true;
      controller.abort();
      window.clearInterval(intervalId);
    };
  }, [apiUrl, adminKey, queuePollNonce]);

  const handleSendMessage = useCallback(
    async (text: string) => {
      const targetCustomer = activeCustomer;
      if (!apiUrl || streamingByCustomer[targetCustomer]) return;

      const userMsg: ChatMessage = {
        id: makeId('user'),
        role: 'user',
        customerId: targetCustomer,
        content: text,
        createdAt: Date.now(),
      };

      const assistantMsgId = makeId('agent');
      const assistantMsg: ChatMessage = {
        id: assistantMsgId,
        role: 'assistant',
        customerId: targetCustomer,
        content: '',
        createdAt: Date.now(),
        steps: [],
        status: 'streaming',
      };

      setMessagesByCustomer((prev) => ({
        ...prev,
        [targetCustomer]: [...prev[targetCustomer], userMsg, assistantMsg],
      }));
      setStreamingByCustomer((prev) => ({...prev, [targetCustomer]: true}));
      setMetrics((prev) => ({...prev, requestCount: prev.requestCount + 1}));

      const startedAt = performance.now();

      try {
        await streamChat(apiUrl, targetCustomer, text, {
          onStep: (event) => {
            if (event.name) {
              setMetrics((prev) => ({
                ...prev,
                toolCallCount: prev.toolCallCount + 1,
              }));
            }
            setMessagesByCustomer((prev) => ({
              ...prev,
              [targetCustomer]: prev[targetCustomer].map((m) =>
                m.id === assistantMsgId
                  ? {
                      ...m,
                      steps: [
                        ...(m.steps ?? []),
                        {
                          id: makeId('step'),
                          step: event.step,
                          name: event.name,
                          timestamp: Date.now(),
                        },
                      ],
                    }
                  : m,
              ),
            }));
          },
          onFinal: (event) => {
            const elapsedMs = performance.now() - startedAt;
            setMetrics((prev) => ({
              ...prev,
              completedCount: prev.completedCount + 1,
              totalResponseTimeMs: prev.totalResponseTimeMs + elapsedMs,
            }));
            setMessagesByCustomer((prev) => ({
              ...prev,
              [targetCustomer]: prev[targetCustomer].map((m) =>
                m.id === assistantMsgId
                  ? {
                      ...m,
                      content: event.reply,
                      status: event.status,
                      threadId: event.thread_id,
                      durationMs: elapsedMs,
                    }
                  : m,
              ),
            }));
          },
        });
      } catch (err) {
        const message =
          err instanceof Error
            ? err.message
            : 'Unable to complete chat stream.';
        setMessagesByCustomer((prev) => ({
          ...prev,
          [targetCustomer]: prev[targetCustomer].map((m) =>
            m.id === assistantMsgId
              ? {
                  ...m,
                  status: 'error',
                  errorMessage: message,
                }
              : m,
          ),
        }));
      } finally {
        setStreamingByCustomer((prev) => ({...prev, [targetCustomer]: false}));
      }
    },
    [activeCustomer, apiUrl, streamingByCustomer],
  );

  const handleDecideTicket = useCallback(
    async (ticket: ApprovalTicket, approved: boolean) => {
      const trimmedKey = adminKey.trim();
      if (!apiUrl || !trimmedKey) return;

      setDecisionError(null);
      pendingDecisionIdsRef.current.add(ticket.id);

      // Optimistic removal
      setTickets((prev) => prev.filter((item) => item.id !== ticket.id));

      try {
        await submitApprovalDecision(apiUrl, trimmedKey, ticket.id, approved);
        setMetrics((prev) => ({
          ...prev,
          decisionsApproved: prev.decisionsApproved + (approved ? 1 : 0),
          decisionsRejected: prev.decisionsRejected + (approved ? 0 : 1),
        }));
        window.setTimeout(() => {
          pendingDecisionIdsRef.current.delete(ticket.id);
        }, 2500);
        void pollPendingThreadsNow();
      } catch (err) {
        pendingDecisionIdsRef.current.delete(ticket.id);
        // Rollback optimistic removal on error
        setTickets((prev) => {
          if (prev.some((item) => item.id === ticket.id)) return prev;
          return [...prev, ticket].sort((a, b) => a.id - b.id);
        });
        setDecisionError(
          err instanceof Error
            ? err.message
            : `Failed to ${approved ? 'approve' : 'reject'} ticket #${ticket.id}.`,
        );
      }
    },
    [adminKey, apiUrl, pollPendingThreadsNow],
  );

  const handleManualApiSubmit = (e: FormEvent) => {
    e.preventDefault();
    const cleaned = normalizeApiUrl(manualUrlDraft);
    if (!cleaned) return;
    setApiUrl(cleaned);
    setHealthCheckNonce((n) => n + 1);
  };

  return (
    <div
      id="top"
      className="desk-grid-bg flex min-h-screen flex-col bg-zinc-50 text-zinc-950 lg:h-screen lg:overflow-hidden dark:bg-[#07090D] dark:text-zinc-100"
    >
      <TopBar
        theme={theme}
        onToggleTheme={() =>
          setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'))
        }
        healthStatus={healthStatus}
        onRetryHealth={() => setHealthCheckNonce((n) => n + 1)}
      />

      {/* Cold-start wake-up / connection banners */}
      {healthStatus === 'waking' && (
        <div
          role="status"
          aria-live="polite"
          className="border-b border-amber-200 bg-amber-50/90 px-4 py-2.5 text-xs text-amber-950 sm:px-6 dark:border-amber-900/70 dark:bg-amber-950/40 dark:text-amber-200"
        >
          <div className="mx-auto flex max-w-[1600px] flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <Loader2
                className="h-4 w-4 shrink-0 animate-spin text-amber-600 dark:text-amber-400"
                aria-hidden="true"
              />
              <span>
                <strong className="font-semibold">Waking up the server…</strong>{' '}
                Free-tier backend instances can take up to 60 seconds to respond
                after inactivity.
              </span>
            </div>
            <div className="flex items-center gap-3">
              <span className="font-mono text-amber-800 tabular-nums dark:text-amber-300">
                {wakingSeconds}s elapsed
              </span>
              <button
                type="button"
                onClick={() => setHealthCheckNonce((n) => n + 1)}
                className="inline-flex h-7 items-center gap-1 rounded-md border border-amber-300 bg-white px-2.5 text-xs font-medium text-amber-900 hover:bg-amber-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-600 dark:border-amber-800 dark:bg-amber-900/50 dark:text-amber-100 dark:hover:bg-amber-900"
              >
                <RefreshCw className="h-3 w-3" aria-hidden="true" />
                <span>Check now</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {healthStatus === 'error' && (
        <div
          role="alert"
          className="border-b border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-900 sm:px-6 dark:border-rose-900/70 dark:bg-rose-950/40 dark:text-rose-200"
        >
          <div className="mx-auto flex max-w-[1600px] flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>
                <strong className="font-semibold">Backend unreachable:</strong>{' '}
                {healthError || 'Could not reach /health.'}
              </span>
            </div>
            <button
              type="button"
              onClick={() => setHealthCheckNonce((n) => n + 1)}
              className="inline-flex h-7 items-center gap-1 rounded-md border border-rose-300 bg-white px-2.5 text-xs font-medium text-rose-800 hover:bg-rose-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-600 dark:border-rose-800 dark:bg-rose-900/50 dark:text-rose-100 dark:hover:bg-rose-900"
            >
              <RefreshCw className="h-3 w-3" aria-hidden="true" />
              <span>Retry connection</span>
            </button>
          </div>
        </div>
      )}

      {healthStatus === 'unconfigured' && (
        <div
          role="status"
          className="border-b border-amber-200 bg-amber-50/90 px-4 py-2.5 text-xs text-amber-950 sm:px-6 dark:border-amber-900/70 dark:bg-amber-950/40 dark:text-amber-200"
        >
          <form
            onSubmit={handleManualApiSubmit}
            className="mx-auto flex max-w-[1600px] flex-wrap items-center justify-between gap-3"
          >
            <div className="flex items-center gap-2">
              <AlertCircle className="h-4 w-4 shrink-0 text-amber-600 dark:text-amber-400" aria-hidden="true" />
              <label htmlFor="api-url-fallback" className="font-medium">
                <code>NEXT_PUBLIC_API_URL</code> is not set. Enter your FastAPI
                base URL to connect:
              </label>
            </div>
            <div className="flex items-center gap-2">
              <input
                id="api-url-fallback"
                type="url"
                value={manualUrlDraft}
                onChange={(e) => setManualUrlDraft(e.target.value)}
                placeholder="https://your-opspilot-api.onrender.com"
                className="h-8 w-64 rounded-md border border-amber-300 bg-white px-2.5 font-mono text-xs text-slate-900 focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-600 sm:w-80 dark:border-amber-800 dark:bg-slate-900 dark:text-slate-100"
              />
              <button
                type="submit"
                className="h-8 rounded-md bg-zinc-950 px-3 text-xs font-semibold text-white hover:bg-zinc-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500 dark:bg-emerald-500 dark:text-zinc-950 dark:hover:bg-emerald-400"
              >
                Connect
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Split-Screen Ops Workspace */}
      <main className="mx-auto flex min-h-0 w-full max-w-[1600px] flex-1 flex-col p-4 sm:p-6">
        <div className="grid min-h-0 flex-1 grid-cols-1 gap-4 sm:gap-6 lg:grid-cols-2 lg:items-stretch">
          <CustomerChatPane
            activeCustomer={activeCustomer}
            onSelectCustomer={setActiveCustomer}
            messages={messagesByCustomer[activeCustomer]}
            awaitingCountsByCustomer={awaitingCountsByCustomer}
            isStreaming={streamingByCustomer[activeCustomer]}
            isConfigured={Boolean(apiUrl)}
            onSendMessage={handleSendMessage}
            onRetryMessage={handleSendMessage}
            onClearCustomerChat={() =>
              setMessagesByCustomer((prev) => ({
                ...prev,
                [activeCustomer]: [],
              }))
            }
          />

          <AdminConsolePane
            adminKey={adminKey}
            onAdminKeyChange={setAdminKey}
            tickets={tickets}
            isLoadingQueue={isLoadingQueue}
            queueError={queueError}
            decisionError={decisionError}
            onRetryQueue={() => setQueuePollNonce((n) => n + 1)}
            onDecideTicket={handleDecideTicket}
            metrics={metrics}
          />
        </div>
      </main>
    </div>
  );
}
