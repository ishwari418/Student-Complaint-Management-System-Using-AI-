import React, { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { api, setStoredToken } from '../services/api'
import type { BootstrapMeta, UserProfile } from '../types'

interface AuthContextValue {
  user: UserProfile | null
  meta: BootstrapMeta | null
  loading: boolean
  login: (email: string, password: string) => Promise<UserProfile>
  logout: () => Promise<void>
  refreshUser: () => Promise<void>
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined)

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserProfile | null>(null)
  const [meta, setMeta] = useState<BootstrapMeta | null>(null)
  const [loading, setLoading] = useState(true)

  const loadMeta = useCallback(async () => {
    try {
      const data = await api.get<BootstrapMeta>('/meta/bootstrap')
      setMeta(data)
    } catch {
      // Backend may be starting up
    }
  }, [])

  const refreshUser = useCallback(async () => {
    try {
      const profile = await api.get<UserProfile>('/auth/me')
      setUser(profile)
    } catch {
      setUser(null)
      setStoredToken(null)
    }
  }, [])

  useEffect(() => {
    let active = true
    ;(async () => {
      await loadMeta()
      try {
        const profile = await api.get<UserProfile>('/auth/me')
        if (active) setUser(profile)
      } catch {
        if (active) setUser(null)
      } finally {
        if (active) setLoading(false)
      }
    })()
    return () => {
      active = false
    }
  }, [loadMeta])

  const login = useCallback(async (email: string, password: string) => {
    const res = await api.post<{ access_token: string; user: UserProfile }>('/auth/login', {
      email,
      password,
    })
    setStoredToken(res.access_token)
    setUser(res.user)
    return res.user
  }, [])

  const logout = useCallback(async () => {
    try {
      await api.post('/auth/logout')
    } catch {
      // ignore
    } finally {
      setStoredToken(null)
      setUser(null)
    }
  }, [])

  return (
    <AuthContext.Provider value={{ user, meta, loading, login, logout, refreshUser }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}
