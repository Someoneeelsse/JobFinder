import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { Search, SlidersHorizontal, X } from 'lucide-react'
import { EMPLOYER_GROUPS, INDUSTRIES, contractText, useFacets, type JobFilters } from '../api'
import { Button, Checkbox, Chip, Drawer, Input, SectionLabel, Segmented, Toggle, cx } from '../ui'
import { fieldLabel } from './fields'

const toggle = <T,>(list: T[], value: T) => (list.includes(value) ? list.filter((v) => v !== value) : [...list, value])

type Update = (changes: Partial<JobFilters>) => void

export function FilterBar({ filters, update, clear, active, hasProfile, right }: { filters: JobFilters; update: Update; clear: () => void; active: boolean; hasProfile: boolean; right?: ReactNode }) {
  const [text, setText] = useState(filters.text)
  const [open, setOpen] = useState(false)

  useEffect(() => setText(filters.text), [filters.text])
  useEffect(() => {
    if (text === filters.text) return
    const timer = setTimeout(() => update({ text }), 250)
    return () => clearTimeout(timer)
  }, [text, filters.text, update])

  const more = filters.countries.length + filters.fields.length + filters.companies.length + filters.contracts.length + filters.industries.length + (filters.remote ? 1 : 0) + (filters.pays ? 1 : 0) + (filters.posted ? 1 : 0) + (filters.status !== 'all' ? 1 : 0)
  const sorts = hasProfile
    ? [{ value: 'match', label: 'Best match' }, { value: 'newest', label: 'Newest' }, { value: 'salary', label: 'Salary' }]
    : [{ value: 'newest', label: 'Newest' }, { value: 'company', label: 'Company' }, { value: 'salary', label: 'Salary' }]

  return (
    <div className="border-b border-line bg-paper">
      <div className="flex flex-wrap items-center gap-2 px-4 py-3 sm:px-6">
        <div className="relative min-w-52 flex-1">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-faint" />
          <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="Search title, company, team, city" className="h-10 pl-9" aria-label="Search jobs" />
        </div>
        {hasProfile && (
          <Segmented
            className="w-full sm:w-72"
            options={[{ value: 0, label: 'Any score' }, { value: 50, label: '50+' }, { value: 70, label: '70+' }, { value: 85, label: '85+' }]}
            value={filters.minScore}
            onChange={(minScore) => update({ minScore })}
          />
        )}
        <Segmented
          className="w-full sm:w-72"
          options={[{ value: 'all', label: 'All' }, { value: 'direct', label: 'Direct' }, { value: 'consultancy', label: 'Consultancy' }]}
          value={employerChoice(filters.employers)}
          onChange={(choice) => update({ employers: EMPLOYER_GROUPS.find((g) => g.key === choice)?.types ?? [] })}
        />
        <Segmented className="flex-1 sm:w-72 sm:flex-none" options={sorts} value={filters.sort} onChange={(sort) => update({ sort })} />
        <Button variant={more ? 'solid' : 'secondary'} icon={<SlidersHorizontal className="size-4" />} onClick={() => setOpen(true)}>
          Filters{more ? ` · ${more}` : ''}
        </Button>
        {right}
      </div>
      {active && <ActiveFilters filters={filters} update={update} clear={clear} />}
      <FilterDrawer open={open} onClose={() => setOpen(false)} filters={filters} update={update} clear={clear} active={active} />
    </div>
  )
}

function employerChoice(types: string[]): string {
  if (!types.length) return 'all'
  return EMPLOYER_GROUPS.find((g) => g.types.every((t) => types.includes(t)) && types.every((t) => g.types.includes(t)))?.key ?? 'all'
}

