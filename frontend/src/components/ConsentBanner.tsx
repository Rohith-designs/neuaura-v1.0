import { Mic, MicOff, ShieldAlert, ShieldCheck } from 'lucide-react';

interface ConsentBannerProps {
  consentStatus: string;
  isRecording: boolean;
  onGrant: () => void;
  onRefuse: () => void;
  onWithdraw: () => void;
}

export function ConsentBanner({
  consentStatus,
  isRecording,
  onGrant,
  onRefuse,
  onWithdraw,
}: ConsentBannerProps) {
  if (consentStatus === 'PENDING') {
    return (
      <section
        role="region"
        aria-label="Guest recording consent"
        className="rounded-2xl border-2 border-amber-500/60 bg-amber-500/10 p-4 space-y-3"
      >
        <div className="flex items-start gap-2.5">
          <ShieldAlert className="w-5 h-5 text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" aria-hidden="true" />
          <div className="space-y-1">
            <h2 className="text-sm font-bold m-0 text-amber-900 dark:text-amber-200">
              Voice Recording Consent Required (Status: PENDING)
            </h2>
            <p className="text-xs text-[var(--text-muted)] m-0">
              Ask the guest before starting microphone capture. Recording remains locked until consent is granted.
            </p>
          </div>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
          <button
            type="button"
            onClick={onGrant}
            className="min-h-[44px] px-4 py-2.5 rounded-xl bg-[#0F766E] hover:bg-[#0d655e] text-white text-xs font-semibold inline-flex items-center justify-center gap-2"
          >
            <Mic className="w-4 h-4" aria-hidden="true" /> Allow Recording
          </button>
          <button
            type="button"
            onClick={onRefuse}
            className="min-h-[44px] px-4 py-2.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-xs font-semibold inline-flex items-center justify-center gap-2"
          >
            <MicOff className="w-4 h-4" aria-hidden="true" /> Continue with Manual Ordering
          </button>
        </div>
      </section>
    );
  }

  if (consentStatus === 'GRANTED') {
    return (
      <div className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex items-center gap-2 text-emerald-800 dark:text-emerald-200 font-medium">
          <ShieldCheck className="w-4 h-4 shrink-0" aria-hidden="true" />
          <span>
            {isRecording ? '● Recording Active (Consent GRANTED)' : 'Voice Recording Permitted (Consent GRANTED)'}
          </span>
        </div>
        <button
          type="button"
          onClick={onWithdraw}
          className="px-3 py-1.5 rounded-lg border border-red-500/40 text-red-700 dark:text-red-300 text-[11px] font-semibold bg-[var(--bg-surface)]"
        >
          Withdraw Consent
        </button>
      </div>
    );
  }

  return (
    <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-secondary)] px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
      <div className="flex items-center gap-2 text-[var(--text-muted)]">
        <MicOff className="w-4 h-4 shrink-0" aria-hidden="true" />
        <span>Manual ordering only (Voice consent declined/withdrawn).</span>
      </div>
      <button
        type="button"
        onClick={onGrant}
        className="px-3 py-1.5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[11px] font-semibold"
      >
        Guest Allowed Recording
      </button>
    </div>
  );
}
