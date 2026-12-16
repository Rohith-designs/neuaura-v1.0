import { useEffect, useRef, useState } from 'react';
import { useAuthStore } from '../stores/authStore';

export interface WsMessage {
  event: string;
  channel: string;
  timestamp?: string;
  data: any;
}

export function useWebSocketChannel(
  channel: string,
  onMessage?: (msg: WsMessage) => void,
  extraQuery = '',
  onReconnect?: () => void
) {
  const token = useAuthStore((s) => s.token);
  const [status, setStatus] = useState<'connecting' | 'connected' | 'disconnected'>('connecting');
  const handlerRef = useRef(onMessage);
  handlerRef.current = onMessage;
  const reconnectRef = useRef(onReconnect);
  reconnectRef.current = onReconnect;
  const hasConnectedOnce = useRef(false);
  const wsRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    let active = true;
    let retryMs = 1000;
    let timer: number | undefined;

    function connect() {
      if (!active) return;
      setStatus('connecting');
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      const qs = new URLSearchParams();
      if (token) qs.set('token', token);
      if (extraQuery) {
        const extra = new URLSearchParams(extraQuery);
        extra.forEach((v, k) => qs.set(k, v));
      }
      const url = `${proto}//${window.location.host}/ws/${channel}?${qs.toString()}`;
      const ws = new WebSocket(url);
      wsRef.current = ws;

      ws.onopen = () => {
        if (!active) return;
        retryMs = 1000;
        setStatus('connected');
        if (hasConnectedOnce.current) {
          reconnectRef.current?.();
        }
        hasConnectedOnce.current = true;
      };

      ws.onmessage = (evt) => {
        try {
          const parsed = JSON.parse(evt.data) as WsMessage;
          handlerRef.current?.(parsed);
        } catch {
          // ignore non-JSON
        }
      };

      ws.onclose = () => {
        if (!active) return;
        setStatus('disconnected');
        timer = window.setTimeout(() => {
          retryMs = Math.min(retryMs * 1.5, 10000);
          connect();
        }, retryMs);
      };

      ws.onerror = () => {
        ws.close();
      };
    }

    connect();
    return () => {
      active = false;
      if (timer) window.clearTimeout(timer);
      wsRef.current?.close();
    };
  }, [channel, token, extraQuery]);

  const sendJson = (payload: any) => {
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify(payload));
      return true;
    }
    return false;
  };

  return { status, sendJson };
}