function ActiveFilters({ filters, update, clear }: { filters: JobFilters; update: Update; clear: () => void }) {
  const facets = useFacets(filters).data
  const countryName = (code: string) => facets?.countries.find((c) => c.code === code)
  const companyName = (id: number) => facets?.companies.find((c) => c.id === id)?.name ?? `#${id}`
  const chips: { key: string; label: ReactNode; remove: () => void }[] = [
    ...(filters.text ? [{ key: 'q', label: `“${filters.text}”`, remove: () => update({ text: '' }) }] : []),
    ...(filters.minScore ? [{ key: 'min', label: `Score ${filters.minScore}+`, remove: () => update({ minScore: 0 }) }] : []),
    ...(filters.posted ? [{ key: 'posted', label: `Last ${filters.posted === 1 ? '24 h' : `${filters.posted} days`}`, remove: () => update({ posted: 0 }) }] : []),
    ...(filters.remote ? [{ key: 'remote', label: 'Remote', remove: () => update({ remote: false }) }] : []),
    ...(filters.pays ? [{ key: 'pays', label: 'Pays my salary', remove: () => update({ pays: false }) }] : []),
    ...(filters.status !== 'all' ? [{ key: 'status', label: filters.status === 'dismissed' ? 'Hidden' : filters.status === 'mine' ? 'My jobs' : filters.status[0].toUpperCase() + filters.status.slice(1), remove: () => update({ status: 'all' }) }] : []),
    ...filters.fields.map((f) => ({ key: `f-${f}`, label: fieldLabel(f), remove: () => update({ fields: filters.fields.filter((x) => x !== f) }) })),
    ...filters.industries.map((i) => ({ key: `i-${i}`, label: INDUSTRIES[i] ?? i, remove: () => update({ industries: filters.industries.filter((x) => x !== i) }) })),
    ...filters.contracts.map((c) => ({ key: `k-${c}`, label: `${contractText[c as 'uop' | 'b2b'] ?? c} possible`, remove: () => update({ contracts: filters.contracts.filter((x) => x !== c) }) })),
    ...filters.countries.map((c) => ({ key: `c-${c}`, label: `${countryName(c)?.flag ?? ''} ${countryName(c)?.label ?? c}`, remove: () => update({ countries: filters.countries.filter((x) => x !== c) }) })),
    ...filters.companies.map((id) => ({ key: `co-${id}`, label: companyName(id), remove: () => update({ companies: filters.companies.filter((x) => x !== id) }) })),
  ]
  return (
    <div className="flex flex-wrap items-center gap-1.5 px-4 pb-3 sm:px-6">
      {chips.map((chip) => (
        <button key={chip.key} type="button" onClick={chip.remove} className="group inline-flex h-7 items-center gap-1.5 rounded-sm bg-ink pr-1.5 pl-2.5 text-xs font-medium text-paper hover:bg-accent">
          {chip.label}
          <X className="size-3.5 text-paper/60 group-hover:text-paper" />
        </button>
      ))}
      <button type="button" onClick={clear} className="ml-1 text-xs font-semibold text-muted underline-offset-4 hover:text-ink hover:underline">
        Clear all
      </button>
    </div>
  )
}

