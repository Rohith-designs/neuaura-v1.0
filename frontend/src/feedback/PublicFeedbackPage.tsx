import { useState } from 'react';
import { useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { CheckCircle2, MessageSquareHeart, Star } from 'lucide-react';
import { apiFetch } from '../services/api';

export function PublicFeedbackPage() {
  const { token } = useParams<{ token: string }>();
  const [rating, setRating] = useState<number>(5);
  const [category, setCategory] = useState('overall_experience');
  const [text, setText] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [skipped, setSkipped] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const ctxQ = useQuery({
    queryKey: ['public-feedback', token],
    queryFn: () => apiFetch(`/api/feedback/public/${token}`),
    enabled: Boolean(token),
  });

  async function submit(isSkip: boolean) {
    setError(null);
    try {
      await apiFetch(`/api/feedback/public/${token}`, {
        method: 'POST',
        body: JSON.stringify({
          feedback_token: token,
          capture_method: 'QR',
          language: 'auto',
          original_text: isSkip ? '' : text,
          rating: isSkip ? null : rating,
          category,
          skipped: isSkip,
        }),
      });
      setSkipped(isSkip);
      setSubmitted(true);
    } catch (err: any) {
      setError(err.message || 'Could not submit feedback');
    }
  }

  return (
    <div className="min-h-dvh bg-[var(--bg-page)] flex items-center justify-center p-4">
      <main className="max-w-md w-full rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6 space-y-5 shadow-xs">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-[#0F766E]/15 text-[#0F766E] flex items-center justify-center">
            <MessageSquareHeart className="w-5 h-5" aria-hidden="true" />
          </div>
          <div>
            <h1 className="text-lg font-bold m-0">{ctxQ.data?.restaurant_name || 'NEUAURA Dining Feedback'}</h1>
            <p className="text-xs text-[var(--text-muted)] m-0">
              {ctxQ.data ? `Table ${ctxQ.data.table_number} · Quick Guest Feedback` : 'Loading visit details…'}
            </p>
          </div>
        </div>

        {ctxQ.isError && (
          <div role="alert" className="p-3 rounded-xl bg-red-500/10 text-red-600 text-sm">
            This feedback link is invalid or has expired.
          </div>
        )}

        {submitted ? (
          <div className="py-6 text-center space-y-2">
            <CheckCircle2 className="w-10 h-10 text-emerald-600 mx-auto" aria-hidden="true" />
            <h2 className="text-base font-semibold m-0">
              {skipped ? 'Thank you for visiting!' : 'Thank you for your feedback!'}
            </h2>
            <p className="text-xs text-[var(--text-muted)]">
              Your response helps our kitchen and service team improve every meal.
            </p>
          </div>
        ) : (
          ctxQ.data && (
            <div className="space-y-4">
              {error && <div role="alert" className="text-xs text-red-600">{error}</div>}
              <div>
                <span className="block text-xs font-medium mb-2">How was your experience?</span>
                <div className="flex gap-2">
                  {[1, 2, 3, 4, 5].map((n) => (
                    <button
                      key={n}
                      type="button"
                      onClick={() => setRating(n)}
                      aria-label={`Rate ${n} stars`}
                      className={`flex-1 py-2.5 rounded-xl border inline-flex items-center justify-center gap-1 text-sm font-semibold ${
                        rating >= n ? 'bg-amber-500 text-white border-amber-500' : 'border-[var(--border-subtle)]'
                      }`}
                    >
                      <Star className="w-4 h-4" aria-hidden="true" /> {n}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <label htmlFor="pub-cat" className="block text-xs font-medium mb-1">Focus Area</label>
                <select
                  id="pub-cat"
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                  className="w-full px-3 py-2.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
                >
                  <option value="overall_experience">Overall Experience</option>
                  <option value="food_quality">Food Quality & Taste</option>
                  <option value="service_speed">Service Speed</option>
                  <option value="staff_behaviour">Staff Behaviour</option>
                  <option value="portion_size">Portion Size</option>
                  <option value="ambience">Ambience</option>
                  <option value="cleanliness">Cleanliness</option>
                  <option value="pricing">Pricing</option>
                </select>
              </div>

              <div>
                <label htmlFor="pub-text" className="block text-xs font-medium mb-1">
                  Tell us more (English, Telugu, or Hindi welcome)
                </label>
                <textarea
                  id="pub-text"
                  rows={3}
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                  placeholder="Share any dish comments or suggestions…"
                  className="w-full px-3 py-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-page)] text-sm"
                />
              </div>

              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => submit(true)}
                  className="px-4 py-2.5 rounded-xl border border-[var(--border-subtle)] text-xs font-medium"
                >
                  Skip
                </button>
                <button
                  type="button"
                  onClick={() => submit(false)}
                  className="flex-1 py-2.5 rounded-xl bg-[#0F766E] text-white text-sm font-semibold"
                >
                  Submit Feedback
                </button>
              </div>
            </div>
          )
        )}
      </main>
    </div>
  );
}
