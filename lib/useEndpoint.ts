'use client';

/* Fetch one of our /api routes that answers { data, source }. Null url means
 * "not yet" (nothing is fetched). 204 means "nothing to show". When a refresh
 * fails, the last answer for that same url stays, with `error` set: say so, and
 * show `lastChecked`. An answer is never returned for a different url. */

import { useCallback, useEffect, useState } from 'react';
import type { EndpointSource } from './endpoints';

export interface EndpointState<T> {
  data: T | null;
  source: EndpointSource | null;
  via?: string;
  checkedAt?: string;
  /** When `data` was checked: the server's time, else when it reached this device. */
  lastChecked?: string;
  loading: boolean;
  /** The last try failed. Stays set while retrying if `data` is an older answer. */
  error: boolean;
  retry: () => void;
}

type Answer<T> = Omit<EndpointState<T>, 'retry'> & { url: string | null };

function blank<T>(url: string | null): Answer<T> {
  return { url, data: null, source: null, loading: Boolean(url), error: false };
}

export function useEndpoint<T>(url: string | null): EndpointState<T> {
  const [state, setState] = useState<Answer<T>>(() => blank(url));
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    if (!url) return;
    const controller = new AbortController();
    setState((s) => (s.url === url ? { ...s, loading: true, error: s.error && s.data != null } : blank(url)));
    fetch(url, { signal: controller.signal, cache: 'no-store' })
      .then(async (res) => {
        if (res.status === 204) return { data: null, source: null };
        if (!res.ok) throw new Error(String(res.status));
        return res.json();
      })
      .then((body: { data: T | null; source: EndpointSource | null; via?: string; checkedAt?: string }) =>
        setState({
          url,
          data: body.data,
          source: body.source,
          via: body.via,
          checkedAt: body.checkedAt,
          lastChecked: body.checkedAt ?? new Date().toISOString(),
          loading: false,
          error: false,
        }),
      )
      .catch((err) => {
        if ((err as Error).name === 'AbortError') return;
        setState((s) => ({ ...(s.url === url ? s : blank<T>(url)), loading: false, error: true }));
      });
    return () => controller.abort();
  }, [url, nonce]);

  const retry = useCallback(() => setNonce((n) => n + 1), []);
  // On the render where the url changes, state still holds the old url's answer.
  const { url: _, ...current } = state.url === url ? state : blank<T>(url);
  return { ...current, retry };
}
