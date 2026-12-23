import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useSearchParams } from 'react-router'
import { Check, FileUp, Loader2, Sparkles, Trash2 } from 'lucide-react'
import {
  useProfile,
  useSaveProfile,
  useStartExtract,
  useTask,
  type Education,
  type Experience,
  type ExtractResult,
  type Profile,
  type ProfileResponse,
  type Project,
} from '../api'
import { ago } from '../format'
import { AddButton, MultiPicker, TagInput } from '../components/inputs'
import { Button, Chip, Field, IconButton, Input, PageHeader, ProgressBar, Segmented, Select, Skeleton, TextArea, Toggle, cx, useToast } from '../ui'

const EMPTY: Profile = {
  headline: '', summary: '', location: '', years_experience: null, seniority: '', experience: [], projects: [],
  core_skills: [], secondary_skills: [], education: [], certifications: [], languages: [], roles_wanted: [],
  job_fields: [], roles_to_avoid: [], preferred_countries: [], remote: 'any', open_to_relocation: false,
  min_salary: '', expected_salary: null, domains: [], deal_breakers: [], notes: '', search_status: 'active',
}

export const SEARCH_STATUS: { value: string; label: string }[] = [
  { value: 'active', label: 'Actively looking' },
  { value: 'open', label: 'Open to offers' },
  { value: 'not_looking', label: 'Not looking' },
]

type Section = 'wants' | 'basics' | 'skills' | 'experience' | 'education'
const SECTIONS: { id: Section; label: string }[] = [
  { id: 'wants', label: 'What you want' },
  { id: 'basics', label: 'About you' },
  { id: 'skills', label: 'Skills' },
  { id: 'experience', label: 'Experience' },
  { id: 'education', label: 'Education' },
]

export function ProfilePage() {
  const query = useProfile()
  if (query.isPending) {
    return (
      <div className="mx-auto max-w-5xl space-y-6 px-8 pt-10">
        <Skeleton className="h-14 w-96" />
        <Skeleton className="h-96" />
      </div>
    )
  }
  if (query.isError) return <div className="p-8 text-danger">{query.error.message}</div>
  return <ProfileEditor data={query.data} />
}

