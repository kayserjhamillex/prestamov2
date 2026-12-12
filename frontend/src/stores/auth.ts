import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import type { Usuario } from '@/api/types'

interface AuthState {
  accessToken: string | null
  refreshToken: string | null
  user: Usuario | null
  setTokens: (access: string, refresh: string) => void
  setUser: (user: Usuario | null) => void
  logout: () => void
}

export const useAuth = create<AuthState>()(
  persist(
    (set) => ({
      accessToken: null,
      refreshToken: null,
      user: null,
      setTokens: (accessToken, refreshToken) => set({ accessToken, refreshToken }),
      setUser: (user) => set({ user }),
      logout: () => set({ accessToken: null, refreshToken: null, user: null }),
    }),
    { name: 'credidiario-auth' },
  ),
)
