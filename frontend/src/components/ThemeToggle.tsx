import { Monitor, Moon, Sun } from 'lucide-react';
import { useAuthStore, type ThemePreference } from '../stores/authStore';

export function ThemeToggle({ compact = false }: { compact?: boolean }) {
  const { theme, setTheme } = useAuthStore();
  const options: { id: ThemePreference; label: string; Icon: typeof Sun }[] = [
    { id: 'light', label: 'Light', Icon: Sun },
    { id: 'dark', label: 'Dark', Icon: Moon },
    { id: 'system', label: 'System', Icon: Monitor },
  ];

  if (compact) {
    const next: ThemePreference = theme === 'light' ? 'dark' : theme === 'dark' ? 'system' : 'light';
    const current = options.find((o) => o.id === theme) ?? options[2];
    const Icon = current.Icon;
    return (
      <button
        type="button"
        onClick={() => setTheme(next)}
        aria-label={`Theme: ${current.label}. Switch to ${next}`}
        className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-secondary)]"
      >
        <Icon className="w-3.5 h-3.5" aria-hidden="true" />
        <span>{current.label}</span>
      </button>
    );
  }

  return (
    <div className="inline-flex rounded-lg border border-[var(--border-subtle)] p-0.5 bg-[var(--bg-secondary)]" role="group" aria-label="Color theme">
      {options.map(({ id, label, Icon }) => {
        const active = theme === id;
        return (
          <button
            key={id}
            type="button"
            onClick={() => setTheme(id)}
            aria-pressed={active}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition ${
              active
                ? 'bg-[var(--bg-surface)] text-[var(--text-primary)] shadow-xs'
                : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
            }`}
          >
            <Icon className="w-3.5 h-3.5" aria-hidden="true" />
            <span>{label}</span>
          </button>
        );
      })}
    </div>
  );
}
