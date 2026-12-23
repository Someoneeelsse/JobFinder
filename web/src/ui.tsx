import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from 'react'
import { Check, Loader2, X } from 'lucide-react'
import type { Label, Verdict } from './api'

export const cx = (...classes: (string | false | null | undefined)[]) => classes.filter(Boolean).join(' ')


type Variant = 'primary' | 'solid' | 'secondary' | 'ghost' | 'danger' | 'quiet'
type Size = 'sm' | 'md' | 'lg'

const variants: Record<Variant, string> = {
  primary: 'bg-accent text-white hover:bg-accent-strong',
  solid: 'bg-ink text-paper hover:bg-accent',
  secondary: 'border border-line-strong bg-surface text-ink hover:border-ink',
  ghost: 'text-muted hover:bg-hover hover:text-ink',
  quiet: 'bg-sunk text-ink hover:bg-line',
  danger: 'bg-danger text-white hover:bg-ink',
}
const sizes: Record<Size, string> = {
  sm: 'h-8 gap-1.5 px-3 text-[13px]',
  md: 'h-10 gap-2 px-4 text-sm',
  lg: 'h-12 gap-2.5 px-6 text-[15px]',
}

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant
  size?: Size
  icon?: ReactNode
  loading?: boolean
}

export function Button({ variant = 'secondary', size = 'md', icon, loading, disabled, className, children, type = 'button', ...rest }: ButtonProps) {
  return (
    <button
      type={type}
      disabled={disabled || loading}
      className={cx(
        'inline-flex shrink-0 items-center justify-center rounded-sm font-semibold whitespace-nowrap transition-colors duration-150',
        'disabled:pointer-events-none disabled:opacity-40',
        variants[variant],
        sizes[size],
        className,
      )}
      {...rest}
    >
      {loading ? <Loader2 className="size-4 animate-spin" /> : icon}
      {children}
    </button>
  )
}

export function IconButton({ label, className, children, active, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { label: string; active?: boolean }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className={cx(
        'inline-flex size-9 shrink-0 items-center justify-center rounded-sm transition-colors',
        active ? 'bg-ink text-paper' : 'text-muted hover:bg-hover hover:text-ink',
        className,
      )}
      {...rest}
    >
      {children}
    </button>
  )
}

export function LinkButton({ href, variant = 'secondary', size = 'md', icon, children, className }: { href: string; variant?: Variant; size?: Size; icon?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className={cx('inline-flex shrink-0 items-center justify-center rounded-sm font-semibold whitespace-nowrap transition-colors', variants[variant], sizes[size], className)}
    >
      {icon}
      {children}
    </a>
  )
}


type Tone = 'neutral' | 'ok' | 'warning' | 'danger' | 'accent' | 'solid' | 'outline'
const tones: Record<Tone, string> = {
  neutral: 'bg-sunk text-muted',
  ok: 'bg-ok-soft text-ok',
  warning: 'bg-warn-soft text-warn',
  danger: 'bg-danger-soft text-danger',
  accent: 'bg-accent-soft text-accent-ink',
  solid: 'bg-ink text-paper',
  outline: 'border border-line-strong text-muted',
}

export function Badge({ tone = 'neutral', icon, children, className, title }: { tone?: Tone; icon?: ReactNode; children: ReactNode; className?: string; title?: string }) {
  return (
    <span title={title} className={cx('inline-flex h-6 items-center gap-1 rounded-sm px-2 text-xs font-medium whitespace-nowrap', tones[tone], className)}>
      {icon}
      {children}
    </span>
  )
}

export function SkillChip({ name, have, size = 'sm' }: { name: string; have: boolean; size?: 'sm' | 'md' }) {
  return (
    <span
      title={have ? 'You have this' : 'Not in your profile'}
      className={cx(
        'inline-flex items-center gap-1 rounded-sm whitespace-nowrap',
        size === 'md' ? 'h-7 px-2.5 text-[13px]' : 'h-6 px-2 text-xs',
        have ? 'bg-ink text-paper' : 'border border-dashed border-line-strong text-muted',
      )}
    >
      {have ? <Check className="size-3" strokeWidth={3} /> : <X className="size-3 text-faint" strokeWidth={2.5} />}
      {name}
    </span>
  )
}

