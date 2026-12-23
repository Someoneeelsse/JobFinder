import { useMemo, useState, type ReactNode } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { AlertTriangle, Building2, Pause, Play, Plus, RefreshCw, Search, Trash2, Briefcase, Radar, Check, Sparkles } from 'lucide-react'
import {
  useAddCompany,
  useAddFromCatalog,
  useCatalog,
  useCompanies,
  useCompanyAction,
  useScopePreview,
  useScoring,
  useStartFetch,
  type CompanyRow,
} from '../api'
import { ago, duration, number, plural } from '../format'
import { MultiSelectMenu } from '../components/inputs'
import { useScoringRun } from '../components/scoring'
import { CoverageView } from '../components/Coverage'
import { DiscoverView } from '../components/Discover'
import { EmployerTypePicker } from '../components/EmployerTypePicker'
import { BoardFinderView } from '../components/BoardFinder'
import { AiPanel } from '../components/AiPanel'
import { Badge, Button, Checkbox, Drawer, Empty, Field, Input, Modal, PageHeader, Segmented, Select, Skeleton, Stat, Toggle, cx, useToast } from '../ui'

type StatusFilter = 'all' | 'active' | 'paused' | 'issues'
type View = 'list' | 'coverage' | 'discover' | 'boards' | 'ai'
const VIEWS: { id: View; label: string }[] = [
  { id: 'list', label: 'Companies' },
  { id: 'coverage', label: 'Coverage' },
  { id: 'discover', label: 'Discover' },
  { id: 'boards', label: 'Find boards' },
  { id: 'ai', label: 'AI' },
]

const NO_WHITEBOARD = 'Hiring without whiteboards'

