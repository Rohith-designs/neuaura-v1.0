export { formatINR, SUPPORTED_LANGUAGES, type ConsentStatus, type ConversationIntent } from '../../shared/api-contracts';

const DEFAULT_API_BASE = 'http://10.0.2.2:8000'; // Android emulator host loopback

export async function mobileFetch<T = any>(
  path: string,
  token: string | null,
  options: RequestInit = {},
  baseUrl = DEFAULT_API_BASE
): Promise<T> {
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(options.headers as Record<string, string> | undefined),
  };
  if (token) headers.Authorization = `Bearer ${token}`;

  const res = await fetch(`${baseUrl}${path}`, { ...options, headers });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `HTTP ${res.status}`);
  }
  return (await res.json()) as T;
}
