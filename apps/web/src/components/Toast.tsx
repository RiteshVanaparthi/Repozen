import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, Info, X, XCircle } from "lucide-react";
import { cn } from "../lib/utils";
import { ToastContext, type ToastInput, type ToastTone } from "./toast-context";

interface ToastEntry extends Required<Pick<ToastInput, "title" | "tone">> {
  id: number;
  description?: string;
}

const TONE_STYLES: Record<ToastTone, { border: string; icon: React.ReactNode }> = {
  info: {
    border: "border-[var(--accent-border)]",
    icon: <Info className="h-4 w-4 shrink-0 text-[var(--accent-text)]" aria-hidden="true" />,
  },
  success: {
    border: "border-[var(--success-border)]",
    icon: <CheckCircle2 className="h-4 w-4 shrink-0 text-[var(--success-text)]" aria-hidden="true" />,
  },
  warning: {
    border: "border-[var(--warning-border)]",
    icon: <AlertTriangle className="h-4 w-4 shrink-0 text-[var(--warning-text)]" aria-hidden="true" />,
  },
  error: {
    border: "border-[var(--danger-border)]",
    icon: <XCircle className="h-4 w-4 shrink-0 text-[var(--danger-text)]" aria-hidden="true" />,
  },
};

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = useState<ToastEntry[]>([]);
  const nextIdRef = useRef(1);
  const timersRef = useRef<Map<number, number>>(new Map());

  const dismiss = useCallback((id: number) => {
    const timer = timersRef.current.get(id);
    if (timer !== undefined) {
      window.clearTimeout(timer);
      timersRef.current.delete(id);
    }
    setToasts((prev) => prev.filter((item) => item.id !== id));
  }, []);

  useEffect(() => {
    const timers = timersRef.current;
    return () => {
      timers.forEach((timer) => window.clearTimeout(timer));
      timers.clear();
    };
  }, []);

  const push = useCallback(
    ({ title, description, tone = "info", durationMs = 4200 }: ToastInput) => {
      const id = nextIdRef.current++;
      setToasts((prev) => {
        const next = [...prev.slice(-3), { id, title, description, tone }];
        const keptIds = new Set(next.map((item) => item.id));
        timersRef.current.forEach((timer, timerId) => {
          if (!keptIds.has(timerId)) {
            window.clearTimeout(timer);
            timersRef.current.delete(timerId);
          }
        });
        return next;
      });
      const timer = window.setTimeout(() => dismiss(id), durationMs);
      timersRef.current.set(id, timer);
    },
    [dismiss],
  );

  const value = useMemo(
    () => ({
      push,
      success: (title: string, description?: string) => push({ title, description, tone: "success" }),
      error: (title: string, description?: string) =>
        push({ title, description, tone: "error", durationMs: 6000 }),
      info: (title: string, description?: string) => push({ title, description, tone: "info" }),
    }),
    [push],
  );

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div
        aria-live="polite"
        aria-atomic="false"
        className="pointer-events-none fixed right-4 bottom-4 z-[80] flex w-[min(22rem,calc(100vw-2rem))] flex-col gap-2"
      >
        {toasts.map((toast) => {
          const style = TONE_STYLES[toast.tone];
          return (
            <div
              key={toast.id}
              role={toast.tone === "error" ? "alert" : "status"}
              className={cn(
                "rz-scale-in rz-glass-elevated pointer-events-auto flex items-start gap-2.5 rounded-[12px] border px-3.5 py-3",
                style.border,
              )}
            >
              <div className="mt-0.5">{style.icon}</div>
              <div className="min-w-0 flex-1">
                <p className="text-xs font-semibold text-[var(--text-primary)]">{toast.title}</p>
                {toast.description && (
                  <p className="mt-0.5 text-[11px] leading-relaxed text-[var(--text-muted)]">
                    {toast.description}
                  </p>
                )}
              </div>
              <button
                type="button"
                onClick={() => dismiss(toast.id)}
                aria-label="Dismiss notification"
                className="rounded p-0.5 text-[var(--text-muted)] transition-colors hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}
