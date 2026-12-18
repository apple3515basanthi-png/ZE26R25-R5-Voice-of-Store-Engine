'use client'

import Link from 'next/link'
import { LockKeyhole, LogIn, RefreshCw, ShieldAlert } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { useAuth } from '@/lib/auth-context'

export function AuthGate({ children }: { children: React.ReactNode }) {
  const { status, isMock, refreshSession } = useAuth()

  if (isMock && status === 'authenticated') return <>{children}</>

  if (status === 'loading') {
    return (
      <div className="flex flex-col gap-4 py-6" aria-busy="true" aria-live="polite">
        <span className="sr-only">Checking session…</span>
        <Skeleton className="h-10 w-64 rounded-lg bg-card" />
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          {Array.from({ length: 4 }, (_, index) => (
            <Skeleton key={index} className="h-24 rounded-lg bg-card" />
          ))}
        </div>
        <Skeleton className="h-64 rounded-lg bg-card" />
      </div>
    )
  }

  if (status === 'expired') {
    return (
      <div className="mx-auto my-12 flex max-w-md flex-col items-center gap-4 rounded-lg border border-sev-high/30 bg-card px-6 py-8 text-center">
        <span className="flex size-10 items-center justify-center rounded-full bg-sev-high-soft">
          <ShieldAlert aria-hidden="true" className="size-5 text-sev-high" />
        </span>
        <div className="flex flex-col gap-1">
          <h1 className="text-base font-semibold text-foreground">Session expired</h1>
          <p className="text-sm leading-relaxed text-muted-foreground">
            Your server-side session has expired, was revoked, or the account is disabled. Please sign in again to continue.
          </p>
        </div>
        <Button render={<Link href="/login?expired=1" />} nativeButton={false}>
          <LogIn aria-hidden="true" />
          Sign in again
        </Button>
      </div>
    )
  }

  if (status === 'unauthenticated') {
    return (
      <div className="mx-auto my-12 flex max-w-md flex-col items-center gap-4 rounded-lg border border-border bg-card px-6 py-8 text-center">
        <span className="flex size-10 items-center justify-center rounded-full bg-secondary">
          <LockKeyhole aria-hidden="true" className="size-5 text-primary" />
        </span>
        <div className="flex flex-col gap-1">
          <h1 className="text-base font-semibold text-foreground">Authentication required</h1>
          <p className="text-sm leading-relaxed text-muted-foreground">
            Sign in with your local operator account to access Voice-of-Store data.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button render={<Link href="/login" />} nativeButton={false}>
            <LogIn aria-hidden="true" />
            Sign in
          </Button>
          {!isMock ? (
            <Button variant="outline" onClick={() => void refreshSession()}>
              <RefreshCw aria-hidden="true" />
              Retry check
            </Button>
          ) : null}
        </div>
      </div>
    )
  }

  return <>{children}</>
}
