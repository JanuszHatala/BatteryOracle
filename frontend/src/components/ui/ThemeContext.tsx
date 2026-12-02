import React, { createContext, useContext, useState, useLayoutEffect, useCallback } from 'react';
import { api } from '../../api/client';

export type AppTheme = 'dark' | 'light';

interface ThemeContextType {
  theme: AppTheme;
  setTheme: (next: AppTheme, persist?: boolean) => void;
  toggleTheme: () => void;
  syncFromSettings: (settingsTheme?: string | null) => void;
}

const THEME_STORAGE_KEY = 'battery_oracle_theme';

const ThemeContext = createContext<ThemeContextType>({
  theme: 'dark',
  setTheme: () => {},
  toggleTheme: () => {},
  syncFromSettings: () => {},
});

export const useTheme = () => useContext(ThemeContext);

function readInitialTheme(): AppTheme {
  try {
    const saved = localStorage.getItem(THEME_STORAGE_KEY);
    if (saved === 'light' || saved === 'dark') return saved;
  } catch {
    // ignore storage access issues
  }
  return 'dark';
}

export const ThemeProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [theme, setThemeState] = useState<AppTheme>(readInitialTheme);

  useLayoutEffect(() => {
    const root = document.documentElement;
    root.setAttribute('data-theme', theme);
    root.style.colorScheme = theme;
  }, [theme]);

  const setTheme = useCallback((next: AppTheme, persist = true) => {
    setThemeState(next);
    try {
      localStorage.setItem(THEME_STORAGE_KEY, next);
    } catch {
      // ignore
    }
    if (persist) {
      api.updateSettings({ app_theme: next }).catch(() => {});
    }
  }, []);

  const toggleTheme = useCallback(() => {
    setTheme(theme === 'dark' ? 'light' : 'dark', true);
  }, [theme, setTheme]);

  const syncFromSettings = useCallback((settingsTheme?: string | null) => {
    if (settingsTheme !== 'light' && settingsTheme !== 'dark') return;
    try {
      if (localStorage.getItem(THEME_STORAGE_KEY) !== null) return;
    } catch {
      // ignore
    }
    setThemeState(settingsTheme);
  }, []);

  return (
    <ThemeContext.Provider value={{ theme, setTheme, toggleTheme, syncFromSettings }}>
      {children}
    </ThemeContext.Provider>
  );
};
