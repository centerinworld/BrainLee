import { useEffect, useRef } from 'react';

const RETURN_JITTER_MS = 150;

/**
 * Run a refresh immediately while enabled, then only poll while the page is visible.
 * A visibility return gets one slightly jittered refresh before polling resumes.
 */
export default function usePageVisiblePolling(callback, intervalMs, enabled = true) {
  const callbackRef = useRef(callback);
  callbackRef.current = callback;

  useEffect(() => {
    if (!enabled) return undefined;

    let intervalId = null;
    let returnRefreshId = null;
    const refresh = () => callbackRef.current?.();
    const start = () => {
      if (intervalId || intervalMs == null || document.visibilityState !== 'visible') return;
      intervalId = window.setInterval(refresh, intervalMs);
    };
    const stop = () => {
      if (intervalId) window.clearInterval(intervalId);
      intervalId = null;
    };
    const onVisibilityChange = () => {
      if (document.visibilityState !== 'visible') {
        if (returnRefreshId) window.clearTimeout(returnRefreshId);
        returnRefreshId = null;
        stop();
        return;
      }
      if (returnRefreshId) window.clearTimeout(returnRefreshId);
      returnRefreshId = window.setTimeout(() => {
        returnRefreshId = null;
        refresh();
        start();
      }, Math.floor(Math.random() * RETURN_JITTER_MS));
    };

    if (document.visibilityState === 'visible') refresh();
    start();
    document.addEventListener('visibilitychange', onVisibilityChange);
    return () => {
      stop();
      if (returnRefreshId) window.clearTimeout(returnRefreshId);
      document.removeEventListener('visibilitychange', onVisibilityChange);
    };
  }, [enabled, intervalMs]);
}