function ProfileEditor({ data }: { data: ProfileResponse }) {
  const saved = data.profile ?? EMPTY
  const [draft, setDraft] = useState<Profile>(saved)
  const [cvText, setCvText] = useState<string | null>(null)
  const [params, setParams] = useSearchParams()
  const section = (SECTIONS.find((s) => s.id === params.get('section'))?.id ?? (data.profile ? 'wants' : 'basics')) as Section
  const setSection = (id: Section) => setParams({ section: id }, { replace: true })
  const save = useSaveProfile()
  const toast = useToast()
  useEffect(() => setDraft(data.profile ?? EMPTY), [data.profile])

  const dirty = useMemo(() => JSON.stringify(draft) !== JSON.stringify(saved), [draft, saved])
  const set = <K extends keyof Profile>(key: K, value: Profile[K]) => setDraft((d) => ({ ...d, [key]: value }))

  const persist = (profile: Profile, message: string) =>
    save.mutate(
      {
        profile: { ...profile, experience: profile.experience.map((j) => ({ ...j, highlights: j.highlights.map((h) => h.trim()).filter(Boolean) })) },
        cv_text: cvText,
      },
      {
        onSuccess: () => {
          setCvText(null)
          toast(message, { tone: 'ok' })
        },
        onError: (e) => toast(e.message, { tone: 'danger' }),
      },
    )

  const setStatus = (value: string) => {
    setDraft((d) => ({ ...d, search_status: value }))
    if (data.profile && !dirty) persist({ ...saved, search_status: value }, SEARCH_STATUS.find((s) => s.value === value)!.label)
  }

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-5xl px-4 pt-10 pb-32 sm:px-8">
        <PageHeader eyebrow="Profile" title={saved.headline || 'Your profile'} actions={<Segmented className="w-full sm:w-96" options={SEARCH_STATUS} value={draft.search_status || 'active'} onChange={setStatus} />}>
          {data.updated_at ? `Saved ${ago(data.updated_at)}.` : 'Start with your CV.'}
        </PageHeader>

        <CvImport
          savedCv={data.cv_text}
          onExtracted={(result) => {
            setDraft({ ...result.profile, search_status: draft.search_status })
            setCvText(result.cv_text)
            setSection('basics')
            toast('Filled in from your CV. Check it, then save.', { tone: 'ok' })
          }}
        />

        <div className="mt-10 grid gap-8 lg:grid-cols-[200px_1fr]">
          <nav className="flex gap-1 overflow-x-auto lg:sticky lg:top-6 lg:flex-col lg:self-start" aria-label="Profile sections">
            {SECTIONS.map((s) => (
              <button
                key={s.id}
                type="button"
                onClick={() => setSection(s.id)}
                className={cx(
                  'shrink-0 border-b-2 px-2 py-2.5 text-left font-display text-[15px] font-semibold transition-colors lg:border-b-0 lg:border-l-[3px] lg:px-4',
                  section === s.id ? 'border-accent text-ink' : 'border-transparent text-muted hover:text-ink',
                )}
              >
                {s.label}
              </button>
            ))}
          </nav>

          <div key={section} className="min-w-0 animate-rise">
            {section === 'basics' && <BasicsSection draft={draft} set={set} options={data.options} />}
            {section === 'experience' && <ExperienceSection draft={draft} set={set} />}
            {section === 'skills' && <SkillsSection draft={draft} set={set} />}
            {section === 'education' && <EducationSection draft={draft} set={set} />}
            {section === 'wants' && <WantsSection draft={draft} set={set} options={data.options} />}
          </div>
        </div>
      </div>

      {dirty && (
        <div className="fixed inset-x-0 bottom-0 z-30 animate-rise bg-ink text-paper">
          <div className="mx-auto flex min-h-16 max-w-5xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-8">
            <span className="flex items-center gap-2.5 text-sm">
              <span className="size-2 bg-accent" />
              Unsaved changes
            </span>
            <div className="flex gap-2">
              <button type="button" className="h-10 px-4 text-sm font-semibold text-paper/70 hover:text-paper" onClick={() => setDraft(saved)}>
                Discard
              </button>
              <Button variant="primary" icon={<Check className="size-4" />} loading={save.isPending} onClick={() => persist(draft, 'Profile saved')}>
                Save
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

type Setter = <K extends keyof Profile>(key: K, value: Profile[K]) => void


function CvImport({ savedCv, onExtracted }: { savedCv: string | null; onExtracted: (result: ExtractResult) => void }) {
  const [mode, setMode] = useState<'file' | 'text'>('file')
  const [file, setFile] = useState<File | null>(null)
  const [text, setText] = useState(savedCv ?? '')
  const [dragging, setDragging] = useState(false)
  const [taskId, setTaskId] = useState<string | null>(null)
  const picker = useRef<HTMLInputElement>(null)
  const start = useStartExtract()
  const toast = useToast()
  const task = useTask<ExtractResult>(taskId, (t) => {
    setTaskId(null)
    if (t.state === 'done' && t.result) onExtracted(t.result)
    else toast(t.error ?? 'Reading the CV failed', { tone: 'danger' })
  }).data

  const run = () =>
    start.mutate(mode === 'file' ? { file } : { text }, {
      onSuccess: (t) => setTaskId(t.id),
      onError: (e) => toast(e.message, { tone: 'danger' }),
    })

  return (
    <section className="border border-line bg-surface p-5">
      <div className="mb-4 flex items-center justify-between gap-3">
        <h2 className="text-xl font-bold">Your CV</h2>
        {!taskId && <Segmented size="sm" className="w-40" options={[{ value: 'file', label: 'PDF' }, { value: 'text', label: 'Text' }]} value={mode} onChange={setMode} />}
      </div>
      {taskId ? (
        <div className="flex flex-col gap-3">
          <div className="flex items-center gap-3 text-sm">
            <Loader2 className="size-5 animate-spin text-accent" />
            <span className="font-semibold text-ink">Reading your CV…</span>
            <span className="text-muted">about a minute</span>
          </div>
          <ProgressBar done={task?.done ?? 0} total={3} />
        </div>
      ) : (
        <div className="flex flex-col gap-4 sm:flex-row sm:items-stretch">
          {mode === 'file' ? (
            <div
              onDragOver={(e) => {
                e.preventDefault()
                setDragging(true)
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={(e) => {
                e.preventDefault()
                setDragging(false)
                const dropped = e.dataTransfer.files[0]
                if (dropped) setFile(dropped)
              }}
              onClick={() => picker.current?.click()}
              className={cx(
                'flex flex-1 cursor-pointer items-center justify-center gap-3 border-2 border-dashed px-4 py-6 transition-colors',
                dragging ? 'border-accent bg-accent-soft' : 'border-line-strong hover:border-ink',
              )}
            >
              <FileUp className="size-5 text-ink" />
              <span className="text-sm font-semibold text-ink">{file ? file.name : 'Drop a PDF or click to choose'}</span>
              <input ref={picker} type="file" accept=".pdf,.txt,.md" className="hidden" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
            </div>
          ) : (
            <TextArea rows={4} className="flex-1" value={text} onChange={(e) => setText(e.target.value)} placeholder="Paste your CV" />
          )}
          <Button variant="solid" className="sm:self-center" icon={<Sparkles className="size-4" />} loading={start.isPending} disabled={mode === 'file' ? !file : !text.trim()} onClick={run}>
            Read CV
          </Button>
        </div>
      )}
    </section>
  )
}


function SectionCard({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h2 className="mb-6 border-b border-ink pb-3 text-3xl font-bold">{title}</h2>
      <div className="flex flex-col gap-6">{children}</div>
    </section>
  )
}

function BasicsSection({ draft, set, options }: { draft: Profile; set: Setter; options: ProfileResponse['options'] }) {
  return (
    <SectionCard title="About you">
      <Field label="Headline">
        <Input value={draft.headline} onChange={(e) => set('headline', e.target.value)} placeholder="Software Engineer — Java & Python" />
      </Field>
      <div className="grid gap-5 sm:grid-cols-[2fr_1fr_1fr]">
        <Field label="Where you live">
          <Input value={draft.location} onChange={(e) => set('location', e.target.value)} placeholder="City, Country" />
        </Field>
        <Field label="Level">
          <Select value={draft.seniority} onChange={(e) => set('seniority', e.target.value)}>
            <option value="">—</option>
            {options.seniority.map((s) => (
              <option key={s} value={s}>
                {s[0].toUpperCase() + s.slice(1)}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Years of experience">
          <Input type="number" min={0} max={60} value={draft.years_experience ?? ''} onChange={(e) => set('years_experience', e.target.value === '' ? null : Number(e.target.value))} />
        </Field>
      </div>
      <Field label="Summary">
        <TextArea rows={4} value={draft.summary} onChange={(e) => set('summary', e.target.value)} />
      </Field>
    </SectionCard>
  )
}

function ListItem({ children, onRemove }: { children: ReactNode; onRemove: () => void }) {
  return (
    <div className="group relative border border-line bg-surface p-5">
      <IconButton label="Remove" className="absolute top-3 right-3 opacity-0 group-hover:opacity-100 focus:opacity-100" onClick={onRemove}>
        <Trash2 className="size-4" />
      </IconButton>
      <div className="flex flex-col gap-4 pr-10">{children}</div>
    </div>
  )
}

function update<T>(list: T[], index: number, change: Partial<T>): T[] {
  return list.map((item, i) => (i === index ? { ...item, ...change } : item))
}

function ExperienceSection({ draft, set }: { draft: Profile; set: Setter }) {
  const jobs = draft.experience
  const projects = draft.projects
  const setJob = (i: number, change: Partial<Experience>) => set('experience', update(jobs, i, change))
  const setProject = (i: number, change: Partial<Project>) => set('projects', update(projects, i, change))
  return (
    <div className="flex flex-col gap-12">
      <SectionCard title="Experience">
        {jobs.map((job, i) => (
          <ListItem key={i} onRemove={() => set('experience', jobs.filter((_, j) => j !== i))}>
            <div className="grid gap-4 sm:grid-cols-[1.4fr_1.2fr_1fr]">
              <Field label="Job title">
                <Input value={job.title} onChange={(e) => setJob(i, { title: e.target.value })} />
              </Field>
              <Field label="Company">
                <Input value={job.company} onChange={(e) => setJob(i, { company: e.target.value })} />
              </Field>
              <Field label="Location">
                <Input value={job.location} onChange={(e) => setJob(i, { location: e.target.value })} />
              </Field>
            </div>
            <div className="grid max-w-sm grid-cols-2 gap-4">
              <Field label="From">
                <Input value={job.start} onChange={(e) => setJob(i, { start: e.target.value })} placeholder="YYYY-MM" />
              </Field>
              <Field label="To">
                <Input value={job.end} onChange={(e) => setJob(i, { end: e.target.value })} placeholder="present" />
              </Field>
            </div>
            <Field label="What you did">
              <TextArea rows={4} value={job.highlights.join('\n')} onChange={(e) => setJob(i, { highlights: e.target.value.split('\n') })} />
            </Field>
          </ListItem>
        ))}
        <AddButton onClick={() => set('experience', [...jobs, { title: '', company: '', location: '', start: '', end: '', highlights: [] }])}>Add job</AddButton>
      </SectionCard>
      <SectionCard title="Projects">
        {projects.map((project, i) => (
          <ListItem key={i} onRemove={() => set('projects', projects.filter((_, j) => j !== i))}>
            <Field label="Project">
              <Input value={project.name} onChange={(e) => setProject(i, { name: e.target.value })} />
            </Field>
            <Field label="Description">
              <TextArea rows={2} value={project.description} onChange={(e) => setProject(i, { description: e.target.value })} />
            </Field>
            <Field label="Technologies">
              <TagInput value={project.stack} onChange={(stack) => setProject(i, { stack })} />
            </Field>
          </ListItem>
        ))}
        <AddButton onClick={() => set('projects', [...projects, { name: '', description: '', stack: [] }])}>Add project</AddButton>
      </SectionCard>
    </div>
  )
}

function SkillsSection({ draft, set }: { draft: Profile; set: Setter }) {
  return (
    <SectionCard title="Skills">
      <Field label="Main skills">
        <TagInput tone="accent" value={draft.core_skills} onChange={(v) => set('core_skills', v)} placeholder="e.g. Java" />
      </Field>
      <Field label="Other skills">
        <TagInput value={draft.secondary_skills} onChange={(v) => set('secondary_skills', v)} placeholder="e.g. Docker" />
      </Field>
      <Field label="Languages">
        <TagInput value={draft.languages} onChange={(v) => set('languages', v)} placeholder="e.g. English (fluent)" />
      </Field>
    </SectionCard>
  )
}

function EducationSection({ draft, set }: { draft: Profile; set: Setter }) {
  const items = draft.education
  const setItem = (i: number, change: Partial<Education>) => set('education', update(items, i, change))
  return (
    <div className="flex flex-col gap-12">
      <SectionCard title="Education">
        {items.map((e, i) => (
          <ListItem key={i} onRemove={() => set('education', items.filter((_, j) => j !== i))}>
            <div className="grid gap-4 sm:grid-cols-[1.2fr_1.4fr_0.5fr_0.5fr]">
              <Field label="Degree">
                <Input value={e.degree} onChange={(ev) => setItem(i, { degree: ev.target.value })} />
              </Field>
              <Field label="School">
                <Input value={e.school} onChange={(ev) => setItem(i, { school: ev.target.value })} />
              </Field>
              <Field label="From">
                <Input value={e.start} onChange={(ev) => setItem(i, { start: ev.target.value })} placeholder="YYYY" />
              </Field>
              <Field label="To">
                <Input value={e.end} onChange={(ev) => setItem(i, { end: ev.target.value })} placeholder="YYYY" />
              </Field>
            </div>
          </ListItem>
        ))}
        <AddButton onClick={() => set('education', [...items, { degree: '', school: '', start: '', end: '' }])}>Add education</AddButton>
      </SectionCard>
      <SectionCard title="Certificates">
        <TagInput value={draft.certifications} onChange={(v) => set('certifications', v)} />
      </SectionCard>
    </div>
  )
}

function WantsSection({ draft, set, options }: { draft: Profile; set: Setter; options: ProfileResponse['options'] }) {
  const countryOptions = useMemo(() => options.countries.map((c) => ({ value: c.code, label: c.label, prefix: c.flag })), [options.countries])
  const toggleField = (code: string) => set('job_fields', draft.job_fields.includes(code) ? draft.job_fields.filter((f) => f !== code) : [...draft.job_fields, code])
  return (
    <SectionCard title="What you want">
      <Field label="Roles">
        <TagInput tone="accent" value={draft.roles_wanted} onChange={(v) => set('roles_wanted', v)} placeholder="e.g. Backend Engineer" />
      </Field>
      <div>
        <div className="mb-2 text-[13px] font-medium text-ink">Fields</div>
        <div className="flex flex-wrap gap-1.5">
          {Object.entries(options.fields).map(([code, label]) => (
            <Chip key={code} active={draft.job_fields.includes(code)} onClick={() => toggleField(code)}>
              {label}
            </Chip>
          ))}
        </div>
      </div>
      <Field label="Countries">
        <MultiPicker options={countryOptions} value={draft.preferred_countries} onChange={(v) => set('preferred_countries', v)} placeholder="Anywhere" />
      </Field>
      <div className="grid items-end gap-5 sm:grid-cols-[1.4fr_1fr]">
        <Field label="Remote">
          <Segmented options={Object.entries(options.remote).map(([value, label]) => ({ value, label }))} value={draft.remote} onChange={(v) => set('remote', v)} />
        </Field>
        <Toggle checked={draft.open_to_relocation} onChange={(v) => set('open_to_relocation', v)} label="Open to relocation" />
      </div>
      <div className="grid gap-5 sm:grid-cols-2">
        <Field label="Skip titles with">
          <TagInput value={draft.roles_to_avoid} onChange={(v) => set('roles_to_avoid', v)} placeholder="e.g. Intern" />
        </Field>
        <Field label="Expected salary (PLN per month, UoP gross)">
          <Input type="number" min={0} step={500} value={draft.expected_salary ?? ''} onChange={(e) => set('expected_salary', e.target.value === '' ? null : Number(e.target.value))} placeholder="e.g. 20000" />
        </Field>
      </div>
      <Field label="Your background (jobs that mention it score higher)">
        <TagInput value={draft.domains} onChange={(v) => set('domains', v)} placeholder="e.g. Building automation" />
      </Field>
      <Field label="Deal-breakers">
        <TagInput value={draft.deal_breakers} onChange={(v) => set('deal_breakers', v)} placeholder="e.g. Gambling" />
      </Field>
    </SectionCard>
  )
}
