'use client'

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { apiConfig, clearCsrfToken, setUnauthorizedHandler } from '@/lib/api/client'
import { getCurrentUser, login as apiLogin, logout as apiLogout, MOCK_ADMIN_USER } from '@/lib/api/services'
import type { AuthUser, LoginRequest, Role } from '@/lib/api/types'

export type AuthStatus = 'loading' | 'authenticated' | 'unauthenticated' | 'expired'

interface AuthContextValue {
  user: AuthUser | null
  status: AuthStatus
  isMock: boolean
  isAdmin: boolean
  isRegionalManager: boolean
  assignedRegion: string | null
  canAccessRegion: (region: string) => boolean
  signIn: (input: LoginRequest, mockRole?: Role) => Promise<AuthUser>
  signOut: () => Promise<void>
  refreshSession: () => Promise<void>
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: React.ReactNode }) {
  // In mock mode, start with a clearly labelled mock session so pages can be previewed immediately.
  // In live mode, NEVER fabricate a demo user — always verify via GET /v1/auth/me.
  const [user, setUser] = useState<AuthUser | null>(apiConfig.useMock ? MOCK_ADMIN_USER : null)
  const [status, setStatus] = useState<AuthStatus>(apiConfig.useMock ? 'authenticated' : 'loading')

  const refreshSession = useCallback(async () => {
    if (apiConfig.useMock) {
      setStatus((prev) => (prev === 'unauthenticated' ? 'unauthenticated' : 'authenticated'))
      return
    }
    setStatus('loading')
    try {
      const me = await getCurrentUser()
      setUser({
        user_id: me.user_id,
        name: me.name,
        email: me.email,
        role: me.role,
        assigned_region: me.assigned_region,
      })
      setStatus('authenticated')
    } catch {
      clearCsrfToken()
      setUser(null)
      setStatus('unauthenticated')
    }
  }, [])

  useEffect(() => {
    if (!apiConfig.useMock) {
      void refreshSession()
    }
  }, [refreshSession])

  useEffect(() => {
    setUnauthorizedHandler(() => {
      if (apiConfig.useMock) return
      setUser(null)
      setStatus('expired')
    })
    return () => setUnauthorizedHandler(null)
  }, [])

  const signIn = useCallback(async (input: LoginRequest, mockRole?: Role) => {
    const response = await apiLogin(input, mockRole)
    setUser(response.user)
    setStatus('authenticated')
    return response.user
  }, [])

  const signOut = useCallback(async () => {
    try {
      await apiLogout()
    } finally {
      clearCsrfToken()
      setUser(null)
      setStatus('unauthenticated')
    }
  }, [])

  const canAccessRegion = useCallback(
    (region: string) => {
      if (!user) return false
      if (user.role === 'administrator') return true
      return user.assigned_region === region
    },
    [user],
  )

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      status,
      isMock: apiConfig.useMock,
      isAdmin: user?.role === 'administrator',
      isRegionalManager: user?.role === 'regional_manager',
      assignedRegion: user?.role === 'regional_manager' ? user.assigned_region : null,
      canAccessRegion,
      signIn,
      signOut,
      refreshSession,
    }),
    [user, status, canAccessRegion, signIn, signOut, refreshSession],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}
