import { Bookmark, CheckCircle2, EyeOff, MessagesSquare, PartyPopper, XCircle } from 'lucide-react'
import { contractText, type Contract, type EmployerType, type JobBrief, type JobSummary, type Mark } from '../api'
import { ago, isNew } from '../format'
import { Badge, LabelTag, cx } from '../ui'

export function EmployerTag({ type }: { type: EmployerType }) {
  return (
    <Badge tone="warning" title={type === 'consultancy' ? 'A consultancy: you work on client projects (outsourcing, body leasing, software house)' : 'A consultancy: a recruitment agency hiring for a client'}>
      Consultancy
    </Badge>
  )
}

export function ContractTag({ contract }: { contract: Contract }) {
  return (
    <Badge tone="outline" title={contract === 'b2b' ? 'B2B: you invoice as a business' : contract === 'uop' ? 'Umowa o pracę: a regular employment contract' : 'Your choice: umowa o pracę or B2B'}>
      {contractText[contract]}
    </Badge>
  )
}

export const MARK_ICON: Record<Mark, typeof Bookmark> = {
  saved: Bookmark, applied: CheckCircle2, interview: MessagesSquare, offer: PartyPopper, rejected: XCircle, dismissed: EyeOff,
}

const LEVELS: Record<string, string> = {
  intern: 'Intern', junior: 'Junior', mid: 'Mid', senior: 'Senior', staff: 'Staff', principal: 'Principal', manager: 'Manager',
}

export function levelText(brief: JobBrief | null): string | null {
  if (!brief) return null
  const level = LEVELS[brief.seniority]
  const years = brief.min_years ? `${brief.min_years}+ yrs` : null
  return [level, years].filter(Boolean).join(' · ') || null
}

export function remoteText(brief: JobBrief | null, isRemote: boolean): string | null {
  const kind = brief?.remote && brief.remote !== 'unclear' ? brief.remote : isRemote ? 'remote' : null
  if (!kind) return null
  const label = kind[0].toUpperCase() + kind.slice(1)
  return brief?.regions.length && kind === 'remote' ? `${label} · ${brief.regions.join(', ')}` : label
}

export function JobCard({ job, selected, onSelect, onHover, rank, className }: { job: JobSummary; selected?: boolean; onSelect?: () => void; onHover?: () => void; rank?: number; className?: string }) {
  const MarkIcon = job.mark ? MARK_ICON[job.mark] : null
  const label = job.match && !job.match.stale ? job.match.label : null
  const fresh = isNew(job.first_seen_at)
  const salary = job.salary?.split(' · ')[0]
  return (
    <button
      type="button"
      onClick={onSelect}
      onMouseEnter={onHover}
      className={cx(
        'group relative flex w-full gap-4 px-5 py-4 text-left transition-colors',
        selected ? 'bg-surface' : 'hover:bg-surface/70',
        job.mark === 'dismissed' && 'opacity-40',
        className,
      )}
    >
      {selected && <span className="absolute inset-y-0 left-0 w-1 bg-accent" />}
      {rank !== undefined && (
        <span className={cx('tabular w-11 shrink-0 pt-0.5 font-display text-2xl leading-none font-extrabold', rank <= 3 ? 'text-ink' : 'text-line-strong', 'group-hover:text-accent')}>#{rank}</span>
      )}
      <div className="min-w-0 flex-1">
        <div className="flex items-start justify-between gap-3">
          <h3 className={cx('line-clamp-2 font-display text-[16px] leading-snug font-semibold tracking-tight', selected ? 'text-accent-ink' : 'text-ink group-hover:text-accent-ink')}>{job.title}</h3>
          <span className="shrink-0 pt-0.5 text-xs whitespace-nowrap text-faint">
            {ago(job.posted_at ?? job.first_seen_at)}
            {fresh && <span className="font-semibold text-accent"> · New</span>}
          </span>
        </div>
        <div className="mt-0.5 truncate text-[13px] text-muted">
          <span className="font-medium text-text">{job.company}</span>
          {job.location && <> · {job.location}</>}
          {job.also && <span className="text-faint"> · +{job.also.count} more</span>}
          {salary && <span className="text-ok"> · {salary}</span>}
        </div>
        {(label || job.employer_type || job.contract || MarkIcon) && (
          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            {label && label !== 'skip' && <LabelTag label={label} />}
            {job.employer_type && <EmployerTag type={job.employer_type} />}
            {job.contract && <ContractTag contract={job.contract} />}
            {MarkIcon && (
              <span className="ml-auto inline-flex items-center gap-1 text-xs font-semibold text-accent capitalize">
                <MarkIcon className="size-3.5" />
                {job.mark}
              </span>
            )}
          </div>
        )}
      </div>
    </button>
  )
}
