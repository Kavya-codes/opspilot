import {Moon, RefreshCw, Sun} from 'lucide-react';
import type {ServerHealthStatus} from '../types';

interface TopBarProps {
  theme: 'light' | 'dark';
  onToggleTheme: () => void;
  healthStatus: ServerHealthStatus;
  onRetryHealth: () => void;
}

export function TopBar({
  theme,
  onToggleTheme,
  healthStatus,
  onRetryHealth,
}: TopBarProps) {
  const statusLabel =
    healthStatus === 'ready'
      ? 'API connected'
      : healthStatus === 'waking'
        ? 'Waking server'
        : healthStatus === 'checking'
          ? 'Connecting'
          : healthStatus === 'unconfigured'
            ? 'API URL unset'
            : 'API unreachable';

  const statusTone =
    healthStatus === 'ready'
      ? 'text-emerald-700 dark:text-emerald-400'
      : healthStatus === 'waking' || healthStatus === 'checking'
        ? 'text-amber-700 dark:text-amber-400'
        : 'text-rose-700 dark:text-rose-400';

  return (
    <header className="border-b border-zinc-200/90 bg-white/95 backdrop-blur-sm dark:border-zinc-800/90 dark:bg-[#0B0E14]/95">
      <div className="mx-auto flex h-14 max-w-[1600px] items-center justify-between gap-8 px-4 sm:px-6">
        <a
          href="#top"
          className="font-display shrink-0 text-lg font-bold tracking-tight whitespace-nowrap text-zinc-950 focus-visible:rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500 dark:text-zinc-50"
        >
          OpsPilot
        </a>

        <nav
          aria-label="Workspace sections"
          className="hidden items-center gap-6 text-sm font-medium text-zinc-600 md:flex dark:text-zinc-400"
        >
          <a
            href="#customer-pane"
            className="shrink-0 whitespace-nowrap transition-colors hover:text-zinc-950 focus-visible:rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500 dark:hover:text-zinc-100"
          >
            Customer Desk
          </a>
          <a
            href="#admin-pane"
            className="shrink-0 whitespace-nowrap transition-colors hover:text-zinc-950 focus-visible:rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500 dark:hover:text-zinc-100"
          >
            Approval Desk
          </a>
          <a
            href="#session-monitor"
            className="shrink-0 whitespace-nowrap transition-colors hover:text-zinc-950 focus-visible:rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500 dark:hover:text-zinc-100"
          >
            Session Metrics
          </a>
          <span className="text-zinc-300 dark:text-zinc-700" aria-hidden="true">
            ·
          </span>
          <button
            type="button"
            onClick={onRetryHealth}
            className={`shrink-0 whitespace-nowrap font-mono text-xs font-medium transition-opacity hover:opacity-80 focus-visible:rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500 ${statusTone}`}
            title="Check backend health"
          >
            {statusLabel}
          </button>
        </nav>

        <div className="flex shrink-0 items-center gap-2">
          <button
            type="button"
            onClick={onRetryHealth}
            aria-label="Refresh server health"
            className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-zinc-200 bg-white text-zinc-600 transition-colors hover:bg-zinc-50 hover:text-zinc-950 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500 md:hidden dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300 dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
          >
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
          </button>
          <button
            type="button"
            onClick={onToggleTheme}
            aria-label={
              theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'
            }
            className="inline-flex h-9 shrink-0 items-center gap-2 rounded-lg border border-zinc-200 bg-white px-3 text-xs font-medium whitespace-nowrap text-zinc-700 transition-colors hover:border-zinc-300 hover:bg-zinc-50 hover:text-zinc-950 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-200 dark:hover:border-zinc-700 dark:hover:bg-zinc-800 dark:hover:text-white"
          >
            {theme === 'dark' ? (
              <>
                <Sun className="h-3.5 w-3.5 text-amber-400" aria-hidden="true" />
                <span>Light</span>
              </>
            ) : (
              <>
                <Moon className="h-3.5 w-3.5 text-zinc-600" aria-hidden="true" />
                <span>Dark</span>
              </>
            )}
          </button>
        </div>
      </div>
    </header>
  );
}
