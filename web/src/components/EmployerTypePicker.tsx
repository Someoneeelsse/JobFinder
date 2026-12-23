import { useState } from 'react'
import { Check, ChevronDown } from 'lucide-react'
import { useSetEmployerType, type EmployerType } from '../api'
import { cx, useToast } from '../ui'

const OPTIONS: { value: 'product' | 'consultancy'; label: string; hint: string }[] = [
  { value: 'product', label: 'Direct employer', hint: 'A company hiring for itself' },
  { value: 'consultancy', label: 'Consultancy', hint: 'Not who you’d really work for: outsourcing, body leasing, agencies' },
]

export function EmployerTypePicker({ type, decidedBy, employerId, companyId, compact }: { type: EmployerType | null; decidedBy: string | null; employerId?: number | null; companyId?: number; compact?: boolean }) {
  const [open, setOpen] = useState(false)
  const set = useSetEmployerType()
  const toast = useToast()
  const current = type ? 'consultancy' : 'product'
  const label = OPTIONS.find((o) => o.value === current)!.label
  const choose = (value: 'product' | 'consultancy') => {
    setOpen(false)
    if (value === current && decidedBy === 'you') return
    set.mutate(
      { employerId: employerId ?? undefined, companyId, type: value },
      {
        onSuccess: (r) => toast(`Marked as ${OPTIONS.find((o) => o.value === value)!.label.toLowerCase()} (${r.jobs} ${r.jobs === 1 ? 'job' : 'jobs'})`, { tone: 'ok' }),
        onError: (e) => toast(e.message, { tone: 'danger' }),
      },
    )
  }
  if (!employerId && !companyId) return null
  return (
    <div className="relative inline-block" onBlur={(e) => !e.currentTarget.contains(e.relatedTarget as Node) && setOpen(false)}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        title="Who is hiring? Click to correct it."
        className={cx(
          'inline-flex items-center gap-1 rounded-sm border font-medium whitespace-nowrap transition-colors',
          compact ? 'h-6 px-2 text-xs' : 'h-7 px-2.5 text-[13px]',
          type ? 'border-warn/40 bg-warn-soft text-warn hover:border-warn' : 'border-line-strong bg-surface text-muted hover:border-ink hover:text-ink',
        )}
      >
        {label}
        {decidedBy === 'you' && <span className="text-[10px] font-semibold tracking-wide uppercase opacity-70">· you</span>}
        <ChevronDown className="size-3.5" />
      </button>
      {open && (
        <div tabIndex={-1} className="absolute top-full left-0 z-30 mt-1 w-72 animate-fade-in rounded-sm bg-surface py-1 shadow-pop">
          {OPTIONS.map((o) => (
            <button key={o.value} type="button" onClick={() => choose(o.value)} className="flex w-full items-start gap-2 px-3 py-2 text-left hover:bg-sunk">
              <Check className={cx('mt-0.5 size-4 shrink-0', o.value === current ? 'text-accent' : 'invisible')} />
              <span>
                <span className="block text-sm font-medium text-ink">{o.label}</span>
                <span className="block text-xs text-faint">{o.hint}</span>
              </span>
            </button>
          ))}
          <p className="border-t border-line px-3 py-2 text-xs text-faint">Your choice applies to all its jobs and is kept from now on.</p>
        </div>
      )}
    </div>
  )
}