export function CompaniesPage() {
  const companies = useCompanies()
  const [query, setQuery] = useState('')
  const [status, setStatus] = useState<StatusFilter>('all')
  const [category, setCategory] = useState<string[]>([])
  const [countries, setCountries] = useState<string[]>([])
  const [noWhiteboard, setNoWhiteboard] = useState(false)
  const [kind, setKind] = useState('')
  const [provider, setProvider] = useState('')
  const [picked, setPicked] = useState<Set<number>>(new Set())
  const [adding, setAdding] = useState(false)
  const [confirmRemove, setConfirmRemove] = useState(false)
  const [scoring, setScoring] = useState(false)
  const action = useCompanyAction()
  const fetchJobs = useStartFetch()
  const toast = useToast()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const view: View = (VIEWS.find((v) => v.id === params.get('view'))?.id ?? 'list') as View
  const setView = (id: View) => setParams(id === 'list' ? {} : { view: id }, { replace: true })

  const all = companies.data?.items ?? []
  const categories = useMemo(() => [...new Set(all.map((c) => c.category))].sort(), [all])
  const shown = useMemo(() => {
    const q = query.trim().toLowerCase()
    return all.filter(
      (c) =>
        (!q || c.name.toLowerCase().includes(q) || c.board_id.toLowerCase().includes(q)) &&
        (!category.length || category.includes(c.category)) &&
        (!countries.length || countries.some((code) => c.jobs_by_country[code])) &&
        (!noWhiteboard || c.source === NO_WHITEBOARD) &&
        (!kind || (kind === 'product' ? !c.employer_type && !c.is_board : !!c.employer_type)) &&
        (!provider || c.provider === provider) &&
        (status === 'all' || (status === 'active' && c.is_active) || (status === 'paused' && !c.is_active) || (status === 'issues' && !!c.last_error)),
    )
  }, [all, query, category, countries, noWhiteboard, provider, status, kind])

  const selected = shown.filter((c) => picked.has(c.id))
  const allShownPicked = shown.length > 0 && selected.length === shown.length
  const toggle = (id: number) => setPicked((s) => (s.has(id) ? new Set([...s].filter((x) => x !== id)) : new Set([...s, id])))
  const ids = selected.map((c) => c.id)

  const act = (kind: 'pause' | 'resume' | 'remove') =>
    action.mutate(
      { ids, action: kind },
      {
        onSuccess: (r) => {
          setPicked(new Set())
          setConfirmRemove(false)
          toast(kind === 'remove' ? `Removed ${plural(r.removed!.companies, 'company', 'companies')} and ${plural(r.removed!.jobs, 'stored job')}` : `${kind === 'pause' ? 'Paused' : 'Resumed'} ${plural(r.changed ?? 0, 'company', 'companies')}`, { tone: 'ok' })
        },
        onError: (e) => toast(e.message, { tone: 'danger' }),
      },
    )

  const active = all.filter((c) => c.is_active).length
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-7xl px-4 pt-10 pb-28 sm:px-8">
        <PageHeader
          eyebrow="For you only"
          title="Admin"
          actions={
            <Button variant="solid" icon={<Plus className="size-4" />} onClick={() => setAdding(true)}>
              Add companies
            </Button>
          }
        >
          Sources, coverage and the AI. Fetch from the command line: <code className="font-mono text-sm">python -m app.cli fetch-all</code>
        </PageHeader>

        <nav className="-mt-4 mb-8 flex gap-1 border-b border-line" aria-label="Companies views">
          {VIEWS.map((v) => (
            <button
              key={v.id}
              type="button"
              onClick={() => setView(v.id)}
              className={cx(
                'relative px-3 pb-3 text-[15px] font-semibold transition-colors',
                view === v.id ? 'text-ink after:absolute after:inset-x-3 after:-bottom-px after:h-[3px] after:bg-accent' : 'text-muted hover:text-ink',
              )}
            >
              {v.label}
            </button>
          ))}
        </nav>

        {view === 'coverage' && <CoverageView onDiscover={() => setView('discover')} />}
        {view === 'discover' && <DiscoverView onAddBoard={() => setAdding(true)} />}
        {view === 'boards' && <BoardFinderView />}
        {view === 'ai' && <AiPanel />}
        {view === 'list' && (
        <>
        <div className="mb-10 grid grid-cols-2 gap-y-6 sm:grid-cols-4">
          <Stat label="Following" value={number(active)} sub={`${number(all.length - active)} paused`} accent />
          <Stat label="Open jobs" value={number(all.reduce((n, c) => n + (c.is_active ? c.open_jobs : 0), 0))} />
          <Stat label="Hiring now" value={number(all.filter((c) => c.is_active && c.open_jobs > 0).length)} sub="companies with open jobs" />
          <Stat label="With warnings" value={number(all.filter((c) => c.last_error).length)} sub="last fetch had a problem" />
        </div>

        <section className="border border-line bg-surface">
          <div className="flex flex-wrap items-end gap-3 border-b border-line px-4 py-4 sm:px-5">
            <div className="relative min-w-52 flex-1">
              <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-faint" />
              <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Company or board id" className="pl-9" aria-label="Search companies" />
            </div>
            <Field label="Hiring in" className="w-full sm:w-52">
              <MultiSelectMenu
                label="Countries"
                allLabel="Any country"
                options={(companies.data?.countries ?? []).map((c) => ({ value: c.code, label: `${c.flag} ${c.label} · ${c.companies}` }))}
                value={countries}
                onChange={setCountries}
              />
            </Field>
            <Field label="Industry" className="w-full sm:w-48">
              <MultiSelectMenu label="Industries" allLabel="All industries" options={categories} value={category} onChange={setCategory} />
            </Field>
            <Field label="Type" className="w-full sm:w-44">
              <Select value={kind} onChange={(e) => setKind(e.target.value)}>
                <option value="">All</option>
                <option value="product">Direct employers</option>
                <option value="consultancy">Consultancies</option>
              </Select>
            </Field>
            <Field label="Job system" className="w-full sm:w-36">
              <Select value={provider} onChange={(e) => setProvider(e.target.value)}>
                <option value="">All</option>
                {(companies.data?.providers ?? []).map((p) => (
                  <option key={p}>{p}</option>
                ))}
              </Select>
            </Field>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-4 py-3 sm:px-5">
            <Segmented
              className="w-full sm:w-72"
              options={[{ value: 'all', label: 'All' }, { value: 'active', label: 'Active' }, { value: 'paused', label: 'Paused' }, { value: 'issues', label: 'Issues' }]}
              value={status}
              onChange={setStatus}
            />
            <div className="w-full sm:w-64">
              <Toggle checked={noWhiteboard} onChange={setNoWhiteboard} label="No-whiteboard interviews" />
            </div>
          </div>

          {companies.isPending ? (
            <div className="space-y-2 p-5">
              {Array.from({ length: 8 }, (_, i) => (
                <Skeleton key={i} className="h-10" />
              ))}
            </div>
          ) : shown.length === 0 ? (
            <Empty icon={<Building2 className="size-5" />} title="No companies match">
              Change the filters, or add companies.
            </Empty>
          ) : (
            <div className="max-h-[calc(100vh-300px)] min-h-80 overflow-auto">
              <table className="w-full min-w-[900px] border-collapse text-sm">
                <thead className="sticky top-0 z-10 bg-surface">
                  <tr className="border-b border-ink text-left">
                    <th className="w-12 py-3 pl-5">
                      <Checkbox checked={allShownPicked} onChange={(on) => setPicked(on ? new Set(shown.map((c) => c.id)) : new Set())} />
                    </th>
                    <Th>Company</Th>
                    <Th>Industry</Th>
                    <Th>Type</Th>
                    <Th>System</Th>
                    <Th right>{countries.length ? `Jobs in ${countries.length === 1 ? countries[0] : 'chosen'}` : 'Open jobs'}</Th>
                    <Th>Last fetch</Th>
                    <Th>Status</Th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((c) => (
                    <CompanyTableRow key={c.id} company={c} countries={countries} picked={picked.has(c.id)} onToggle={() => toggle(c.id)} />
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <div className="flex items-center justify-between border-t border-line px-5 py-3 text-xs text-faint">
            <span>
              {number(shown.length)} of {number(all.length)} shown
            </span>
            {shown.length > 0 && !allShownPicked && (
              <button type="button" className="font-semibold text-accent hover:underline" onClick={() => setPicked(new Set(shown.map((c) => c.id)))}>
                Select all {number(shown.length)} shown
              </button>
            )}
          </div>
        </section>
        </>
        )}
      </div>

      {view === 'list' && selected.length > 0 && (
        <div className="fixed inset-x-0 bottom-6 z-30 flex justify-center px-4">
          <div className="flex max-w-full animate-rise items-center gap-1 overflow-x-auto bg-ink py-1.5 pr-1.5 pl-5 text-paper shadow-pop">
            <span className="mr-3 shrink-0 text-sm font-semibold">{plural(selected.length, 'company', 'companies')}</span>
            <BarButton icon={<RefreshCw className="size-4" />} onClick={() => fetchJobs.mutate(ids, { onSuccess: () => toast('Fetching started'), onError: (e) => toast(e.message, { tone: 'danger' }) })}>Fetch</BarButton>
            <BarButton icon={<Sparkles className="size-4" />} onClick={() => setScoring(true)}>Read jobs</BarButton>
            <BarButton icon={<Briefcase className="size-4" />} onClick={() => navigate(`/jobs?companies=${ids.join(',')}`)}>Jobs</BarButton>
            <BarButton icon={<Pause className="size-4" />} onClick={() => act('pause')}>Pause</BarButton>
            <BarButton icon={<Play className="size-4" />} onClick={() => act('resume')}>Resume</BarButton>
            <BarButton icon={<Trash2 className="size-4" />} danger onClick={() => setConfirmRemove(true)}>Remove</BarButton>
            <button type="button" className="ml-2 shrink-0 px-2 text-xs text-paper/60 hover:text-paper" onClick={() => setPicked(new Set())}>
              Clear
            </button>
          </div>
        </div>
      )}

      <Modal
        open={confirmRemove}
        onClose={() => setConfirmRemove(false)}
        title={`Remove ${plural(selected.length, 'company', 'companies')}?`}
        footer={
          <>
            <Button variant="ghost" onClick={() => setConfirmRemove(false)}>
              Cancel
            </Button>
            <Button variant="danger" icon={<Trash2 className="size-4" />} loading={action.isPending} onClick={() => act('remove')}>
              Remove
            </Button>
          </>
        }
      >
        This deletes them and their <b className="text-ink">{number(selected.reduce((n, c) => n + c.open_jobs, 0))}</b> open jobs, including scores and marks. It can't be undone. To keep the jobs, pause them instead.
        <div className="mt-2 text-xs text-faint">{selected.slice(0, 12).map((c) => c.name).join(', ')}{selected.length > 12 && ` and ${selected.length - 12} more`}</div>
      </Modal>

      <AddCompaniesDrawer open={adding} onClose={() => setAdding(false)} />
      {scoring && <ScoreCompaniesModal companies={selected} pageCountries={countries} onClose={() => setScoring(false)} />}
    </div>
  )
}

function Th({ children, right }: { children: ReactNode; right?: boolean }) {
  return <th className={cx('eyebrow py-3 pr-4 font-semibold', right && 'text-right')}>{children}</th>
}

function CompanyTableRow({ company: c, countries, picked, onToggle }: { company: CompanyRow; countries: string[]; picked: boolean; onToggle: () => void }) {
  const inChosen = countries.reduce((n, code) => n + (c.jobs_by_country[code] ?? 0), 0)
  return (
    <tr className={cx('border-b border-line transition-colors', picked ? 'bg-accent-soft' : 'hover:bg-paper', !c.is_active && 'text-faint')}>
      <td className="py-2.5 pl-5">
        <Checkbox checked={picked} onChange={onToggle} />
      </td>
      <td className="max-w-80 py-2.5 pr-4">
        <div className="flex min-w-0 items-center gap-2">
          <span className={cx('truncate font-semibold', c.is_active ? 'text-ink' : 'text-faint')}>{c.name}</span>
          {c.source === NO_WHITEBOARD && (
            <Badge tone="accent" className="h-5 shrink-0 text-[11px]" title="From the Hiring without whiteboards list: the interview has no whiteboard puzzles">
              No whiteboard
            </Badge>
          )}
        </div>
        {c.notes && <div className="truncate text-xs text-faint" title={c.notes}>{c.notes}</div>}
      </td>
      <td className="py-2.5 pr-4 text-[13px] text-muted">{c.category}</td>
      <td className="py-2.5 pr-4">
        {c.is_board ? (
          <span className="text-xs text-faint">Job board</span>
        ) : (
          <EmployerTypePicker compact type={c.employer_type} decidedBy={c.employer_decided_by} companyId={c.id} />
        )}
      </td>
      <td className="py-2.5 pr-4">
        <span className="font-mono text-xs text-muted">{c.provider}</span>
      </td>
      <td className="tabular py-2.5 pr-4 text-right font-display text-[15px] font-bold whitespace-nowrap">
        {countries.length ? (
          <>
            {number(inChosen)} <span className="font-sans text-xs font-normal text-faint">/ {number(c.open_jobs)}</span>
          </>
        ) : c.open_jobs ? (
          number(c.open_jobs)
        ) : (
          <span className="font-normal text-faint">0</span>
        )}
      </td>
      <td className="py-2.5 pr-4 text-[13px] whitespace-nowrap text-muted">{ago(c.last_fetched_at)}</td>
      <td className="py-2.5 pr-5">
        {c.last_error ? (
          <Badge tone="warning" icon={<AlertTriangle className="size-3" />} title={c.last_error} className="max-w-56">
            <span className="truncate">{c.last_error}</span>
          </Badge>
        ) : c.is_active ? (
          <span className="inline-flex items-center gap-1.5 text-[13px] text-ok">
            <span className="size-1.5 bg-ok" /> Active
          </span>
        ) : (
          <span className="text-[13px] text-faint">Paused</span>
        )}
      </td>
    </tr>
  )
}

function BarButton({ icon, children, onClick, danger }: { icon: ReactNode; children: string; onClick: () => void; danger?: boolean }) {
  return (
    <button type="button" onClick={onClick} className={cx('inline-flex h-9 shrink-0 items-center gap-2 rounded-sm px-3 text-sm font-medium transition-colors', danger ? 'text-[#ff8a80] hover:bg-danger hover:text-white' : 'hover:bg-paper/15')}>
      {icon}
      {children}
    </button>
  )
}


function AddCompaniesDrawer({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [tab, setTab] = useState<'any' | 'catalog'>('any')
  return (
    <Drawer open={open} onClose={onClose} title="Add companies">
      <div className="border-b border-line px-5 py-4">
        <Segmented options={[{ value: 'any', label: 'Any company' }, { value: 'catalog', label: 'From the catalog' }]} value={tab} onChange={setTab} />
      </div>
      <div className="p-5">{tab === 'any' ? <AddAny /> : <AddFromCatalog />}</div>
    </Drawer>
  )
}

function AddAny() {
  const [name, setName] = useState('')
  const [advanced, setAdvanced] = useState(false)
  const [provider, setProvider] = useState('')
  const [boardId, setBoardId] = useState('')
  const add = useAddCompany()
  const providers = useCompanies().data?.providers ?? []
  const toast = useToast()
  const submit = () =>
    add.mutate(
      { name, provider: advanced && provider ? provider : null, board_id: advanced ? boardId : null },
      {
        onSuccess: (r) => {
          toast(`Added ${r.name} (${r.provider})`, { tone: 'ok' })
          setName('')
          setBoardId('')
        },
      },
    )
  return (
    <form
      className="flex flex-col gap-5"
      onSubmit={(e) => {
        e.preventDefault()
        submit()
      }}
    >
      <p className="text-sm leading-relaxed text-muted">Type a company name and its Greenhouse, Lever or Ashby board is found automatically, or paste a careers page URL (Workday too).</p>
      <Field label="Company name or careers URL">
        <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Grafana Labs" autoFocus />
      </Field>
      <button type="button" className="self-start text-sm font-semibold text-accent hover:underline" onClick={() => setAdvanced((v) => !v)}>
        {advanced ? 'Hide' : 'Choose the job system yourself'}
      </button>
      {advanced && (
        <div className="grid animate-fade-in gap-4 sm:grid-cols-2">
          <Field label="Job system">
            <Select value={provider} onChange={(e) => setProvider(e.target.value)}>
              <option value="">Auto-detect</option>
              {providers.map((p) => (
                <option key={p}>{p}</option>
              ))}
            </Select>
          </Field>
          <Field label="Board id" hint="Slug, or Workday tenant.wdN/site">
            <Input value={boardId} onChange={(e) => setBoardId(e.target.value)} />
          </Field>
        </div>
      )}
      {add.isError && (
        <p className="flex gap-2 bg-danger-soft px-3 py-2 text-sm text-danger">
          <AlertTriangle className="mt-0.5 size-4 shrink-0" />
          {add.error.message}
        </p>
      )}
      <Button type="submit" variant="solid" icon={<Radar className="size-4" />} loading={add.isPending} disabled={!name.trim()}>
        {add.isPending ? 'Looking for the job board…' : 'Find and add'}
      </Button>
    </form>
  )
}

function AddFromCatalog() {
  const catalog = useCatalog()
  const add = useAddFromCatalog()
  const toast = useToast()
  const [category, setCategory] = useState('')
  const [chosen, setChosen] = useState<Set<string>>(new Set())
  const items = (catalog.data?.items ?? []).filter((k) => !category || k.category === category)
  if (catalog.isPending) return <Skeleton className="h-60" />
  if (!catalog.data?.items.length) {
    return (
      <Empty icon={<Check className="size-5" />} title="You follow the whole catalog">
        Add any other company with the first tab.
      </Empty>
    )
  }
  const names = chosen.size ? [...chosen] : items.map((k) => k.name)
  return (
    <div className="flex flex-col gap-4">
      <Field label="Industry">
        <Select value={category} onChange={(e) => setCategory(e.target.value)}>
          <option value="">All ({catalog.data.items.length})</option>
          {catalog.data.categories.map((c) => (
            <option key={c}>{c}</option>
          ))}
        </Select>
      </Field>
      <div className="max-h-[55vh] overflow-y-auto border border-line bg-surface px-3 py-1">
        {items.map((k) => (
          <Checkbox
            key={k.name}
            checked={chosen.has(k.name)}
            onChange={() => setChosen((s) => (s.has(k.name) ? new Set([...s].filter((n) => n !== k.name)) : new Set([...s, k.name])))}
            label={
              <span>
                {k.name} <span className="text-xs text-faint">· {k.category}</span>
              </span>
            }
          />
        ))}
      </div>
      <Button
        variant="solid"
        icon={<Plus className="size-4" />}
        loading={add.isPending}
        onClick={() =>
          add.mutate(names, {
            onSuccess: (r) => {
              setChosen(new Set())
              toast(`Added ${plural(r.added, 'company', 'companies')}`, { tone: 'ok' })
            },
          })
        }
      >
        {chosen.size ? `Add ${plural(chosen.size, 'company', 'companies')}` : `Add all ${number(items.length)} shown`}
      </Button>
    </div>
  )
}


function ScoreCompaniesModal({ companies, pageCountries, onClose }: { companies: CompanyRow[]; pageCountries: string[]; onClose: () => void }) {
  const search = useScoring().data?.search
  const [inCountries, setInCountries] = useState(true)
  const [inFields, setInFields] = useState(true)
  const { run, starting } = useScoringRun()
  const countries = pageCountries.length ? pageCountries : (search?.countries ?? [])
  const fields = search?.fields ?? []
  const scope = {
    companies: companies.map((c) => c.id),
    countries: inCountries ? countries : [],
    fields: inFields ? fields : [],
  }
  const preview = useScopePreview(scope).data
  const names = companies.slice(0, 6).map((c) => c.name).join(', ') + (companies.length > 6 ? ` and ${companies.length - 6} more` : '')
  return (
    <Modal
      open
      onClose={onClose}
      title={`Read jobs at ${plural(companies.length, 'company', 'companies')}`}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            variant="primary"
            icon={<Sparkles className="size-4" />}
            loading={starting}
            disabled={!preview?.pending}
            onClick={() => {
              run({ scope })
              onClose()
            }}
          >
            {preview?.pending ? `Read ${number(preview.pending)}` : 'Nothing to read'}
          </Button>
        </>
      }
    >
      <p className="mb-4 text-xs text-faint">{names}</p>
      <div className="flex flex-col gap-1 border border-line px-3 py-2 text-text">
        {countries.length > 0 && (
          <Toggle checked={inCountries} onChange={setInCountries} label={<span>Only jobs in {countries.join(', ')} <span className="text-faint">({pageCountries.length ? 'your filter' : 'your profile'})</span></span>} />
        )}
        {fields.length > 0 && <Toggle checked={inFields} onChange={setInFields} label={<span>Only my fields of work <span className="text-faint">({fields.length})</span></span>} />}
        {!countries.length && !fields.length && <span className="py-1 text-sm text-muted">All their open jobs (your profile doesn't limit countries or fields).</span>}
      </div>
      <div className="mt-5 grid grid-cols-3">
        <Stat label="Jobs" value={preview ? number(preview.jobs) : '…'} />
        <Stat label="To read" value={preview ? number(preview.pending) : '…'} accent />
        <Stat label="About" value={preview?.pending ? duration(preview.estimate_seconds) : '—'} />
      </div>
      <p className="mt-4 text-xs">Jobs the AI has already read are skipped, and so are dismissed ones.</p>
    </Modal>
  )
}