export function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="inline-flex h-5 min-w-5 items-center justify-center rounded-sm border border-line-strong bg-surface px-1 font-mono text-[10px] text-muted">{children}</kbd>
}

export const verdictLabel: Record<Verdict, string> = { strong: 'Strong match', good: 'Good match', maybe: 'Maybe', poor: 'Poor match' }
const verdictStyle: Record<Verdict, string> = {
  strong: 'bg-accent text-white',
  good: 'bg-ink text-paper',
  maybe: 'bg-sunk text-ink',
  poor: 'text-faint border border-line',
}

const labelStyle: Record<Label, string> = {
  strong_apply: 'bg-accent text-white',
  apply: 'bg-ink text-paper',
  reach: 'border border-ink text-ink',
  skip: 'border border-line text-faint',
}
export const labelText: Record<Label, string> = { strong_apply: 'Strongly apply', apply: 'Apply', reach: 'Reach', skip: 'Skip' }

export function LabelTag({ label, className }: { label: Label; className?: string }) {
  return <span className={cx('inline-flex h-6 items-center rounded-sm px-2 text-[11px] font-bold tracking-[0.06em] whitespace-nowrap uppercase', labelStyle[label], className)}>{labelText[label]}</span>
}

export function ScoreTile({ score, verdict, stale, size = 'md' }: { score: number | null; verdict: Verdict | null; stale?: boolean; size?: 'sm' | 'md' | 'lg' }) {
  const box = size === 'lg' ? 'size-20 text-[34px]' : size === 'sm' ? 'size-9 text-[15px]' : 'size-12 text-xl'
  if (score === null || verdict === null) {
    return (
      <div title="Not read by the AI yet" className={cx('flex shrink-0 items-center justify-center rounded-sm border border-dashed border-line-strong font-display text-faint', box)}>
        –
      </div>
    )
  }
  return (
    <div
      title={stale ? 'Outdated: read again for an up-to-date score' : verdictLabel[verdict]}
      className={cx('tabular flex shrink-0 items-center justify-center rounded-sm font-display font-bold tracking-tight', box, verdictStyle[verdict], stale && 'opacity-35')}
    >
      {score}
    </div>
  )
}

export function ProgressBar({ done, total, className }: { done: number; total: number; className?: string }) {
  const indeterminate = total <= 0
  return (
    <div className={cx('relative h-1 w-full overflow-hidden bg-line', className)}>
      {indeterminate ? (
        <div className="absolute inset-y-0 w-2/5 bg-accent" style={{ animation: 'progress-run 1.1s ease-in-out infinite' }} />
      ) : (
        <div className="h-full bg-accent transition-[width] duration-300" style={{ width: `${(done / total) * 100}%` }} />
      )}
    </div>
  )
}


const box =
  'w-full min-w-0 rounded-sm border border-line-strong bg-surface px-3 text-sm text-ink outline-none transition-colors ' +
  'placeholder:text-faint hover:border-muted focus:border-ink focus:ring-2 focus:ring-accent/20 disabled:opacity-50'

export function Field({ label, hint, children, className }: { label?: ReactNode; hint?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <label className={cx('flex min-w-0 flex-col gap-1.5', className)}>
      {label && <span className="text-[13px] font-medium text-ink">{label}</span>}
      {children}
      {hint && <span className="text-xs text-faint">{hint}</span>}
    </label>
  )
}

export function Input({ className, ...rest }: InputHTMLAttributes<HTMLInputElement>) {
  return <input className={cx(box, 'h-10', className)} {...rest} />
}

export function TextArea({ className, ...rest }: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea className={cx(box, 'resize-y py-2.5 leading-relaxed', className)} {...rest} />
}

export function Select({ className, children, ...rest }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select className={cx(box, 'h-10 cursor-pointer pr-8', className)} {...rest}>
      {children}
    </select>
  )
}

export function Checkbox({ checked, onChange, label, count, className }: { checked: boolean; onChange: (checked: boolean) => void; label?: ReactNode; count?: number; className?: string }) {
  return (
    <label className={cx('group flex cursor-pointer items-center gap-2.5 py-1 text-sm select-none', className)}>
      <span
        className={cx(
          'flex size-4 shrink-0 items-center justify-center rounded-sm border transition-colors',
          checked ? 'border-ink bg-ink text-paper' : 'border-line-strong bg-surface group-hover:border-ink',
        )}
      >
        {checked && <Check className="size-3" strokeWidth={3} />}
      </span>
      <input type="checkbox" className="sr-only" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      {label && <span className={cx('min-w-0 flex-1 truncate', checked ? 'text-ink' : 'text-text')}>{label}</span>}
      {count !== undefined && <span className="tabular text-xs text-faint">{count.toLocaleString('en-US')}</span>}
    </label>
  )
}

