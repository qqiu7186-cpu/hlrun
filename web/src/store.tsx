import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';

export interface ToastItem {
  id: number;
  kind: 'success' | 'error' | 'info';
  title: string;
  body?: string;
}

interface StoreValue {
  sseConnected: boolean;
  jobsRevision: number;
  dataRevision: number;
  toasts: ToastItem[];
  notify: (kind: ToastItem['kind'], title: string, body?: string) => void;
}

const StoreContext = createContext<StoreValue>({
  sseConnected: false,
  jobsRevision: 0,
  dataRevision: 0,
  toasts: [],
  notify: () => undefined,
});

export function StoreProvider({ children }: { children: React.ReactNode }) {
  const [sseConnected, setSseConnected] = useState(false);
  const [jobsRevision, setJobsRevision] = useState(0);
  const [dataRevision, setDataRevision] = useState(0);
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const throttleTimer = useRef<number | null>(null);
  const dataTimer = useRef<number | null>(null);
  const toastId = useRef(1);

  const notify = useCallback((kind: ToastItem['kind'], title: string, body?: string) => {
    const id = toastId.current++;
    setToasts((prev) => [...prev.slice(-4), { id, kind, title, body }]);
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 6500);
  }, []);

  useEffect(() => {
    const bumpJobs = () => {
      if (throttleTimer.current !== null) return;
      throttleTimer.current = window.setTimeout(() => {
        throttleTimer.current = null;
        setJobsRevision((n) => n + 1);
      }, 250);
    };
    const bumpData = (fast = false) => {
      if (dataTimer.current !== null) return;
      dataTimer.current = window.setTimeout(() => {
        dataTimer.current = null;
        setDataRevision((n) => n + 1);
      }, fast ? 150 : 900);
    };

    const es = new EventSource('/api/events');
    es.onopen = () => {
      setSseConnected(true);
      bumpJobs();
      bumpData(true);
    };
    es.onerror = () => setSseConnected(false);
    es.onmessage = (e) => {
      try {
        const msg = JSON.parse(e.data);
        if (msg.type === 'job_event') {
          bumpJobs();
          bumpData(false);
        } else if (msg.type === 'job_status') {
          // Low-frequency lifecycle transitions must refresh immediately (no timer,
          // immune to browser background-timer throttling).
          setJobsRevision((n) => n + 1);
          setDataRevision((n) => n + 1);
          {
            const st = msg.job_status;
            if (st === 'succeeded' || st === 'failed' || st === 'cancelled') {
              const info = msg.status_data || {};
              const title =
                st === 'succeeded'
                  ? `任务完成${info.champion_version ? ` · ${info.champion_version}` : ''}`
                  : st === 'failed'
                    ? '后台任务失败'
                    : '后台任务已取消';
              notify(st === 'succeeded' ? 'success' : st === 'failed' ? 'error' : 'info', title, info.message || info.experiment_id || msg.experiment_id || undefined);
            }
          }
        }
      } catch {
        // ignore malformed event
      }
    };
    return () => {
      es.close();
      if (throttleTimer.current !== null) clearTimeout(throttleTimer.current);
      if (dataTimer.current !== null) clearTimeout(dataTimer.current);
    };
  }, [notify]);

  return (
    <StoreContext.Provider value={{ sseConnected, jobsRevision, dataRevision, toasts, notify }}>
      {children}
      <div className="toast-stack">
        {toasts.map((t) => (
          <div key={t.id} className={`toast toast-${t.kind}`}>
            <div className="toast-title">{t.title}</div>
            {t.body && <div className="toast-body">{t.body}</div>}
          </div>
        ))}
      </div>
    </StoreContext.Provider>
  );
}

export function useStore() {
  return useContext(StoreContext);
}
