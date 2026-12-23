import { useMemo, useRef, useState, type KeyboardEvent } from 'react'
import { ChevronDown, Plus, X } from 'lucide-react'
import { Checkbox, cx } from '../ui'

const shell =
  'flex min-h-10 cursor-text flex-wrap items-center gap-1.5 rounded-sm border border-line-strong bg-surface px-2 py-1.5 transition-colors ' +
  'hover:border-muted focus-within:border-ink focus-within:ring-2 focus-within:ring-accent/20'

export function TagInput({ value, onChange, placeholder, tone = 'neutral' }: { value: string[]; onChange: (value: string[]) => void; placeholder?: string; tone?: 'neutral' | 'accent' }) {
  const [draft, setDraft] = useState('')
  const input = useRef<HTMLInputElement>(null)
  const add = (text: string) => {
    const items = text.split(/[,\n]/).map((s) => s.trim()).filter(Boolean)
    const fresh = items.filter((item) => !value.some((v) => v.toLowerCase() === item.toLowerCase()))
    if (fresh.length) onChange([...value, ...fresh])
    setDraft('')
  }
  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if ((e.key === 'Enter' || e.key === ',') && draft.trim()) {
      e.preventDefault()
      add(draft)
    } else if (e.key === 'Backspace' && !draft && value.length) onChange(value.slice(0, -1))
  }
  return (
    <div onClick={() => input.current?.focus()} className={shell}>
      {value.map((item, i) => (
        <span key={`${item}-${i}`} className={cx('inline-flex h-7 items-center gap-1 rounded-sm pr-1 pl-2.5 text-[13px]', tone === 'accent' ? 'bg-ink text-paper' : 'bg-sunk text-ink')}>
          {item}
          <button type="button" aria-label={`Remove ${item}`} className={cx('rounded-sm p-0.5', tone === 'accent' ? 'text-paper/60 hover:text-paper' : 'text-faint hover:text-ink')} onClick={() => onChange(value.filter((_, j) => j !== i))}>
            <X className="size-3.5" />
          </button>
        </span>
      ))}
      <input
        ref={input}
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={onKey}
        onBlur={() => draft.trim() && add(draft)}
        onPaste={(e) => {
          const text = e.clipboardData.getData('text')
          if (/[,\n]/.test(text)) {
            e.preventDefault()
            add(text)
          }
        }}
        placeholder={value.length ? '' : placeholder}
        className="h-7 min-w-28 flex-1 bg-transparent px-1 text-sm text-ink outline-none placeholder:text-faint"
      />
    </div>
  )
}

export function MultiPicker({ options, value, onChange, placeholder }: { options: { value: string; label: string; prefix?: string }[]; value: string[]; onChange: (value: string[]) => void; placeholder?: string }) {
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const byValue = useMemo(() => new Map(options.map((o) => [o.value, o])), [options])
  const matches = useMemo(() => {
    const q = query.trim().toLowerCase()
    return options.filter((o) => !value.includes(o.value) && (!q || o.label.toLowerCase().includes(q) || o.value.toLowerCase() === q)).slice(0, 8)
  }, [options, value, query])
  const pick = (v: string) => {
    onChange([...value, v])
    setQuery('')
  }
  return (
    <div className="relative">
      <div className={shell}>
        {value.map((v) => (
          <span key={v} className="inline-flex h-7 items-center gap-1 rounded-sm bg-ink pr-1 pl-2.5 text-[13px] text-paper">
            {byValue.get(v)?.prefix} {byValue.get(v)?.label ?? v}
            <button type="button" aria-label="Remove" className="rounded-sm p-0.5 text-paper/60 hover:text-paper" onClick={() => onChange(value.filter((x) => x !== v))}>
              <X className="size-3.5" />
            </button>
          </span>
        ))}
        <input
          value={query}
          onChange={(e) => {
            setQuery(e.target.value)
            setOpen(true)
          }}
          onFocus={() => setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 120)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && matches[0]) {
              e.preventDefault()
              pick(matches[0].value)
            }
          }}
          placeholder={value.length ? 'Add…' : placeholder}
          className="h-7 min-w-28 flex-1 bg-transparent px-1 text-sm text-ink outline-none placeholder:text-faint"
        />
      </div>
      {open && matches.length > 0 && (
        <ul className="absolute inset-x-0 top-full z-30 mt-1 max-h-64 animate-fade-in overflow-y-auto rounded-sm bg-surface py-1 shadow-pop">
          {matches.map((o) => (
            <li key={o.value}>
              <button type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => pick(o.value)} className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm hover:bg-sunk">
                <span>{o.prefix}</span>
                {o.label}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

export function AddButton({ onClick, children }: { onClick: () => void; children: string }) {
  return (
    <button type="button" onClick={onClick} className="flex h-11 w-full items-center justify-center gap-2 rounded-sm border border-dashed border-line-strong text-sm font-semibold text-ink transition-colors hover:border-ink hover:bg-surface">
      <Plus className="size-4" />
      {children}
    </button>
  )
}

export function MultiSelectMenu({ label, options, value, onChange, allLabel }: { label: string; options: (string | { value: string; label: string })[]; value: string[]; onChange: (value: string[]) => void; allLabel: string }) {
  const [open, setOpen] = useState(false)
  const items = options.map((o) => (typeof o === 'string' ? { value: o, label: o } : o))
  const labelOf = (v: string) => items.find((i) => i.value === v)?.label ?? v
  const summary = value.length === 0 ? allLabel : value.length === 1 ? labelOf(value[0]) : `${value.length} ${label.toLowerCase()}`
  return (
    <div className="relative" onBlur={(e) => !e.currentTarget.contains(e.relatedTarget as Node) && setOpen(false)}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className={cx(
          'flex h-10 w-full items-center justify-between gap-2 rounded-sm border px-3 text-left text-sm transition-colors',
          value.length ? 'border-ink bg-ink text-paper' : 'border-line-strong bg-surface text-ink hover:border-muted',
        )}
      >
        <span className="truncate">{summary}</span>
        <ChevronDown className={cx('size-4 shrink-0 transition-transform', open && 'rotate-180')} />
      </button>
      {open && (
        <div tabIndex={-1} className="absolute top-full left-0 z-30 mt-1 w-72 animate-fade-in rounded-sm bg-surface py-1 shadow-pop">
          <div className="flex justify-between border-b border-line px-3 py-2 text-xs">
            <button type="button" className="font-semibold text-accent hover:underline" onClick={() => onChange(items.map((i) => i.value))}>
              Select all
            </button>
            <button type="button" className="font-semibold text-muted hover:text-ink" onClick={() => onChange([])}>
              Clear
            </button>
          </div>
          <div className="max-h-72 overflow-y-auto px-3 py-1">
            {items.map((option) => (
              <Checkbox key={option.value} checked={value.includes(option.value)} onChange={() => onChange(value.includes(option.value) ? value.filter((v) => v !== option.value) : [...value, option.value])} label={option.label} />
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
