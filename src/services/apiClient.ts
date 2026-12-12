const RETRYABLE_STATUSES = new Set([408, 429, 500, 502, 503, 504]);

// In-memory JWT token only (never persisted to localStorage/sessionStorage)
let memoryToken: string | null = null;

export function setAuthToken(token: string | null): void {
  memoryToken = token;
}

export function getAuthToken(): string | null {
  return memoryToken;
}

export class ApiError extends Error {
  status: number;
  retryable: boolean;
  retryAfterSeconds?: number;
  errorType?: string;

  constructor(
    message: string,
    status: number,
    retryable = false,
    retryAfterSeconds?: number,
    errorType?: string,
  ) {
    super(message);
    this.status = status;
    this.retryable = retryable;
    this.retryAfterSeconds = retryAfterSeconds;
    this.errorType = errorType;
  }
}

function sanitizeClientErrorMessage(raw: string, status: number): string {
  const text = String(raw || '').trim();
  if (!text) {
    return `Request failed (${status})`;
  }
  const hasRawSdkLeak =
    /AIza[0-9A-Za-z_-]{10,}|generativelanguage\.googleapis\.com|RESOURCE_EXHAUSTED|QuotaFailure|quota_metric|google\.genai|Traceback \(most recent|^\s*\{.*"error"\s*:/is.test(
      text,
    );
  if (hasRawSdkLeak) {
    return status === 429
      ? 'Gemini AI quota or rate limit was reached. Deterministic extraction and fallback tools remain available.'
      : 'Gemini AI service is temporarily unavailable. Deterministic extraction and fallback tools remain available.';
  }
  return text;
}

const API_BASE_URL = String(import.meta.env.VITE_API_BASE_URL || '').trim().replace(/\/+$/, '');

export function apiUrl(path: string): string {
  if (/^https?:\/\//i.test(path)) {
    return path;
  }
  if (!API_BASE_URL) {
    return path;
  }
  return `${API_BASE_URL}${path.startsWith('/') ? path : `/${path}`}`;
}

export async function fetchWithRetry(
  url: string,
  options: RequestInit = {},
  maxRetries = 3,
  baseDelayMs = 600,
): Promise<Response> {
  const resolvedUrl = apiUrl(url);
  const headers = new Headers(options.headers || {});
  if (memoryToken && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${memoryToken}`);
  }

  const isAiRoute = resolvedUrl.includes('/api/ai/');
  let lastError: unknown;
  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    try {
      const response = await fetch(resolvedUrl, { ...options, headers });
      if (response.ok) {
        return response;
      }

      const retryAfterRaw = response.headers.get('Retry-After');
      const retryAfterSec = retryAfterRaw ? Math.max(1, Math.ceil(Number(retryAfterRaw) || 0)) || undefined : undefined;
      const errorType = response.headers.get('X-Gemini-Error-Type') || undefined;

      // Never multiply Gemini API 429 calls via browser auto-retries; surface Retry-After cooldown immediately
      const shouldRetry =
        RETRYABLE_STATUSES.has(response.status) &&
        !(isAiRoute && response.status === 429);

      if (shouldRetry && attempt < maxRetries) {
        const jitter = Math.random() * 300;
        await new Promise((r) => setTimeout(r, baseDelayMs * Math.pow(2, attempt) + jitter));
        continue;
      }

      let detail = `Request failed (${response.status})`;
      try {
        const errBody = await response.json();
        detail = errBody.detail || errBody.message || detail;
      } catch {
        // ignore JSON parse failure
      }
      throw new ApiError(
        sanitizeClientErrorMessage(detail, response.status),
        response.status,
        shouldRetry,
        retryAfterSec,
        errorType,
      );
    } catch (err) {
      if (err instanceof ApiError) {
        throw err;
      }
      lastError = err;
      if (attempt < maxRetries) {
        const jitter = Math.random() * 350;
        await new Promise((r) => setTimeout(r, baseDelayMs * Math.pow(2, attempt) + jitter));
        continue;
      }
      throw new ApiError(
        err instanceof Error ? err.message : 'Network connection failed',
        0,
        true,
      );
    }
  }
  throw new ApiError(String(lastError || 'Request failed'), 0, true);
}

export async function apiJson<T>(url: string, options: RequestInit = {}, maxRetries = 2): Promise<T> {
  const headers = new Headers(options.headers || {});
  if (!(options.body instanceof FormData) && !(options.body instanceof Blob) && !(options.body instanceof ArrayBuffer) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  const res = await fetchWithRetry(url, { ...options, headers }, maxRetries);
  return res.json() as Promise<T>;
}

export async function checkBackendHealth(): Promise<{ status: string; gemini_configured: boolean; database: string }> {
  const res = await fetch(apiUrl('/api/health'));
  if (!res.ok) {
    throw new Error('Backend unavailable');
  }
  return res.json();
}
