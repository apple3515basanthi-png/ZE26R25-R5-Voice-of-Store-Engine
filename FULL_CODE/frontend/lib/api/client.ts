import type { ApiErrorEnvelope, ApiValidationDetail } from './types'

/**
 * Authoritative FastAPI backend configuration.
 * - NEXT_PUBLIC_API_BASE_URL: e.g. http://localhost:8000 (NO /api/v1 suffix).
 *   Use the same hostname as the frontend so SameSite=Lax cookies remain same-site.
 * - NEXT_PUBLIC_USE_MOCK_DATA: "true" (default) serves the local mock layer in lib/mock.
 */
export const apiConfig = {
  baseUrl: (process.env.NEXT_PUBLIC_API_BASE_URL ?? 'http://localhost:8000').replace(/\/$/, ''),
  useMock: (process.env.NEXT_PUBLIC_USE_MOCK_DATA ?? 'true') !== 'false',
  timeoutMs: 30_000,
}

export class ApiError extends Error {
  status: number
  code?: string
  requestId?: string
  details?: ApiErrorEnvelope['error']['details']

  constructor(
    message: string,
    status: number,
    options: { code?: string; requestId?: string; details?: ApiErrorEnvelope['error']['details'] } = {},
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = options.code
    this.requestId = options.requestId
    this.details = options.details
  }

  get isUnauthorized() {
    return this.status === 401
  }

  get isForbidden() {
    return this.status === 403
  }

  get isRateLimited() {
    return this.status === 429
  }

  get isConflict() {
    return this.status === 409
  }

  get isPayloadTooLarge() {
    return this.status === 413
  }

  get isUnavailable() {
    return this.status === 503
  }
}

/* ------------------------------ In-memory CSRF & 401 hook ------------------------------ */

/**
 * The session cookie is HttpOnly and never exposed to JavaScript.
 * The session-bound CSRF token is kept strictly in memory (never localStorage/sessionStorage)
 * and re-hydrated after page reload via GET /v1/auth/me.
 */
let csrfToken: string | null = null
let unauthorizedHandler: ((error: ApiError) => void) | null = null

export function setCsrfToken(token: string | null) {
  csrfToken = token && token.trim().length > 0 ? token : null
}

export function getCsrfToken(): string | null {
  return csrfToken
}

export function clearCsrfToken() {
  csrfToken = null
}

export function setUnauthorizedHandler(handler: ((error: ApiError) => void) | null) {
  unauthorizedHandler = handler
}

/* ------------------------------ URL & Error helpers ------------------------------ */

type QueryValue = string | number | boolean | null | undefined

