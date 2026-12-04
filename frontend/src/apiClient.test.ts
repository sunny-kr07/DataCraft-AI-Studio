import { afterEach, describe, expect, it, vi } from 'vitest'
import { apiErrorMessage, requestJson } from './apiClient'

describe('API error reporting', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('prefers the request ID in the error body', () => {
    expect(
      apiErrorMessage(
        { error: { message: 'Request failed.', request_id: 'body-id' } },
        'header-id',
        'Fallback.',
      ),
    ).toBe('Request failed. (Request ID: body-id)')
  })

  it('uses the request ID header when the body has no request ID', () => {
    expect(
      apiErrorMessage(
        { error: { message: 'Request failed.' } },
        'header-id',
        'Fallback.',
      ),
    ).toBe('Request failed. (Request ID: header-id)')
  })

  it('surfaces the response request ID when the error body is not JSON', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response('unavailable', {
        status: 503,
        headers: { 'X-Request-ID': 'header-id' },
      }),
    )

    await expect(
      requestJson('/api/test', undefined, 'Fallback.'),
    ).rejects.toThrow('Fallback. (Request ID: header-id)')
  })
})
