function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

export function apiErrorMessage(
  payload: unknown,
  requestId: string | null,
  fallback: string,
): string {
  const error = isRecord(payload) ? payload.error : undefined
  const message =
    isRecord(error) && typeof error.message === 'string'
      ? error.message
      : fallback
  const bodyRequestId =
    isRecord(error) && typeof error.request_id === 'string'
      ? error.request_id
      : requestId

  return bodyRequestId ? `${message} (Request ID: ${bodyRequestId})` : message
}

export async function requestJson<T>(
  url: string,
  init: RequestInit | undefined,
  fallback: string,
): Promise<T> {
  const headers = new Headers(init?.headers)
  const method = (init?.method ?? 'GET').toUpperCase()
  if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(method)) {
    const csrfCookie = document.cookie
      .split(';')
      .map((cookie) => cookie.trim())
      .find((cookie) => cookie.startsWith('insightai_csrf='))
    if (csrfCookie) {
      headers.set(
        'X-CSRF-Token',
        decodeURIComponent(csrfCookie.slice('insightai_csrf='.length)),
      )
    }
  }
  const response = await fetch(url, {
    ...init,
    headers,
    credentials: 'include',
  })
  let payload: unknown
  try {
    payload = await response.json()
  } catch {
    if (!response.ok) {
      throw new Error(apiErrorMessage(null, response.headers.get('x-request-id'), fallback))
    }
    throw new Error('The server returned an invalid response.')
  }
  if (!response.ok) {
    throw new Error(apiErrorMessage(payload, response.headers.get('x-request-id'), fallback))
  }
  return payload as T
}
