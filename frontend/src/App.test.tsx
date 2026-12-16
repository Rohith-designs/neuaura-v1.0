import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import App from './App';
import { formatINR } from './types';

describe('NEUAURA Frontend', () => {
  beforeEach(() => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) => {
        if (url.includes('/api/health')) {
          return new Response(JSON.stringify({ status: 'ok', mode: 'demo', currency: 'INR', timezone: 'Asia/Kolkata' }), {
            status: 200,
            headers: { 'content-type': 'application/json' },
          });
        }
        if (url.includes('/api/auth/demo-accounts')) {
          return new Response(
            JSON.stringify({
              enabled: true,
              accounts: [{ username: 'waiter', full_name: 'Demo Waiter', role: 'waiter', preferred_language: 'te' }],
            }),
            { status: 200, headers: { 'content-type': 'application/json' } }
          );
        }
        return new Response(JSON.stringify({}), { status: 200, headers: { 'content-type': 'application/json' } });
      })
    );
  });

  it('formats INR currency from integer paise accurately', () => {
    expect(formatINR(66000)).toBe('₹660');
    expect(formatINR(74000)).toBe('₹740');
    expect(formatINR(25050)).toBe('₹250.50');
  });

  it('renders operational staff login and demo role selector on initial route', async () => {
    render(<App />);
    expect(screen.getByRole('heading', { name: /staff sign in/i })).toBeInTheDocument();
    expect(await screen.findByText('Demo Waiter')).toBeInTheDocument();
  });
});
