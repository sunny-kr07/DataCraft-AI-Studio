import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import AuthPanel from './AuthPanel'

describe('AuthPanel', () => {
  it('creates an account and passes the authenticated identity to the workspace', async () => {
    const user = {
      id: 'user-1',
      email: 'analyst@example.test',
      created_at: '2025-03-01T10:00:00Z',
    }
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      Response.json(user, { status: 201 }),
    )
    const onAuthenticated = vi.fn()
    render(<AuthPanel onAuthenticated={onAuthenticated} />)

    expect(document.querySelector('.auth-brand .brand-logo')).toHaveAttribute(
      'src',
      '/datacraft-ai-studio-logo.png',
    )
    fireEvent.click(screen.getByRole('button', { name: /create account/i }))
    fireEvent.change(screen.getByLabelText('Email address'), {
      target: { value: user.email },
    })
    fireEvent.change(screen.getByLabelText('Password'), {
      target: { value: 'a-secure-password' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Create account' }))

    await waitFor(() => expect(onAuthenticated).toHaveBeenCalledWith(user))
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/auth/register',
      expect.objectContaining({
        method: 'POST',
        credentials: 'include',
        body: JSON.stringify({ email: user.email, password: 'a-secure-password' }),
      }),
    )
  })

  it('shows server validation errors without exposing an authenticated state', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      Response.json(
        { error: { code: 'INVALID_DATA', message: 'Choose a stronger password.' } },
        { status: 422 },
      ),
    )
    render(<AuthPanel onAuthenticated={vi.fn()} />)
    fireEvent.change(screen.getByLabelText('Email address'), {
      target: { value: 'analyst@example.test' },
    })
    fireEvent.change(screen.getByLabelText('Password'), {
      target: { value: 'a-secure-password' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Choose a stronger password.',
    )
  })
})