export function Toggle({ checked, onChange, label }: { checked: boolean; onChange: (checked: boolean) => void; label: ReactNode }) {
  return (
    <label className="flex cursor-pointer items-center justify-between gap-3 py-1 text-sm select-none">
      <span>{label}</span>
      <span className={cx('relative h-5 w-9 shrink-0 rounded-sm transition-colors', checked ? 'bg-accent' : 'bg-line-strong')}>
        <span className={cx('absolute top-0.5 size-4 rounded-sm bg-white transition-transform', checked ? 'translate-x-4.5' : 'translate-x-0.5')} />
      </span>
      <input type="checkbox" className="sr-only" checked={checked} onChange={(e) => onChange(e.target.checked)} />
    </label>
  )
}

export function Segmented<T extends string | number>({ options, value, onChange, className, size = 'md' }: { options: { value: T; label: ReactNode }[]; value: T; onChange: (value: T) => void; className?: string; size?: 'sm' | 'md' }) {
  return (
    <div role="radiogroup" className={cx('flex rounded-sm border border-line-strong bg-surface p-0.5', className)}>
      {options.map((option) => {
        const active = option.value === value
        return (
          <button
            key={String(option.value)}
            type="button"
            role="radio"
            aria-checked={active}
            onClick={() => onChange(option.value)}
            className={cx(
              'inline-flex min-w-0 flex-1 items-center justify-center gap-1.5 rounded-sm px-2.5 font-medium whitespace-nowrap transition-colors',
              size === 'sm' ? 'h-7 text-xs' : 'h-8 text-[13px]',
              active ? 'bg-ink text-paper' : 'text-muted hover:text-ink',
            )}
          >
            {option.label}
          </button>
        )
      })}
    </div>
  )
}

export function Chip({ active, onClick, children, count }: { active: boolean; onClick: () => void; children: ReactNode; count?: number }) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={cx(
        'inline-flex h-8 items-center gap-1.5 rounded-sm border px-3 text-[13px] font-medium whitespace-nowrap transition-colors',
        active ? 'border-ink bg-ink text-paper' : 'border-line-strong bg-surface text-text hover:border-ink',
      )}
    >
      {children}
      {count !== undefined && <span className={cx('tabular text-xs', active ? 'text-paper/70' : 'text-faint')}>{count.toLocaleString('en-US')}</span>}
    </button>
  )
}


export function Card({ title, actions, children, className, padded = true }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; padded?: boolean }) {
  return (
    <section className={cx('rounded-sm border border-line bg-surface', className)}>
      {(title || actions) && (
        <header className="flex items-center justify-between gap-3 border-b border-line px-5 py-3.5">
          <h2 className="text-[15px] font-semibold">{title}</h2>
          {actions && <div className="flex items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className={padded ? 'p-5' : undefined}>{children}</div>
    </section>
  )
}

export function SectionLabel({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="mb-2 flex items-center justify-between">
      <h3 className="eyebrow">{children}</h3>
      {action}
    </div>
  )
}

export function PageHeader({ eyebrow, title, children, actions }: { eyebrow?: ReactNode; title: ReactNode; children?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="mb-8 flex flex-wrap items-end justify-between gap-x-6 gap-y-4 border-b border-ink pb-6">
      <div className="min-w-0">
        {eyebrow && <div className="eyebrow mb-3">{eyebrow}</div>}
        <h1 className="font-display text-4xl leading-[1.02] font-bold sm:text-5xl">{title}</h1>
        {children && <p className="mt-3 max-w-2xl text-[15px] text-muted">{children}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  )
}

export function Stat({ label, value, sub, accent }: { label: string; value: ReactNode; sub?: ReactNode; accent?: boolean }) {
  return (
    <div className="flex min-w-0 flex-col gap-1 border-l border-line py-1 pl-4 first:border-l-0 first:pl-0">
      <span className="eyebrow">{label}</span>
      <span className={cx('tabular font-display text-[34px] leading-none font-bold tracking-tight', accent ? 'text-accent' : 'text-ink')}>{value}</span>
      {sub && <span className="text-xs text-faint">{sub}</span>}
    </div>
  )
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cx('size-4 animate-spin text-accent', className)} />
}

export function Empty({ icon, title, children, action }: { icon: ReactNode; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex animate-fade-in flex-col items-center justify-center gap-3 px-6 py-16 text-center">
      <div className="flex size-12 items-center justify-center rounded-sm bg-ink text-paper">{icon}</div>
      <div className="font-display text-lg font-semibold text-ink">{title}</div>
      {children && <div className="max-w-sm text-sm leading-relaxed text-muted">{children}</div>}
      {action}
    </div>
  )
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cx('animate-pulse rounded-sm bg-sunk', className)} />
}

function useEscape(open: boolean, onClose: () => void) {
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])
}

