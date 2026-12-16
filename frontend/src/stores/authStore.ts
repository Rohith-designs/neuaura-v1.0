import { create } from 'zustand';
import type { User } from '../types';

export type ThemePreference = 'system' | 'light' | 'dark';

interface AuthState {
  token: string | null;
  user: User | null;
  mode: string;
  theme: ThemePreference;
  setSession: (token: string, user: User, mode: string) => void;
  updateUser: (user: User) => void;
  logout: () => void;
  setTheme: (theme: ThemePreference) => void;
}

const STORAGE_KEY = 'neuaura_auth';

function loadInitialAuth(): { token: string | null; user: User | null; mode: string } {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return { token: null, user: null, mode: 'demo' };
    return JSON.parse(raw);
  } catch {
    return { token: null, user: null, mode: 'demo' };
  }
}

function loadInitialTheme(): ThemePreference {
  try {
    const stored = localStorage.getItem('color-scheme');
    if (stored === 'light' || stored === 'dark') return stored;
    return 'system';
  } catch {
    return 'system';
  }
}

function applyThemeMeta(theme: ThemePreference) {
  const meta = document.querySelector('meta[name="color-scheme"]');
  if (meta) {
    meta.setAttribute('content', theme === 'system' ? 'light dark' : theme);
  }
  try {
    if (theme === 'system') {
      localStorage.removeItem('color-scheme');
    } else {
      localStorage.setItem('color-scheme', theme);
    }
  } catch {
    // ignore storage errors
  }
}

const initial = loadInitialAuth();

export const useAuthStore = create<AuthState>((set) => ({
  token: initial.token,
  user: initial.user,
  mode: initial.mode || 'demo',
  theme: loadInitialTheme(),
  setSession: (token, user, mode) => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify({ token, user, mode }));
    } catch {
      // ignore
    }
    set({ token, user, mode });
  },
  updateUser: (user) => {
    set((state) => {
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify({ token: state.token, user, mode: state.mode }));
      } catch {
        // ignore
      }
      return { user };
    });
  },
  logout: () => {
    try {
      localStorage.removeItem(STORAGE_KEY);
    } catch {
      // ignore
    }
    set({ token: null, user: null });
  },
  setTheme: (theme) => {
    applyThemeMeta(theme);
    set({ theme });
  },
}));
