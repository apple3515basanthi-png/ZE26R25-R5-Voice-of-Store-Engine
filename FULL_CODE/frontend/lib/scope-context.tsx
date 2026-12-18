'use client'

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import useSWR from 'swr'
import { getStores } from '@/lib/api/services'
import {
  ALL,
  STANDARD_CHANNELS,
  UNRESOLVED_REGION,
  type ScopeFilters,
  type Severity,
  type StoreItem,
} from '@/lib/api/types'
import { useAuth } from './auth-context'

export const DEFAULT_REGIONS = ['Central', 'East', 'North', 'South', 'West']
export const DEFAULT_SEVERITIES: Severity[] = ['critical', 'high', 'medium', 'low']

export const DEFAULT_WEEKS = Array.from({ length: 26 }, (_, index) => {
  const date = new Date(Date.UTC(2026, 2, 30 + index * 7))
  const week_start = date.toISOString().slice(0, 10)
  return { week_start, label: `W${String(index + 1).padStart(2, '0')} · ${week_start}` }
})

interface ScopeContextValue {
  scope: ScopeFilters
  setScope: (key: keyof ScopeFilters, value: string) => void
  resetScope: () => void
  stores: StoreItem[]
  availableRegions: string[]
  weeks: { week_start: string; label: string }[]
  severities: Severity[]
  channels: string[]
  storesLoading: boolean
  storesError: Error | undefined
  isScoped: boolean
}

const DEFAULT_SCOPE: ScopeFilters = {
  region: ALL,
  week_start: ALL,
  store_id: ALL,
  severity: ALL,
  channel: ALL,
}

const ScopeContext = createContext<ScopeContextValue | null>(null)

export function ScopeProvider({ children }: { children: React.ReactNode }) {
  const { user, status, assignedRegion } = useAuth()
  const [scope, setScopeState] = useState<ScopeFilters>(() => ({
    ...DEFAULT_SCOPE,
    region: assignedRegion ?? ALL,
  }))

  // Keep region locked when signing in as a regional manager.
  useEffect(() => {
    setScopeState((prev) => {
      if (assignedRegion && prev.region !== assignedRegion) {
        return { ...prev, region: assignedRegion, store_id: ALL }
      }
      if (!assignedRegion && prev.region !== ALL && user?.role === 'administrator') {
        return prev
      }
      return prev
    })
  }, [assignedRegion, user?.role])

  const storeQueryRegion =
    assignedRegion ?? (scope.region !== ALL && scope.region !== UNRESOLVED_REGION ? scope.region : undefined)

  const storesQuery = useSWR(
    status === 'authenticated' ? ['stores', user?.user_id, storeQueryRegion ?? 'all'] : null,
    () => getStores(storeQueryRegion, user),
    { revalidateOnFocus: false },
  )

  const stores = useMemo(() => storesQuery.data?.items ?? [], [storesQuery.data])

  const availableRegions = useMemo(() => {
    if (assignedRegion) return [assignedRegion]
    const fromStores = new Set(stores.map((s) => s.region))
    for (const r of DEFAULT_REGIONS) fromStores.add(r)
    return [...Array.from(fromStores).sort(), UNRESOLVED_REGION]
  }, [assignedRegion, stores])

  const setScope = useCallback(
    (key: keyof ScopeFilters, value: string) => {
      setScopeState((previous) => {
        if (key === 'region' && assignedRegion) {
          return { ...previous, region: assignedRegion, store_id: ALL }
        }
        const next = { ...previous, [key]: value }
        if (key === 'region') next.store_id = ALL
        return next
      })
    },
    [assignedRegion],
  )

  const resetScope = useCallback(() => {
    setScopeState({ ...DEFAULT_SCOPE, region: assignedRegion ?? ALL })
  }, [assignedRegion])

  const isScoped = useMemo(() => {
    return (
      (!assignedRegion && scope.region !== ALL) ||
      scope.week_start !== ALL ||
      scope.store_id !== ALL ||
      scope.severity !== ALL ||
      scope.channel !== ALL
    )
  }, [scope, assignedRegion])

  const value = useMemo<ScopeContextValue>(
    () => ({
      scope,
      setScope,
      resetScope,
      stores,
      availableRegions,
      weeks: DEFAULT_WEEKS,
      severities: DEFAULT_SEVERITIES,
      channels: [...STANDARD_CHANNELS],
      storesLoading: storesQuery.isLoading,
      storesError: storesQuery.error,
      isScoped,
    }),
    [scope, setScope, resetScope, stores, availableRegions, storesQuery.isLoading, storesQuery.error, isScoped],
  )

  return <ScopeContext.Provider value={value}>{children}</ScopeContext.Provider>
}

export function useScope() {
  const context = useContext(ScopeContext)
  if (!context) throw new Error('useScope must be used inside ScopeProvider')
  return context
}

export function describeScope(scope: ScopeFilters) {
  const label = (value: string, fallback: string) => (value === ALL ? fallback : value)
  return [
    `Region: ${label(scope.region, 'All Regions')}`,
    `Week: ${label(scope.week_start, 'All Weeks')}`,
    `Store: ${label(scope.store_id, 'All Stores')}`,
    `Severity: ${label(scope.severity, 'All Severities')}`,
    `Channel: ${label(scope.channel, 'All Channels')}`,
  ].join(' · ')
}
