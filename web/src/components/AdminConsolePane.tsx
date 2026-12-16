import {
  AlertCircle,
  Check,
  ChevronDown,
  Download,
  Eye,
  EyeOff,
  KeyRound,
  RefreshCw,
  ShieldCheck,
  X,
} from 'lucide-react';
import {useEffect, useRef, useState} from 'react';
import {formatDuration, formatINR} from '../lib/api';
import type {ApprovalTicket, SessionMetrics} from '../types';

interface AdminConsolePaneProps {
  adminKey: string;
  onAdminKeyChange: (nextKey: string) => void;
  tickets: ApprovalTicket[];
  isLoadingQueue: boolean;
  queueError: string | null;
  decisionError: string | null;
  onRetryQueue: () => void;
  onDecideTicket: (ticket: ApprovalTicket, approved: boolean) => void;
  metrics: SessionMetrics;
}

function escapeCsvCell(value: string | number | null): string {
  if (value === null) return '';
  const str = String(value);
  const safe = /^[=+\-@\t\r]/.test(str) ? `'${str}` : str;
  if (/[",\n\r]/.test(safe)) {
    return `"${safe.replace(/"/g, '""')}"`;
  }
  return safe;
}

function triggerFileDownload(
  content: string,
  mimeType: string,
  filename: string,
) {
  const blob = new Blob([content], {type: mimeType});
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  URL.revokeObjectURL(url);
}

export function AdminConsolePane({
  adminKey,
  onAdminKeyChange,
  tickets,
  isLoadingQueue,
  queueError,
  decisionError,
  onRetryQueue,
  onDecideTicket,
  metrics,
}: AdminConsolePaneProps) {
  const [showKey, setShowKey] = useState(false);
  const [exportMenuOpen, setExportMenuOpen] = useState(false);
  const [recentExport, setRecentExport] = useState<'json' | 'csv' | null>(null);
  const exportContainerRef = useRef<HTMLDivElement | null>(null);

  const avgResponseMs =
    metrics.completedCount > 0
      ? Math.round(metrics.totalResponseTimeMs / metrics.completedCount)
      : null;

  const avgResponseDisplay =
    avgResponseMs !== null ? formatDuration(avgResponseMs) : '—';

  const totalDecisions = metrics.decisionsApproved + metrics.decisionsRejected;
  const hasAdminKey = adminKey.trim().length > 0;

  useEffect(() => {
    if (!exportMenuOpen) return;

    const handlePointerDown = (event: MouseEvent) => {
      if (
        exportContainerRef.current &&
        !exportContainerRef.current.contains(event.target as Node)
      ) {
        setExportMenuOpen(false);
      }
    };

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setExportMenuOpen(false);
      }
    };

    document.addEventListener('mousedown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [exportMenuOpen]);

  useEffect(() => {
    if (!recentExport) return;
    const timer = window.setTimeout(() => setRecentExport(null), 2000);
    return () => window.clearTimeout(timer);
  }, [recentExport]);

  const handleExport = (format: 'json' | 'csv') => {
    const exportedAt = new Date();
    const stamp = exportedAt.toISOString().replace(/[:.]/g, '-').slice(0, 19);
    const report = {
      exported_at: exportedAt.toISOString(),
      requests: metrics.requestCount,
      completed_requests: metrics.completedCount,
      avg_response_ms: avgResponseMs,
      avg_response_formatted: avgResponseDisplay,
      tool_calls: metrics.toolCallCount,
      decisions_total: totalDecisions,
      decisions_approved: metrics.decisionsApproved,
      decisions_rejected: metrics.decisionsRejected,
    };

    if (format === 'json') {
      triggerFileDownload(
        `${JSON.stringify(report, null, 2)}\n`,
        'application/json;charset=utf-8',
        `opspilot-session-metrics-${stamp}.json`,
      );
    } else {
      const headers = Object.keys(report);
      const values = Object.values(report).map((val) => escapeCsvCell(val));
      const csvContent = `${headers.join(',')}\n${values.join(',')}\n`;
      triggerFileDownload(
        csvContent,
        'text/csv;charset=utf-8',
        `opspilot-session-metrics-${stamp}.csv`,
      );
    }

    setRecentExport(format);
    setExportMenuOpen(false);
  };

  return (
    <section
      id="admin-pane"
      aria-labelledby="admin-pane-heading"
      className="flex min-h-[520px] flex-col rounded-xl border border-zinc-200/90 bg-white lg:h-full lg:min-h-0 dark:border-zinc-800/90 dark:bg-[#0D1117]"
    >
      {/* Pane Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-zinc-200/90 px-4 py-3.5 sm:px-5 dark:border-zinc-800/90">
        <div>
          <h2
            id="admin-pane-heading"
            className="font-display text-base font-semibold tracking-tight text-zinc-950 dark:text-zinc-50"
          >
            Approval Desk
          </h2>
          <p className="text-xs text-zinc-500 dark:text-zinc-400">
            Human-in-the-loop sign-off &amp; session monitor
          </p>
        </div>

        <div className="font-mono text-xs font-medium text-zinc-500 tabular-nums dark:text-zinc-400">
          {hasAdminKey ? (
            <span>
              <span className="text-zinc-900 dark:text-zinc-100">
                {tickets.length}
              </span>{' '}
              pending <span aria-hidden="true">·</span> 2s poll
            </span>
          ) : (
            <span>Key required</span>
          )}
        </div>
      </div>

      {/* Session Monitor */}
      <div
        id="session-monitor"
        aria-labelledby="session-monitor-heading"
        className="border-b border-zinc-200/90 bg-zinc-50/70 px-4 py-3.5 sm:px-5 dark:border-zinc-800/90 dark:bg-[#090C11]"
      >
        <div className="mb-2.5 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <h3
              id="session-monitor-heading"
              className="text-xs font-semibold text-zinc-700 dark:text-zinc-200"
            >
              Session Monitor
            </h3>
            <span className="hidden text-[11px] text-zinc-500 sm:inline dark:text-zinc-500">
              · Client-side telemetry
            </span>
          </div>

          <div ref={exportContainerRef} className="relative">
            <button
              type="button"
              onClick={() => setExportMenuOpen((prev) => !prev)}
              aria-haspopup="menu"
              aria-expanded={exportMenuOpen}
              className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-lg border border-zinc-200 bg-white px-2.5 text-xs font-medium whitespace-nowrap text-zinc-700 transition-colors hover:border-zinc-300 hover:bg-zinc-50 hover:text-zinc-950 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500 dark:border-zinc-800 dark:bg-[#0D1117] dark:text-zinc-200 dark:hover:border-zinc-700 dark:hover:bg-zinc-800 dark:hover:text-white"
            >
              {recentExport ? (
                <>
                  <Check
                    className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400"
                    aria-hidden="true"
                  />
                  <span className="text-emerald-700 dark:text-emerald-300">
                    Exported {recentExport.toUpperCase()}
                  </span>
                </>
              ) : (
                <>
                  <Download className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Export</span>
                  <ChevronDown
                    className={`h-3 w-3 text-zinc-400 transition-transform ${
                      exportMenuOpen ? 'rotate-180' : ''
                    }`}
                    aria-hidden="true"
                  />
                </>
              )}
            </button>

            {exportMenuOpen && (
              <div
                role="menu"
                aria-label="Export session metrics format"
                className="absolute right-0 z-20 mt-1.5 w-44 rounded-lg border border-zinc-200 bg-white p-1 shadow-lg dark:border-zinc-800 dark:bg-[#0D1117]"
              >
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => handleExport('json')}
                  className="flex w-full items-center justify-between rounded-md px-2.5 py-2 text-left text-xs font-medium text-zinc-700 transition-colors hover:bg-zinc-100 hover:text-zinc-950 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500 dark:text-zinc-200 dark:hover:bg-zinc-800 dark:hover:text-white"
                >
                  <span>JSON report</span>
                  <span className="font-mono text-[11px] text-zinc-400">
                    .json
                  </span>
                </button>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => handleExport('csv')}
                  className="flex w-full items-center justify-between rounded-md px-2.5 py-2 text-left text-xs font-medium text-zinc-700 transition-colors hover:bg-zinc-100 hover:text-zinc-950 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500 dark:text-zinc-200 dark:hover:bg-zinc-800 dark:hover:text-white"
                >
                  <span>CSV report</span>
                  <span className="font-mono text-[11px] text-zinc-400">
                    .csv
                  </span>
                </button>
              </div>
            )}
          </div>
        </div>

        <dl className="grid grid-cols-2 divide-y divide-zinc-200 overflow-hidden rounded-lg border border-zinc-200 bg-white sm:grid-cols-4 sm:divide-x sm:divide-y-0 dark:divide-zinc-800 dark:border-zinc-800 dark:bg-[#0D1117]">
          <div className="px-3.5 py-2.5">
            <dt className="text-[11px] font-medium text-zinc-500 dark:text-zinc-400">
              Requests
            </dt>
            <dd className="mt-1 font-display text-xl font-bold tracking-tight text-zinc-950 tabular-nums dark:text-zinc-50">
              {metrics.requestCount}
            </dd>
          </div>

          <div className="px-3.5 py-2.5">
            <dt className="text-[11px] font-medium text-zinc-500 dark:text-zinc-400">
              Avg Response
            </dt>
            <dd className="mt-1 font-display text-xl font-bold tracking-tight text-zinc-950 tabular-nums dark:text-zinc-50">
              {avgResponseDisplay}
            </dd>
          </div>

          <div className="px-3.5 py-2.5">
            <dt className="text-[11px] font-medium text-zinc-500 dark:text-zinc-400">
              Tool Calls
            </dt>
            <dd className="mt-1 font-display text-xl font-bold tracking-tight text-emerald-700 tabular-nums dark:text-emerald-400">
              {metrics.toolCallCount}
            </dd>
          </div>

          <div className="px-3.5 py-2.5">
            <dt className="text-[11px] font-medium text-zinc-500 dark:text-zinc-400">
              Decisions
            </dt>
            <dd className="mt-1 font-display text-xl font-bold tracking-tight text-zinc-950 tabular-nums dark:text-zinc-50">
              {totalDecisions}
            </dd>
            {totalDecisions > 0 && (
              <p className="mt-0.5 font-mono text-[10px] text-zinc-500 tabular-nums dark:text-zinc-400">
                {metrics.decisionsApproved} ok · {metrics.decisionsRejected} rej
              </p>
            )}
          </div>
        </dl>
      </div>

      {/* Admin Key Input (In-Memory Only) */}
      <div className="border-b border-zinc-200/90 px-4 py-3.5 sm:px-5 dark:border-zinc-800/90">
        <div className="flex flex-col gap-1.5 sm:flex-row sm:items-center sm:justify-between">
          <label
            htmlFor="admin-key-input"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-zinc-700 dark:text-zinc-200"
          >
            <KeyRound className="h-3.5 w-3.5 text-zinc-400 dark:text-zinc-500" aria-hidden="true" />
            <span>Admin Key</span>
          </label>
          <span className="text-[11px] text-zinc-500 dark:text-zinc-500">
            In-memory only · X-Admin-Key
          </span>
        </div>

        <div className="mt-2 flex items-center gap-2">
          <div className="relative flex-1">
            <input
              id="admin-key-input"
              type={showKey ? 'text' : 'password'}
              value={adminKey}
              onChange={(e) => onAdminKeyChange(e.target.value)}
              autoComplete="off"
              spellCheck={false}
              placeholder="Enter admin key to unlock approval queue"
              className="h-10 w-full rounded-lg border border-zinc-200 bg-zinc-50 pr-10 pl-3 font-mono text-xs text-zinc-950 placeholder:font-sans placeholder:text-zinc-400 focus:border-emerald-500 focus:bg-white focus:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500 dark:border-zinc-800 dark:bg-[#07090D] dark:text-zinc-100 dark:placeholder:text-zinc-500 dark:focus:border-emerald-500 dark:focus:bg-[#090C11]"
            />
            <button
              type="button"
              onClick={() => setShowKey((prev) => !prev)}
              aria-label={showKey ? 'Hide admin key' : 'Show admin key'}
              className="absolute inset-y-0 right-1 my-auto inline-flex h-8 w-8 items-center justify-center rounded-md text-zinc-500 hover:bg-zinc-200/70 hover:text-zinc-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500 dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
            >
              {showKey ? (
                <EyeOff className="h-3.5 w-3.5" aria-hidden="true" />
              ) : (
                <Eye className="h-3.5 w-3.5" aria-hidden="true" />
              )}
            </button>
          </div>
        </div>
      </div>

      {/* Live Approval Queue */}
      <div className="flex-1 overflow-y-auto px-4 py-4 sm:px-5">
        {decisionError && (
          <div
            role="alert"
            className="mb-3 flex items-center gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-800 dark:text-rose-200"
          >
            <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{decisionError}</span>
          </div>
        )}

        {!hasAdminKey ? (
          <div className="flex h-full min-h-[200px] flex-col items-center justify-center rounded-lg border border-dashed border-zinc-200 bg-zinc-50/50 px-6 py-10 text-center dark:border-zinc-800 dark:bg-[#090C11]/60">
            <KeyRound
              className="mb-2.5 h-6 w-6 text-zinc-400 dark:text-zinc-500"
              aria-hidden="true"
            />
            <p className="font-display text-sm font-semibold text-zinc-800 dark:text-zinc-200">
              Approval queue locked
            </p>
            <p className="mt-1 max-w-xs text-xs leading-relaxed text-zinc-500 dark:text-zinc-400">
              Enter your admin key above to stream pending refund tickets. Keys
              never touch disk or storage.
            </p>
          </div>
        ) : queueError ? (
          <div
            role="alert"
            className="flex flex-col items-start gap-3 rounded-lg border border-rose-500/30 bg-rose-500/10 p-4 text-xs text-rose-900 dark:text-rose-200"
          >
            <div className="flex items-start gap-2">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <div>
                <p className="font-semibold">Unable to load approval queue</p>
                <p className="mt-0.5 text-rose-700 dark:text-rose-300">
                  {queueError}
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={onRetryQueue}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-rose-500/40 bg-white px-3 text-xs font-medium text-rose-800 transition-colors hover:bg-rose-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-500 dark:bg-zinc-900 dark:text-rose-100 dark:hover:bg-rose-950/50"
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Retry</span>
            </button>
          </div>
        ) : isLoadingQueue && tickets.length === 0 ? (
          <div className="space-y-3" aria-label="Loading approval queue">
            {[1, 2].map((skeleton) => (
              <div
                key={skeleton}
                className="animate-pulse rounded-xl border border-zinc-200 bg-zinc-50/70 p-4 dark:border-zinc-800 dark:bg-[#090C11]"
              >
                <div className="flex items-start justify-between gap-4">
                  <div className="h-4 w-28 rounded bg-zinc-200 dark:bg-zinc-800" />
                  <div className="h-8 w-28 rounded bg-zinc-200 dark:bg-zinc-800" />
                </div>
                <div className="mt-3 h-4 w-3/4 rounded bg-zinc-200 dark:bg-zinc-800" />
                <div className="mt-4 flex justify-end gap-2">
                  <div className="h-10 w-24 rounded-lg bg-zinc-200 dark:bg-zinc-800" />
                  <div className="h-10 w-24 rounded-lg bg-zinc-200 dark:bg-zinc-800" />
                </div>
              </div>
            ))}
          </div>
        ) : tickets.length === 0 ? (
          <div className="flex h-full min-h-[200px] flex-col items-center justify-center rounded-lg border border-dashed border-zinc-200 bg-zinc-50/50 px-6 py-10 text-center dark:border-zinc-800 dark:bg-[#090C11]/60">
            <ShieldCheck
              className="mb-2.5 h-6 w-6 text-emerald-600 dark:text-emerald-400"
              aria-hidden="true"
            />
            <p className="font-display text-sm font-semibold text-zinc-800 dark:text-zinc-200">
              Queue clear
            </p>
            <p className="mt-1 max-w-xs text-xs leading-relaxed text-zinc-500 dark:text-zinc-400">
              No refunds awaiting human sign-off. Escalated tickets appear here
              automatically.
            </p>
          </div>
        ) : (
          <ul className="space-y-3" aria-label="Pending approval tickets">
            {tickets.map((ticket) => (
              <li
                key={ticket.id}
                className="rounded-xl border border-zinc-200 bg-white p-4 transition-colors dark:border-zinc-800 dark:bg-[#090C11]"
              >
                <div className="flex flex-wrap items-baseline justify-between gap-3">
                  <div className="flex items-center gap-2 text-xs text-zinc-500 dark:text-zinc-400">
                    <span className="font-mono text-sm font-semibold text-zinc-950 dark:text-zinc-100">
                      {ticket.order_id}
                    </span>
                    <span aria-hidden="true">·</span>
                    <span className="font-mono tabular-nums">
                      #{ticket.id}
                    </span>
                  </div>

                  <div className="font-display text-3xl font-bold tracking-tight text-zinc-950 tabular-nums dark:text-zinc-50">
                    {formatINR(ticket.amount)}
                  </div>
                </div>

                <p className="mt-2.5 text-sm leading-relaxed text-zinc-700 dark:text-zinc-300">
                  {ticket.reason}
                </p>

                <div className="mt-4 flex items-center justify-end gap-2.5 border-t border-zinc-100 pt-3 dark:border-zinc-800/80">
                  <button
                    type="button"
                    onClick={() => onDecideTicket(ticket, false)}
                    className="inline-flex h-10 shrink-0 items-center justify-center gap-1.5 rounded-lg border border-rose-500/30 bg-white px-4 text-xs font-semibold whitespace-nowrap text-rose-700 transition-colors hover:border-rose-500/50 hover:bg-rose-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-500 dark:bg-transparent dark:text-rose-400 dark:hover:bg-rose-500/10"
                  >
                    <X className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Reject</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => onDecideTicket(ticket, true)}
                    className="inline-flex h-10 shrink-0 items-center justify-center gap-1.5 rounded-lg bg-emerald-600 px-4 text-xs font-semibold whitespace-nowrap text-white transition-colors hover:bg-emerald-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500 focus-visible:ring-offset-2 dark:bg-emerald-500 dark:text-zinc-950 dark:hover:bg-emerald-400 dark:focus-visible:ring-offset-[#090C11]"
                  >
                    <Check className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Approve</span>
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
