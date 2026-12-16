import { useEffect, useId, useRef, type ReactNode } from 'react';
import { X } from 'lucide-react';

interface ModalDialogProps {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  lightDismiss?: boolean;
}

/**
 * Accessible native <dialog> using showModal() with closedby="any"
 * and Safari pointerdown/pointerup fallback.
 */
export function ModalDialog({
  open,
  onClose,
  title,
  children,
  lightDismiss = true,
}: ModalDialogProps) {
  const ref = useRef<HTMLDialogElement | null>(null);
  const titleId = useId();

  useEffect(() => {
    const dlg = ref.current;
    if (!dlg) return;
    if (open && !dlg.open) {
      dlg.showModal();
    } else if (!open && dlg.open) {
      dlg.close();
    }
  }, [open]);

  useEffect(() => {
    const dlg = ref.current;
    if (!dlg || !lightDismiss) return;
    if ('closedBy' in HTMLDialogElement.prototype) return;

    let pressedOutside = false;
    const isOutside = (e: PointerEvent) => {
      const r = dlg.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    const onDown = (e: PointerEvent) => {
      pressedOutside = isOutside(e);
    };
    const onUp = (e: PointerEvent) => {
      if (pressedOutside && isOutside(e)) {
        onClose();
      }
    };
    dlg.addEventListener('pointerdown', onDown);
    dlg.addEventListener('pointerup', onUp);
    return () => {
      dlg.removeEventListener('pointerdown', onDown);
      dlg.removeEventListener('pointerup', onUp);
    };
  }, [lightDismiss, onClose]);

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onClose={() => {
        if (ref.current) ref.current.returnValue = '';
        onClose();
      }}
      {...({ closedby: lightDismiss ? 'any' : 'closerequest' } as Record<string, unknown>)}
    >
      <div className="p-5 sm:p-6">
        <div className="flex items-center justify-between gap-4 border-b border-[var(--border-subtle)] pb-3 mb-4">
          <h1 id={titleId} className="text-lg font-semibold text-[var(--text-primary)] m-0">
            {title}
          </h1>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close dialog"
            className="min-w-9 min-h-9 inline-flex items-center justify-center rounded-lg border border-[var(--border-subtle)] hover:bg-[var(--bg-secondary)] transition"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}
