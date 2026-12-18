'use client'

import { useState } from 'react'
import { useRouter, useSearchParams } from 'next/navigation'
import { Eye, EyeOff, Loader2, ShieldAlert, TriangleAlert } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { NativeSelect } from '@/components/ui/native-select'
import { ApiError } from '@/lib/api/client'
import type { Role } from '@/lib/api/types'
import { useAuth } from '@/lib/auth-context'

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

export function LoginForm() {
  const router = useRouter()
  const searchParams = useSearchParams()
  const { signIn, status, isMock } = useAuth()

  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [mockRole, setMockRole] = useState<Role>('administrator')
  const [showPassword, setShowPassword] = useState(false)
  const [errors, setErrors] = useState<{ username?: string; password?: string }>({})
  const [formError, setFormError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  const showExpiredBanner = status === 'expired' || searchParams.get('expired') === '1'

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const next: typeof errors = {}
    if (!EMAIL_PATTERN.test(username.trim())) next.username = 'Enter a valid operator email address.'
    if (password.length < 1) next.password = 'Enter your password.'
    setErrors(next)
    setFormError(null)
    if (Object.keys(next).length > 0) return

    setLoading(true)
    try {
      await signIn({ username: username.trim(), password }, isMock ? mockRole : undefined)
      router.push('/overview')
    } catch (error) {
      if (error instanceof ApiError) {
        if (error.isRateLimited) {
          setFormError(`${error.message} Too many failed attempts — please wait before trying again.`)
        } else if (error.isForbidden) {
          setFormError(`${error.message} Ensure you are accessing the app from an allowed loopback origin.`)
        } else {
          setFormError(error.message)
        }
      } else {
        setFormError((error as Error).message)
      }
      setLoading(false)
    }
  }

  return (
    <form noValidate onSubmit={onSubmit} className="flex flex-col gap-4">
      {showExpiredBanner && !formError ? (
        <div role="status" className="flex items-start gap-2 rounded-md border border-sev-high/30 bg-sev-high-soft px-3 py-2 text-sm text-foreground">
          <ShieldAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-sev-high" />
          Your session expired or was revoked. Please sign in again.
        </div>
      ) : null}

      {formError ? (
        <div role="alert" className="flex items-start gap-2 rounded-md border border-sev-critical/25 bg-sev-critical-soft px-3 py-2 text-sm text-foreground">
          <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-sev-critical" />
          {formError}
        </div>
      ) : null}

      <div className="flex flex-col gap-1.5">
        <label htmlFor="username" className="text-sm font-medium text-foreground">Email (username)</label>
        <Input
          id="username"
          type="email"
          autoComplete="username"
          value={username}
          onChange={(event) => setUsername(event.target.value)}
          aria-invalid={Boolean(errors.username)}
          aria-describedby={errors.username ? 'username-error' : undefined}
          placeholder="operator@example.local"
          className="h-9"
        />
        {errors.username ? <p id="username-error" className="text-xs text-destructive">{errors.username}</p> : null}
      </div>

      <div className="flex flex-col gap-1.5">
        <label htmlFor="password" className="text-sm font-medium text-foreground">Password</label>
        <div className="relative">
          <Input
            id="password"
            type={showPassword ? 'text' : 'password'}
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            aria-invalid={Boolean(errors.password)}
            aria-describedby={errors.password ? 'password-error' : undefined}
            className="h-9 pr-10"
          />
          <button
            type="button"
            onClick={() => setShowPassword((value) => !value)}
            aria-label={showPassword ? 'Hide password' : 'Show password'}
            aria-pressed={showPassword}
            className="absolute right-1 top-1/2 flex size-7 -translate-y-1/2 items-center justify-center rounded text-muted-foreground outline-none hover:bg-muted hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring"
          >
            {showPassword ? <EyeOff aria-hidden="true" className="size-4" /> : <Eye aria-hidden="true" className="size-4" />}
          </button>
        </div>
        {errors.password ? <p id="password-error" className="text-xs text-destructive">{errors.password}</p> : null}
      </div>

      {isMock ? (
        <div className="flex flex-col gap-1.5">
          <label htmlFor="mock-role" className="text-sm font-medium text-foreground">Mock role (preview only)</label>
          <NativeSelect
            id="mock-role"
            value={mockRole}
            onChange={(event) => setMockRole(event.target.value as Role)}
            options={[
              { value: 'administrator', label: 'Administrator (all regions)' },
              { value: 'regional_manager', label: 'Regional Manager (East only)' },
            ]}
          />
        </div>
      ) : null}

      <Button type="submit" size="lg" disabled={loading} className="mt-1 w-full">
        {loading ? <Loader2 aria-hidden="true" className="animate-spin" /> : null}
        {loading ? 'Signing in…' : 'Sign in'}
      </Button>

      {isMock ? (
        <p className="text-center text-xs leading-relaxed text-muted-foreground">
          Mock mode: any valid email and password signs in. Use <code className="font-mono">wrong-password</code> to preview the 401 error state.
        </p>
      ) : (
        <p className="text-center text-xs leading-relaxed text-muted-foreground">
          Offline Argon2id session auth via HttpOnly cookie &amp; CSRF protection. Accounts are created locally with <code className="font-mono">user_admin.py</code>.
        </p>
      )}
    </form>
  )
}