export function Drawer({ open, onClose, title, children, width = 'w-[560px]' }: { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; width?: string }) {
  useEscape(open, onClose)
  if (!open) return null
  return (
    <div className="fixed inset-0 z-40 flex justify-end">
      <div className="absolute inset-0 animate-fade-in bg-ink/40" onClick={onClose} />
      <aside className={cx('relative flex h-full max-w-full animate-slide-in flex-col bg-paper shadow-pop', width)}>
        <header className="flex h-16 shrink-0 items-center justify-between gap-3 border-b border-line px-5">
          <h2 className="min-w-0 truncate font-display text-lg font-semibold">{title}</h2>
          <IconButton label="Close" onClick={onClose}>
            <X className="size-5" />
          </IconButton>
        </header>
        <div className="min-h-0 flex-1 overflow-y-auto">{children}</div>
      </aside>
    </div>
  )
}

export function Modal({ open, onClose, title, children, footer }: { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; footer: ReactNode }) {
  useEscape(open, onClose)
  if (!open) return null
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <div className="absolute inset-0 animate-fade-in bg-ink/40" onClick={onClose} />
      <div role="dialog" aria-modal className="relative w-full max-w-md animate-rise rounded-sm bg-surface shadow-pop">
        <header className="px-6 pt-6 font-display text-xl font-bold text-ink">{title}</header>
        <div className="px-6 py-4 text-sm leading-relaxed text-muted">{children}</div>
        <footer className="flex justify-end gap-2 border-t border-line px-6 py-4">{footer}</footer>
      </div>
    </div>
  )
}


interface Toast {
  id: number
  text: ReactNode
  tone: 'ok' | 'danger' | 'neutral'
  action?: { label: string; run: () => void }
}
const ToastContext = createContext<(text: ReactNode, options?: { tone?: Toast['tone']; action?: Toast['action'] }) => void>(() => {})

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])
  const next = useRef(0)
  const show = useCallback((text: ReactNode, options: { tone?: Toast['tone']; action?: Toast['action'] } = {}) => {
    const id = ++next.current
    setToasts((all) => [...all.slice(-3), { id, text, tone: options.tone ?? 'neutral', action: options.action }])
    setTimeout(() => setToasts((all) => all.filter((t) => t.id !== id)), options.action ? 6000 : 3500)
  }, [])
  return (
    <ToastContext.Provider value={show}>
      {children}
      <div className="pointer-events-none fixed bottom-5 left-1/2 z-[60] flex w-[min(92vw,480px)] -translate-x-1/2 flex-col items-center gap-2">
        {toasts.map((toast) => (
          <div
            key={toast.id}
            className={cx(
              'pointer-events-auto flex animate-rise items-center gap-4 rounded-sm px-4 py-3 text-sm shadow-pop',
              toast.tone === 'danger' ? 'bg-danger text-white' : 'bg-ink text-paper',
            )}
          >
            {toast.tone === 'ok' && <span className="size-2 shrink-0 bg-accent" />}
            <span>{toast.text}</span>
            {toast.action && (
              <button
                type="button"
                className="font-semibold text-white underline decoration-accent decoration-2 underline-offset-4"
                onClick={() => {
                  toast.action!.run()
                  setToasts((all) => all.filter((t) => t.id !== toast.id))
                }}
              >
                {toast.action.label}
              </button>
            )}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}

export const useToast = () => useContext(ToastContext)
