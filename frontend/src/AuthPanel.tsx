import { useState, type FormEvent } from 'react'
import { ArrowRight, LoaderCircle } from 'lucide-react'
import { requestJson } from './apiClient'

type AuthUser = {
  id: string
  email: string
  created_at: string
}

type Props = {
  onAuthenticated: (user: AuthUser) => void
}

export default function AuthPanel({ onAuthenticated }: Props) {
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setSubmitting(true)
    setError('')
    try {
      const user = await requestJson<AuthUser>(
        `/api/v1/auth/${mode}`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email, password }),
        },
        'Your account could not be verified.',
      )
      onAuthenticated(user)
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : 'Your account could not be verified.',
      )
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="auth-page">
      <section className="auth-card" aria-labelledby="auth-title">
        <div className="auth-brand">
          <img
            className="brand-logo"
            src="/datacraft-ai-studio-logo.png"
            alt=""
            aria-hidden="true"
          />
          <span>DataCraft <span className="brand-light">AI Studio</span></span>
        </div>
        <p className="eyebrow"><span className="eyebrow-line" />PRIVATE ANALYTICS WORKSPACE</p>
        <h1 id="auth-title">{mode === 'login' ? 'Welcome back.' : 'Create your workspace.'}</h1>
        <p className="auth-description">
          {mode === 'login'
            ? 'Sign in to securely access your datasets and analysis.'
            : 'Create an account to keep your datasets private to you.'}
        </p>
        <form className="auth-form" onSubmit={(event) => void submit(event)}>
          <label htmlFor="auth-email">Email address</label>
          <input
            autoComplete="email"
            id="auth-email"
            name="email"
            type="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
            maxLength={254}
          />
          <label htmlFor="auth-password">Password</label>
          <input
            autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
            id="auth-password"
            name="password"
            type="password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
            minLength={mode === 'register' ? 12 : 1}
            maxLength={128}
          />
          {mode === 'register' && (
            <p className="auth-hint">Use at least 12 characters. Passwords are stored as salted hashes.</p>
          )}
          {error && <p className="auth-error" role="alert">{error}</p>}
          <button className="button button-primary auth-submit" type="submit" disabled={submitting}>
            {submitting
              ? <LoaderCircle className="spin" size={16} />
              : <ArrowRight size={16} />}
            {submitting ? 'Please wait…' : mode === 'login' ? 'Sign in' : 'Create account'}
          </button>
        </form>
        <p className="auth-toggle">
          {mode === 'login' ? 'New to DataCraft AI Studio?' : 'Already have an account?'}
          {' '}
          <button
            type="button"
            onClick={() => {
              setMode((current) => current === 'login' ? 'register' : 'login')
              setError('')
            }}
          >
            {mode === 'login' ? 'Create account' : 'Sign in'}
          </button>
        </p>
      </section>
    </main>
  )
}