function buildUrl(path: string, query?: Record<string, QueryValue>) {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`
  const url = new URL(`${apiConfig.baseUrl}${normalizedPath}`)
  if (query) {
    for (const [key, value] of Object.entries(query)) {
      if (value === undefined || value === null || value === '' || value === 'all') continue
      url.searchParams.set(key, String(value))
    }
  }
  return url.toString()
}

export function resolveBackendUrl(pathOrUrl: string): string {
  if (/^https?:\/\//i.test(pathOrUrl)) return pathOrUrl
  return `${apiConfig.baseUrl}${pathOrUrl.startsWith('/') ? pathOrUrl : `/${pathOrUrl}`}`
}

function formatValidationDetails(details: ApiValidationDetail[]): string | null {
  const messages = details
    .map((item) => {
      if (!item || typeof item.msg !== 'string') return null
      const field = Array.isArray(item.loc)
        ? item.loc.filter((part) => part !== 'body').join('.')
        : ''
      return field ? `${field}: ${item.msg}` : item.msg
    })
    .filter((value): value is string => Boolean(value))
  return messages.length > 0 ? messages.join('; ') : null
}

function parseErrorPayload(
  payload: unknown,
  status: number,
  headerRequestId: string | null,
): ApiError {
  if (payload && typeof payload === 'object') {
    const asEnvelope = payload as Partial<ApiErrorEnvelope>
    if (asEnvelope.error && typeof asEnvelope.error === 'object') {
      const { code, message, details, request_id } = asEnvelope.error
      const detailSummary = Array.isArray(details) ? formatValidationDetails(details) : null
      const finalMessage =
        detailSummary && (!message || message === 'Request validation failed')
          ? `${message ?? 'Request validation failed'}: ${detailSummary}`
          : message || detailSummary || `Request failed with status ${status}`
      return new ApiError(finalMessage, status, {
        code,
        requestId: request_id ?? headerRequestId ?? undefined,
        details,
      })
    }

    // Fallback for non-envelope FastAPI { detail } responses (e.g. proxy errors).
    const rawDetail = (payload as { detail?: unknown; code?: string }).detail
    if (typeof rawDetail === 'string' && rawDetail.trim().length > 0) {
      return new ApiError(rawDetail, status, {
        code: (payload as { code?: string }).code,
        requestId: headerRequestId ?? undefined,
      })
    }
    if (Array.isArray(rawDetail)) {
      const summary = formatValidationDetails(rawDetail as ApiValidationDetail[])
      if (summary) {
        return new ApiError(summary, status, {
          code: 'validation_error',
          requestId: headerRequestId ?? undefined,
          details: rawDetail as ApiValidationDetail[],
        })
      }
    }
  }

  return new ApiError(`Request failed with status ${status}`, status, {
    requestId: headerRequestId ?? undefined,
  })
}

/* ------------------------------ Core fetch wrapper ------------------------------ */

interface RequestOptions {
  query?: Record<string, QueryValue>
  body?: unknown
  formData?: FormData
  idempotencyKey?: string
  /** Skip calling the global 401 handler (used by /v1/auth/login and /v1/auth/me probe). */
  skipUnauthorizedHook?: boolean
  /** Skip attaching X-CSRF-Token (used by /v1/auth/login). */
  skipCsrf?: boolean
}

async function request<T>(method: 'GET' | 'POST', path: string, options: RequestOptions = {}): Promise<T> {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), apiConfig.timeoutMs)

  try {
    const headers: Record<string, string> = { Accept: 'application/json' }
    let body: BodyInit | undefined

    if (method !== 'GET' && !options.skipCsrf && csrfToken) {
      headers['X-CSRF-Token'] = csrfToken
    }
    if (options.idempotencyKey) {
      headers['Idempotency-Key'] = options.idempotencyKey
    }

    if (options.formData) {
      body = options.formData
    } else if (options.body !== undefined) {
      headers['Content-Type'] = 'application/json'
      body = JSON.stringify(options.body)
    }

    const response = await fetch(buildUrl(path, options.query), {
      method,
      headers,
      body,
      signal: controller.signal,
      credentials: 'include',
    })

    if (!response.ok) {
      const headerRequestId = response.headers.get('X-Request-ID')
      let apiError: ApiError
      try {
        const errorBody: unknown = await response.json()
        apiError = parseErrorPayload(errorBody, response.status, headerRequestId)
      } catch {
        apiError = new ApiError(`Request failed with status ${response.status}`, response.status, {
          requestId: headerRequestId ?? undefined,
        })
      }

      if (apiError.status === 401 && !options.skipUnauthorizedHook) {
        clearCsrfToken()
        unauthorizedHandler?.(apiError)
      }
      throw apiError
    }

    return (await response.json()) as T
  } catch (error) {
    if (error instanceof ApiError) throw error
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw new ApiError('The backend did not respond in time.', 408, { code: 'timeout' })
    }
    throw new ApiError(
      `Unable to reach the backend at ${apiConfig.baseUrl}. Check that the FastAPI service is running on the same hostname.`,
      0,
      { code: 'network_error' },
    )
  } finally {
    clearTimeout(timer)
  }
}

export const http = {
  get: <T>(path: string, query?: Record<string, QueryValue>, options?: Pick<RequestOptions, 'skipUnauthorizedHook'>) =>
    request<T>('GET', path, { query, ...options }),
  post: <T>(
    path: string,
    body?: unknown,
    options?: Pick<RequestOptions, 'idempotencyKey' | 'skipUnauthorizedHook' | 'skipCsrf'>,
  ) => request<T>('POST', path, { body, ...options }),
  upload: <T>(
    path: string,
    formData: FormData,
    options?: Pick<RequestOptions, 'idempotencyKey' | 'skipUnauthorizedHook'>,
  ) => request<T>('POST', path, { formData, ...options }),
}

/** Simulated latency so loading states remain visible in mock mode. */
export function mockDelay<T>(value: T, ms = 250): Promise<T> {
  return new Promise((resolve) => setTimeout(() => resolve(value), ms))
}

/** Generate a UUID for Idempotency-Key retries. */
export function generateIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return `idem-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
}
