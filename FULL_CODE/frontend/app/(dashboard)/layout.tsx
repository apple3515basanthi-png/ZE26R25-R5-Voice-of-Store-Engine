import { AuthGate } from '@/components/shell/auth-gate'
import { ScopeBar } from '@/components/shell/scope-bar'
import { SiteFooter } from '@/components/shell/site-footer'
import { SiteHeader } from '@/components/shell/site-header'
import { ScopeProvider } from '@/lib/scope-context'

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  return (
    <ScopeProvider>
      <div className="flex min-h-dvh flex-col">
        <header className="print:hidden sticky top-0 z-20 border-b border-border bg-card/95 backdrop-blur supports-[backdrop-filter]:bg-card/85">
          <SiteHeader />
          <ScopeBar />
        </header>
        <main className="flex w-full flex-1 flex-col gap-4 px-4 py-4 lg:px-6">
          <AuthGate>{children}</AuthGate>
        </main>
        <SiteFooter />
      </div>
    </ScopeProvider>
  )
}
