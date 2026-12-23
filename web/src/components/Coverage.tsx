import { useMemo, useState } from 'react'
import { Link } from 'react-router'
import { ArrowRight, Globe2 } from 'lucide-react'
import { useCoverage, useProfile, type CountryCoverage } from '../api'
import { number } from '../format'
import { Empty, Skeleton, Stat, Toggle, cx } from '../ui'

const IT_FIELDS = ['software', 'data', 'it', 'hardware']

export function CoverageView({ onDiscover }: { onDiscover: () => void }) {
  const [allFields, setAllFields] = useState(false)
  const coverage = useCoverage(allFields)
  const home = useProfile().data?.profile?.preferred_countries[0]
  const [picked, setPicked] = useState<string | null>(null)
  const [showAll, setShowAll] = useState(false)
  const data = coverage.data
  const countries = data?.countries ?? []
  const selected = countries.find((c) => c.code === (picked ?? home)) ?? countries[0]
  const shown = showAll ? countries : countries.slice(0, 20)
  const top = countries[0]?.jobs ?? 1

  if (coverage.isPending) return <Skeleton className="h-96" />
  if (!countries.length) {
    return (
      <Empty icon={<Globe2 className="size-5" />} title="No jobs yet">
        Add companies and fetch their jobs to see where they are.
      </Empty>
    )
  }

  return (
    <div className="flex flex-col gap-8">
      <div className="flex flex-wrap items-end justify-between gap-6 border-b border-line pb-6">
        <div className="grid flex-1 grid-cols-2 gap-y-4 sm:grid-cols-3">
          <Stat label={allFields ? 'Open jobs' : 'Open IT jobs'} value={number(data!.total)} accent />
          <Stat label="Countries" value={number(countries.length)} />
          <Stat label="Remote, no country" value={number(data!.no_country)} sub="location says only remote" />
        </div>
        <div className="w-56">
          <Toggle checked={!allFields} onChange={(on) => setAllFields(!on)} label="IT jobs only" />
        </div>
      </div>

      <div className="grid gap-10 lg:grid-cols-[1fr_1fr]">
        <section className="min-w-0">
          <div className="mb-3 flex items-baseline justify-between border-b border-ink pb-2">
            <h2 className="text-2xl font-bold">By country</h2>
            <span className="eyebrow">Jobs · companies</span>
          </div>
          <ul>
            {shown.map((c) => (
              <li key={c.code}>
                <button
                  type="button"
                  onClick={() => setPicked(c.code)}
                  className={cx('group grid w-full grid-cols-[1fr_auto] items-center gap-x-4 gap-y-1.5 border-b border-line py-2.5 text-left', selected?.code === c.code && 'bg-surface')}
                >
                  <span className="flex min-w-0 items-center gap-2 pl-2">
                    <span>{c.flag}</span>
                    <span className={cx('truncate text-sm', selected?.code === c.code ? 'font-semibold text-ink' : 'text-text group-hover:text-ink')}>{c.label}</span>
                  </span>
                  <span className="tabular pr-2 text-sm">
                    <span className="font-display font-bold text-ink">{number(c.jobs)}</span>
                    <span className="text-faint"> · {number(c.companies)}</span>
                  </span>
                  <span className="col-span-2 mx-2 h-1 bg-sunk">
                    <span className={cx('block h-full', selected?.code === c.code ? 'bg-accent' : 'bg-ink')} style={{ width: `${Math.max(1, (c.jobs / top) * 100)}%` }} />
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {countries.length > 20 && (
            <button type="button" className="mt-3 text-sm font-semibold text-accent hover:underline" onClick={() => setShowAll((v) => !v)}>
              {showAll ? 'Show fewer' : `Show all ${countries.length} countries`}
            </button>
          )}
        </section>

        {selected && <CountryDetail country={selected} itOnly={!allFields} onDiscover={onDiscover} />}
      </div>
    </div>
  )
}

function CountryDetail({ country: c, itOnly, onDiscover }: { country: CountryCoverage; itOnly: boolean; onDiscover: () => void }) {
  const topCity = c.cities[0]?.jobs ?? 1
  const share = useMemo(() => (c.jobs ? Math.round((c.from_boards / c.jobs) * 100) : 0), [c])
  return (
    <section className="min-w-0 self-start border border-ink bg-surface lg:sticky lg:top-6">
      <header className="border-b border-line px-6 py-5">
        <div className="eyebrow mb-1">Selected country</div>
        <h2 className="text-3xl font-bold">
          {c.flag} {c.label}
        </h2>
      </header>
      <div className="grid grid-cols-2 gap-y-5 border-b border-line px-6 py-5 sm:grid-cols-4">
        <Stat label="Jobs" value={number(c.jobs)} accent />
        <Stat label="Companies" value={number(c.companies)} />
        <Stat label="Remote" value={number(c.remote)} />
        <Stat label="Via boards" value={`${share}%`} />
      </div>
      <div className="px-6 py-5">
        <div className="eyebrow mb-3">Top cities</div>
        {c.cities.length ? (
          <ul className="flex flex-col gap-2.5">
            {c.cities.map((city) => (
              <li key={city.name} className="grid grid-cols-[120px_1fr_auto] items-center gap-3 text-sm">
                <span className="truncate text-ink">{city.name}</span>
                <span className="h-2 bg-sunk">
                  <span className="block h-full bg-ink" style={{ width: `${Math.max(2, (city.jobs / topCity) * 100)}%` }} />
                </span>
                <span className="tabular w-10 text-right font-semibold text-ink">{number(city.jobs)}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted">The job locations here don't name cities.</p>
        )}
      </div>
      <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-line bg-paper px-6 py-4 text-sm">
        <span className="text-muted">{c.companies < 30 ? 'Thin coverage. ' : ''}More companies come from job boards and their employers.</span>
        <div className="flex gap-4">
          <Link to={`/jobs?countries=${c.code}${itOnly ? `&fields=${IT_FIELDS.join(',')}` : ''}`} className="inline-flex items-center gap-1 font-semibold text-ink hover:text-accent">
            See these jobs <ArrowRight className="size-4" />
          </Link>
          <button type="button" onClick={onDiscover} className="inline-flex items-center gap-1 font-semibold text-accent hover:underline">
            Discover <ArrowRight className="size-4" />
          </button>
        </div>
      </footer>
    </section>
  )
}