function FilterDrawer({ open, onClose, filters, update, clear, active }: { open: boolean; onClose: () => void; filters: JobFilters; update: Update; clear: () => void; active: boolean }) {
  const facets = useFacets(filters).data
  const [countryQuery, setCountryQuery] = useState('')
  const [companyQuery, setCompanyQuery] = useState('')
  const [allCountries, setAllCountries] = useState(false)

  const countries = useMemo(() => {
    const all = facets?.countries ?? []
    const q = countryQuery.trim().toLowerCase()
    const matching = q ? all.filter((c) => c.label.toLowerCase().includes(q) || c.code.toLowerCase() === q) : all
    const shown = allCountries || q ? matching : matching.slice(0, 12)
    const picked = all.filter((c) => filters.countries.includes(c.code) && !shown.includes(c))
    return [...picked, ...shown]
  }, [facets, countryQuery, allCountries, filters.countries])

  const companies = useMemo(() => {
    const all = facets?.companies ?? []
    const q = companyQuery.trim().toLowerCase()
    const picked = all.filter((c) => filters.companies.includes(c.id))
    const matching = q ? all.filter((c) => c.name.toLowerCase().includes(q) && !filters.companies.includes(c.id)).slice(0, 10) : []
    return [...picked, ...matching]
  }, [facets, companyQuery, filters.companies])

  return (
    <Drawer open={open} onClose={onClose} title="Filters" width="w-[460px]">
      <div className="flex flex-col gap-8 px-5 py-6">
        <div>
          <SectionLabel>Posted</SectionLabel>
          <Segmented
            options={[{ value: 0, label: 'Any time' }, { value: 1, label: '24 h' }, { value: 7, label: '7 days' }, { value: 30, label: '30 days' }]}
            value={filters.posted}
            onChange={(posted) => update({ posted })}
          />
          <div className="mt-3">
            <Toggle checked={filters.remote} onChange={(remote) => update({ remote })} label="Remote only" />
          </div>
        </div>

        <div>
          <SectionLabel>Salary</SectionLabel>
          {facets?.salary?.expected ? (
            <>
              <Toggle checked={filters.pays} onChange={(pays) => update({ pays })} label={`Pays my expected salary (${facets.salary.expected.toLocaleString('en-US')} PLN/month)`} />
              <p className="mt-2 text-xs text-faint">
                {facets.salary.pays.toLocaleString('en-US')} of the {facets.salary.stated.toLocaleString('en-US')} jobs here that state a salary reach it. B2B and hourly rates count as 80% (they cover your own tax and ZUS); jobs that don't state a salary are left out.
              </p>
            </>
          ) : (
            <p className="text-xs text-faint">Set your expected salary on the Profile page to filter by it.</p>
          )}
        </div>

        <div>
          <SectionLabel>Your list</SectionLabel>
          <Segmented
            options={[{ value: 'all', label: 'All' }, { value: 'mine', label: 'My jobs' }, { value: 'dismissed', label: 'Hidden' }]}
            value={filters.status}
            onChange={(status) => update({ status })}
          />
        </div>

        <div>
          <SectionLabel>Contract</SectionLabel>
          <div className="flex flex-wrap gap-1.5">
            {(['uop', 'b2b'] as const).map((c) => (
              <Chip key={c} active={filters.contracts.includes(c)} onClick={() => update({ contracts: toggle(filters.contracts, c) })} count={facets?.contracts?.[c]}>
                {contractText[c]} possible
              </Chip>
            ))}
          </div>
          <p className="mt-2 text-xs text-faint">From JustJoin.it's contract field, or a posting that says so ("umowa o pracę", "B2B contract"). Most company career sites don't state it{facets?.contracts ? ` (${facets.contracts.unknown.toLocaleString('en-US')} jobs here say nothing)` : ''}.</p>
        </div>

        <div>
          <SectionLabel>Industry</SectionLabel>
          <div className="flex flex-wrap gap-1.5">
            {(facets?.industries ?? [])
              .filter((i) => i.count > 0 || filters.industries.includes(i.code))
              .sort((a, b) => b.count - a.count)
              .map((i) => (
                <Chip key={i.code} active={filters.industries.includes(i.code)} onClick={() => update({ industries: toggle(filters.industries, i.code) })} count={i.count}>
                  {i.label}
                </Chip>
              ))}
          </div>
          <p className="mt-2 text-xs text-faint">What the company does. A consultancy's job counts under its client's industry when the posting names it ("for a leading bank").</p>
        </div>

        <div>
          <SectionLabel>Field of work</SectionLabel>
          <div className="flex flex-wrap gap-1.5">
            {(facets?.fields ?? [])
              .filter((f) => f.count > 0 || filters.fields.includes(f.code))
              .sort((a, b) => b.count - a.count)
              .map((f) => (
                <Chip key={f.code} active={filters.fields.includes(f.code)} onClick={() => update({ fields: toggle(filters.fields, f.code) })} count={f.count}>
                  {fieldLabel(f.code)}
                </Chip>
              ))}
          </div>
        </div>

        <div>
          <SectionLabel
            action={
              facets && facets.countries.length > 12 && !countryQuery ? (
                <button type="button" className="text-xs font-semibold text-accent hover:underline" onClick={() => setAllCountries((v) => !v)}>
                  {allCountries ? 'Fewer' : `All ${facets.countries.length}`}
                </button>
              ) : undefined
            }
          >
            Country
          </SectionLabel>
          <Input value={countryQuery} onChange={(e) => setCountryQuery(e.target.value)} placeholder="Find a country" className="mb-3 h-9 text-[13px]" />
          <div className="flex flex-wrap gap-1.5">
            {countries.map((c) => (
              <Chip key={c.code} active={filters.countries.includes(c.code)} onClick={() => update({ countries: toggle(filters.countries, c.code) })} count={c.count}>
                <span>{c.flag}</span>
                {c.label}
              </Chip>
            ))}
          </div>
        </div>

        <div>
          <SectionLabel>Company</SectionLabel>
          <Input value={companyQuery} onChange={(e) => setCompanyQuery(e.target.value)} placeholder="Find a company" className="mb-2 h-9 text-[13px]" />
          <div className="flex flex-col">
            {companies.map((c) => (
              <Checkbox key={c.id} checked={filters.companies.includes(c.id)} onChange={() => update({ companies: toggle(filters.companies, c.id) })} label={c.name} />
            ))}
          </div>
        </div>
      </div>
      <div className={cx('sticky bottom-0 flex justify-between gap-2 border-t border-line bg-paper px-5 py-4')}>
        <Button variant="ghost" disabled={!active} onClick={clear}>
          Clear all
        </Button>
        <Button variant="solid" onClick={onClose}>
          Show jobs
        </Button>
      </div>
    </Drawer>
  )
}
