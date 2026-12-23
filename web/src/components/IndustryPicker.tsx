import { useState } from 'react'
import { Check, ChevronDown } from 'lucide-react'
import { INDUSTRIES, useSetIndustry } from '../api'
import { cx, useToast } from '../ui'

export function IndustryPicker({ industry, employerIndustry, decidedBy, employerId }: { industry: string | null; employerIndustry: string | null; decidedBy: string | null; employerId?: number | null }) {
  const [open, setOpen] = useState(false)
  const set = useSetIndustry()
  const toast = useToast()
  if (!employerId) return null
  const client = !!industry && !!employerIndustry && industry !== employerIndustry
  const choose = (value: string) => {
    setOpen(false)
    if (value === employerIndustry && decidedBy === 'you') return
    set.mutate(
      { employerId, industry: value },
      {
        onSuccess: (r) => toast(`Industry set to ${INDUSTRIES[value]} (${r.jobs} ${r.jobs === 1 ? 'job' : 'jobs'} changed)`, { tone: 'ok' }),
        onError: (e) => toast(e.message, { tone: 'danger' }),
      },
    )
  }
  return (
    <div className="relative inline-block" onBlur={(e) => !e.currentTarget.contains(e.relatedTarget as Node) && setOpen(false)}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        title={client ? `The client's industry, from the posting. The company itself: ${INDUSTRIES[employerIndustry!]}. Click to correct the company's.` : 'What the company does. Click to correct it.'}
        className={cx(
          'inline-flex h-7 items-center gap-1 rounded-sm border px-2.5 text-[13px] font-medium whitespace-nowrap transition-colors',
          industry ? 'border-line-strong bg-surface text-muted hover:border-ink hover:text-ink' : 'border-dashed border-line-strong text-faint hover:border-ink hover:text-ink',
        )}
      >
        {industry ? INDUSTRIES[industry] ?? industry : 'Industry not known yet'}
        {client && <span className="text-[10px] font-semibold tracking-wide uppercase opacity-70">· client</span>}
        {decidedBy === 'you' && !client && <span className="text-[10px] font-semibold tracking-wide uppercase opacity-70">· you</span>}
        <ChevronDown className="size-3.5" />
      </button>
      {open && (
        <div tabIndex={-1} className="absolute top-full left-0 z-30 mt-1 w-64 animate-fade-in rounded-sm bg-surface py-1 shadow-pop">
          <div className="max-h-80 overflow-y-auto">
            {Object.entries(INDUSTRIES).map(([value, label]) => (
              <button key={value} type="button" onClick={() => choose(value)} className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-sm text-ink hover:bg-sunk">
                <Check className={cx('size-4 shrink-0', value === employerIndustry ? 'text-accent' : 'invisible')} />
                {label}
              </button>
            ))}
          </div>
          <p className="border-t border-line px-3 py-2 text-xs text-faint">The company's industry: applies to all its jobs and is kept from now on.</p>
        </div>
      )}
    </div>
  )
}
