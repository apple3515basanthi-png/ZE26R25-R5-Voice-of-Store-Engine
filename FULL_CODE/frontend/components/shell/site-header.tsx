'use client'

import Link from 'next/link'
import { usePathname, useRouter } from 'next/navigation'
import { ChevronDown, Database, FlaskRound, LogIn, LogOut, Menu, MessageSquarePlus, X } from 'lucide-react'
import { apiConfig } from '@/lib/api/client'
import { useAuth } from '@/lib/auth-context'
import { cn } from '@/lib/utils'
import { BrandMark } from './brand-mark'
import { isActivePath, PRIMARY_NAV, SUBMIT_NAV } from './nav-items'
import { useDismissable } from './use-dismissable'

function initialsFor(name: string) {
  const parts = name.trim().split(/\s+/).filter(Boolean)
  if (parts.length === 0) return 'OP'
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase()
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase()
}

export function SiteHeader() {
  const pathname = usePathname()

  return (
    <div className="flex h-14 items-center gap-4 px-4 lg:px-6">
      <Link href="/overview" aria-label="Voice-of-Store home" className="shrink-0 rounded-md outline-none focus-visible:ring-2 focus-visible:ring-ring">
        <BrandMark />
      </Link>

      <nav aria-label="Main" className="hidden min-w-0 flex-1 lg:flex">
        <ul className="flex items-center gap-0.5">
          {PRIMARY_NAV.map((item) => {
            const active = isActivePath(pathname, item.href)
            return (
              <li key={item.href}>
                <Link
                  href={item.href}
                  aria-current={active ? 'page' : undefined}
                  className={cn(
                    'whitespace-nowrap rounded-full px-3 py-1.5 text-sm font-medium outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring',
                    active ? 'bg-secondary text-secondary-foreground' : 'text-foreground/70 hover:bg-muted hover:text-foreground',
                  )}
                >
                  {item.label}
                </Link>
              </li>
            )
          })}
        </ul>
      </nav>

      <div className="ml-auto flex shrink-0 items-center gap-2">
        <DataSourceBadge />
        <Link
          href={SUBMIT_NAV.href}
          aria-current={isActivePath(pathname, SUBMIT_NAV.href) ? 'page' : undefined}
          className="hidden h-8 items-center gap-1.5 rounded-full bg-primary-strong px-3.5 text-sm font-medium text-primary-foreground shadow-sm outline-none transition-colors hover:bg-primary-hover focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 sm:inline-flex"
        >
          <MessageSquarePlus aria-hidden="true" className="size-4" />
          Submit Feedback
        </Link>
        <UserMenu />
        <MobileNav pathname={pathname} />
      </div>
    </div>
  )
}

function DataSourceBadge() {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium',
        apiConfig.useMock ? 'border-sev-high/30 bg-sev-high-soft text-sev-high' : 'border-success/30 bg-success-soft text-success',
      )}
      title={apiConfig.useMock ? 'Serving local mock data from lib/mock' : `Connected to ${apiConfig.baseUrl}`}
    >
      {apiConfig.useMock ? <FlaskRound aria-hidden="true" className="size-3.5" /> : <Database aria-hidden="true" className="size-3.5" />}
      <span className="hidden md:inline">{apiConfig.useMock ? 'Mock data' : 'Live API'}</span>
      <span className="sr-only md:hidden">{apiConfig.useMock ? 'Mock data' : 'Live API'}</span>
    </span>
  )
}

function UserMenu() {
  const router = useRouter()
  const { user, isMock, signOut } = useAuth()
  const { open, setOpen, ref } = useDismissable<HTMLDivElement>()

  if (!user) {
    return (
      <Link
        href="/login"
        className="inline-flex h-8 items-center gap-1.5 rounded-full border border-border px-3 text-xs font-medium text-foreground transition-colors hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring"
      >
        <LogIn aria-hidden="true" className="size-3.5" />
        Sign in
      </Link>
    )
  }

  const roleLabel =
    user.role === 'administrator'
      ? 'Administrator · All regions'
      : `Regional Manager · ${user.assigned_region ?? 'Unassigned'}`

  async function handleSignOut() {
    setOpen(false)
    await signOut()
    router.push('/login')
  }

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        aria-haspopup="true"
        aria-controls="user-menu"
        className="flex items-center gap-1.5 rounded-full p-0.5 pr-1.5 outline-none transition-colors hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring"
      >
        <span className="flex size-7 items-center justify-center rounded-full bg-foreground text-[11px] font-semibold text-primary-foreground">
          {initialsFor(user.name)}
        </span>
        <span className="sr-only">Account menu for {user.name}</span>
        <ChevronDown aria-hidden="true" className="size-3.5 text-muted-foreground" />
      </button>
      {open ? (
        <div id="user-menu" className="absolute right-0 top-full z-30 mt-2 w-64 rounded-lg border border-border bg-popover p-1 shadow-lg">
          <div className="flex flex-col gap-0.5 px-3 py-2">
            <span className="truncate text-sm font-semibold text-foreground">{user.name}</span>
            <span className="truncate text-xs text-muted-foreground">{user.email}</span>
            <span className="mt-1 inline-flex w-fit items-center rounded bg-secondary px-1.5 py-0.5 text-[11px] font-medium text-secondary-foreground">
              {roleLabel}
            </span>
            {isMock ? (
              <span className="mt-0.5 text-[11px] text-muted-foreground">Mock session (not server-verified)</span>
            ) : null}
          </div>
          <div className="my-1 h-px bg-border" />
          <button
            type="button"
            onClick={() => void handleSignOut()}
            className="flex w-full items-center gap-2 rounded-md px-3 py-2 text-left text-sm text-foreground outline-none hover:bg-muted focus-visible:bg-muted"
          >
            <LogOut aria-hidden="true" className="size-4 text-muted-foreground" />
            Sign out
          </button>
        </div>
      ) : null}
    </div>
  )
}

function MobileNav({ pathname }: { pathname: string }) {
  const { open, setOpen, ref } = useDismissable<HTMLDivElement>()
  return (
    <div ref={ref} className="relative lg:hidden">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        aria-controls="mobile-nav"
        className="flex size-8 items-center justify-center rounded-md border border-border text-foreground outline-none hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring"
      >
        {open ? <X aria-hidden="true" className="size-4" /> : <Menu aria-hidden="true" className="size-4" />}
        <span className="sr-only">{open ? 'Close navigation' : 'Open navigation'}</span>
      </button>
      {open ? (
        <nav id="mobile-nav" aria-label="Main" className="absolute right-0 top-full z-30 mt-2 w-64 rounded-lg border border-border bg-popover p-1 shadow-lg">
          <ul className="flex flex-col">
            {[...PRIMARY_NAV, SUBMIT_NAV].map((item) => {
              const active = isActivePath(pathname, item.href)
              const Icon = item.icon
              return (
                <li key={item.href}>
                  <Link
                    href={item.href}
                    onClick={() => setOpen(false)}
                    aria-current={active ? 'page' : undefined}
                    className={cn(
                      'flex items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium outline-none',
                      active ? 'bg-secondary text-secondary-foreground' : 'text-foreground hover:bg-muted focus-visible:bg-muted',
                    )}
                  >
                    <Icon aria-hidden="true" className={cn('size-4', active ? 'text-primary' : 'text-muted-foreground')} />
                    {item.label}
                  </Link>
                </li>
              )
            })}
          </ul>
        </nav>
      ) : null}
    </div>
  )
}
