import type { Metadata } from 'next'
import { Suspense } from 'react'
import { LoginForm } from '@/components/auth/login-form'
import { BrandMark } from '@/components/shell/brand-mark'

export const metadata: Metadata = { title: 'Sign in' }

export default function LoginPage() {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-8 px-4 py-12">
      <BrandMark subtitle="Intelligence Engine" />
      <div className="w-full max-w-sm rounded-lg border border-border bg-card p-6 shadow-sm">
        <div className="mb-5 flex flex-col gap-1">
          <h1 className="text-lg font-semibold text-foreground">Sign in to your account</h1>
          <p className="text-sm leading-relaxed text-muted-foreground">For administrators and regional managers.</p>
        </div>
        <Suspense fallback={<div className="h-52 animate-pulse rounded-md bg-muted" />}>
          <LoginForm />
        </Suspense>
      </div>
      <p className="text-xs text-muted-foreground">Saffron Retail Group · Team Zeail · ZENITH ’26</p>
    </main>
  )
}
