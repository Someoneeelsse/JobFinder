import { useEffect } from 'react'
import { watchTask } from './taskStore'
import {
  keepPreviousData,
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
  type InfiniteData,
} from '@tanstack/react-query'


export type Mark = 'saved' | 'applied' | 'interview' | 'offer' | 'rejected' | 'dismissed'
export const MY_JOB_STATUSES: { value: Exclude<Mark, 'dismissed'>; label: string }[] = [
  { value: 'saved', label: 'Saved' },
  { value: 'applied', label: 'Applied' },
  { value: 'interview', label: 'Interview' },
  { value: 'offer', label: 'Offer' },
  { value: 'rejected', label: 'Rejected' },
]
export type Verdict = 'strong' | 'good' | 'maybe' | 'poor'

export type Label = 'strong_apply' | 'apply' | 'reach' | 'skip'

export interface Match {
  score: number
  verdict: Verdict
  reasons: string | null
  concerns: string | null
  model: string | null
  stale: boolean
  base_score: number
  label: Label | null
  review: { adjustment: number; reason: string | null; why: string | null; stress: string | null; model: string | null } | null
}

export interface JobSummary {
  id: number
  title: string
  company: string
  company_id: number
  via: string | null
  salary: string | null
  location: string | null
  url: string
  apply_url: string | null
  department: string | null
  employment_type: string | null
  field: string
  is_remote: boolean
  countries: string[]
  posted_at: string | null
  first_seen_at: string | null
  mark: Mark | null
  match: Match | null
  brief: JobBrief | null
  employer_type: EmployerType | null
  employer_id: number | null
  contract: Contract | null
  industry: string | null
  also: { count: number; sources: string[]; postings: { id: number; location: string | null; url: string; source: string }[] } | null
}

export const INDUSTRIES: Record<string, string> = {
  finance: 'Banking & Finance',
  health: 'Healthcare & Medicine',
  robotics: 'Robotics & Automation',
  manufacturing: 'Manufacturing & Engineering',
  automotive: 'Automotive & Mobility',
  construction: 'Construction & Real Estate',
  energy: 'Energy & Utilities',
  telecom: 'Telecom',
  logistics: 'Logistics & Transport',
  retail: 'E-commerce & Retail',
  software: 'Software & SaaS',
  ai_data: 'AI & Data',
  security: 'Cybersecurity',
  hardware: 'Hardware & Semiconductors',
  gaming: 'Gaming & Entertainment',
  media: 'Media & Marketing',
  education: 'Education',
  travel: 'Travel & Hospitality',
  aerospace: 'Aerospace & Defence',
  public: 'Public Sector',
  it_services: 'IT Services & Consulting',
  other: 'Other',
}

export type Contract = 'uop' | 'b2b' | 'both'
export const contractText: Record<Contract, string> = { uop: 'UoP', b2b: 'B2B', both: 'UoP or B2B' }

export type EmployerType = 'consultancy' | 'agency'
export const employerTypeText: Record<EmployerType | 'product', string> = {
  product: 'Direct employers',
  consultancy: 'Consultancies',
  agency: 'Consultancies',
}
export const EMPLOYER_GROUPS: { key: string; label: string; types: string[] }[] = [
  { key: 'direct', label: 'Direct employers', types: ['product'] },
  { key: 'consultancy', label: 'Consultancies', types: ['consultancy', 'agency'] },
]

export interface JobBrief {
  work_kind: string
  specialty: string
  seniority: string
  min_years: number | null
  remote: 'remote' | 'hybrid' | 'onsite' | 'unclear'
  regions: string[]
  languages: string[]
  summary: string
  skills: { name: string; have: boolean }[]
}

export interface JobFacts {
  work_kind: 'engineering' | 'adjacent' | 'management' | 'other'
  specialty: string
  seniority: string
  min_years: number | null
  must_have_skills: string[]
  nice_to_have_skills: string[]
  remote: 'remote' | 'hybrid' | 'onsite' | 'unclear'
  allowed_regions: string[]
  required_languages: string[]
  summary: string
}

export interface JobDetail extends JobSummary {
  description: string
  last_seen_at: string | null
  facts: JobFacts | null
  employer: { id: number; name: string; type: EmployerType | null; decided_by: string | null; industry: string | null; industry_by: string | null } | null
}

export interface JobPage {
  total: number
  page: number
  size: number
  items: JobSummary[]
}

export interface Facets {
  countries: { code: string; label: string; flag: string; count: number }[]
  fields: { code: string; label: string; count: number }[]
  companies: { id: number; name: string }[]
  employer_types: Record<'product' | EmployerType, number>
  contracts: { uop: number; b2b: number; unknown: number }
  industries: { code: string; label: string; count: number }[]
  salary: { expected: number | null; stated: number; pays: number }
}

export interface Task<R = unknown> {
  id: string
  kind: 'fetch' | 'score' | 'extract' | 'discover' | 'crawl' | 'boardcheck' | 'review' | 'industries'
  state: 'running' | 'done' | 'error' | 'stopped'
  done: number
  total: number
  label: string
  result: R | null
  error: string | null
  elapsed: number
}

export interface ScoringStats {
  has_profile: boolean
  candidates: number
  pending: number
  scored: number
  strong: number
  seconds_per_job: number | null
  estimate_seconds: number | null
  pending_by_employer?: { direct: number; consultancy: number }
}

export type ReadWho = 'all' | 'direct' | 'consultancy'

export interface Overview {
  open_jobs: number
  hiring_companies: number
  active_companies: number
  last_fetch: string | null
  strong_matches: number
  strong_threshold: number
  scoring: ScoringStats
  marks: Record<Mark, number>
  tasks: Record<'fetch' | 'score' | 'extract' | 'review' | 'industries', Task | null>
}

export interface Experience {
  title: string
  company: string
  location: string
  start: string
  end: string
  highlights: string[]
}
export interface Project {
  name: string
  description: string
  stack: string[]
}
export interface Education {
  degree: string
  school: string
  start: string
  end: string
}
export interface Profile {
  headline: string
  summary: string
  location: string
  years_experience: number | null
  seniority: string
  experience: Experience[]
  projects: Project[]
  core_skills: string[]
  secondary_skills: string[]
  education: Education[]
  certifications: string[]
  languages: string[]
  roles_wanted: string[]
  job_fields: string[]
  roles_to_avoid: string[]
  preferred_countries: string[]
  remote: string
  open_to_relocation: boolean
  min_salary: string
  expected_salary: number | null
  domains: string[]
  deal_breakers: string[]
  notes: string
  search_status: string
}

export interface ProfileResponse {
  profile: Profile | null
  cv_text: string | null
  updated_at: string | null
  options: {
    seniority: string[]
    remote: Record<string, string>
    fields: Record<string, string>
    countries: { code: string; label: string; flag: string }[]
  }
}

export interface MarkAgreement {
  wanted: number
  wanted_good: number
  dismissed: number
  dismissed_good: number
  unscored: number
  agreement: number | null
  misses: { job_id: number; title: string; company: string; mark: Mark; score: number }[]
}

export interface ScoringStatus extends ScoringStats {
  model: string
  marks: MarkAgreement
  problem: string | null
  search: { countries: string[]; fields: string[] } | null
  task: Task<ScoreResult> | null
}

export interface Scope {
  text?: string
  countries?: string[]
  fields?: string[]
  companies?: number[]
  remote?: boolean
  posted?: number
  status?: string
  employers?: string[]
  contracts?: string[]
  industries?: string[]
}
export interface ScopePreview {
  has_profile: boolean
  jobs: number
  pending: number
  estimate_seconds: number | null
}

export function scopeOf(f: JobFilters): Scope {
  return { text: f.text, countries: f.countries, fields: f.fields, companies: f.companies, remote: f.remote, posted: f.posted, status: f.status, employers: f.employers, contracts: f.contracts, industries: f.industries }
}
export interface ScoreResult {
  scored: number
  failed: number
  stopped: string | null
  errors: string[]
  seconds: number
}
export interface FetchResult {
  companies: number
  new: number
  updated: number
  unchanged: number
  closed: number
  described: number
  warnings: { message: string; companies: string[] }[]
}
export interface ExtractResult {
  profile: Profile
  cv_text: string
}

export interface CompanyRow {
  id: number
  name: string
  provider: string
  board_id: string
  category: string
  is_active: boolean
  open_jobs: number
  jobs_by_country: Record<string, number>
  last_fetched_at: string | null
  last_error: string | null
  notes: string | null
  website: string | null
  source: string | null
  employer_type: EmployerType | null
  employer_decided_by: string | null
  is_board: boolean
}


export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, init)
  if (!response.ok) {
    let message = `Request failed (HTTP ${response.status})`
    try {
      const body = await response.json()
      if (typeof body.detail === 'string') message = body.detail
      else if (Array.isArray(body.detail)) message = body.detail.map((d: { msg: string }) => d.msg).join('; ')
    } catch {
    }
    throw new ApiError(response.status, message)
  }
  return response.json() as Promise<T>
}

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})


export interface JobFilters {
  text: string
  countries: string[]
  fields: string[]
  companies: number[]
  remote: boolean
  pays: boolean
  posted: number
  minScore: number
  status: string
  sort: string
  employers: string[]
  contracts: string[]
  industries: string[]
}

export function filterParams(f: JobFilters): string {
  const p = new URLSearchParams()
  if (f.text) p.set('text', f.text)
  if (f.countries.length) p.set('countries', f.countries.join(','))
  if (f.fields.length) p.set('fields', f.fields.join(','))
  if (f.employers.length) p.set('employers', f.employers.join(','))
  if (f.contracts.length) p.set('contracts', f.contracts.join(','))
  if (f.industries.length) p.set('industries', f.industries.join(','))
  if (f.companies.length) p.set('companies', f.companies.join(','))
  if (f.remote) p.set('remote', 'true')
  if (f.pays) p.set('pays', 'true')
  if (f.posted) p.set('posted', String(f.posted))
  if (f.minScore) p.set('min_score', String(f.minScore))
  if (f.status && f.status !== 'all') p.set('status', f.status)
  if (f.sort) p.set('sort', f.sort)
  return p.toString()
}


const PAGE_SIZE = 40

export function useOverview() {
  return useQuery({
    queryKey: ['overview'],
    queryFn: () => api<Overview>('/overview'),
    refetchInterval: (query) => {
      const tasks = query.state.data?.tasks
      return tasks && Object.values(tasks).some(Boolean) ? 2000 : 30000
    },
  })
}

export function useJobs(filters: JobFilters) {
  const params = filterParams(filters)
  return useInfiniteQuery({
    queryKey: ['jobs', params],
    queryFn: ({ pageParam }) => api<JobPage>(`/jobs?${params}&page=${pageParam}&size=${PAGE_SIZE}`),
    initialPageParam: 0,
    getNextPageParam: (last) => ((last.page + 1) * last.size < last.total ? last.page + 1 : undefined),
    placeholderData: keepPreviousData,
  })
}

export function useFacets(filters: JobFilters) {
  const params = filterParams({ ...filters, sort: '' })
  return useQuery({
    queryKey: ['facets', params],
    queryFn: () => api<Facets>(`/jobs/facets?${params}`),
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  })
}

export function useJob(id: number | null) {
  return useQuery({
    queryKey: ['job', id],
    queryFn: () => api<JobDetail>(`/jobs/${id}`),
    enabled: id !== null,
    staleTime: 60_000,
  })
}

export function usePrefetchJob() {
  const client = useQueryClient()
  return (id: number) =>
    client.prefetchQuery({ queryKey: ['job', id], queryFn: () => api<JobDetail>(`/jobs/${id}`), staleTime: 60_000 })
}

export function useMarkJob() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ id, status }: { id: number; status: Mark | null }) =>
      api<{ id: number; mark: Mark | null }>(`/jobs/${id}/mark`, json('PUT', { status })),
    onMutate: async ({ id, status }) => {
      await client.cancelQueries({ queryKey: ['jobs'] })
      const lists = client.getQueriesData<InfiniteData<JobPage>>({ queryKey: ['jobs'] })
      const detail = client.getQueryData<JobDetail>(['job', id])
      client.setQueriesData<InfiniteData<JobPage>>({ queryKey: ['jobs'] }, (data) =>
        data && {
          ...data,
          pages: data.pages.map((page) => ({
            ...page,
            items: page.items.map((job) => (job.id === id ? { ...job, mark: status } : job)),
          })),
        },
      )
      if (detail) client.setQueryData(['job', id], { ...detail, mark: status })
      return { lists, detail }
    },
    onError: (_error, { id }, context) => {
      context?.lists.forEach(([key, data]) => client.setQueryData(key, data))
      if (context?.detail) client.setQueryData(['job', id], context.detail)
    },
    onSettled: () => {
      client.invalidateQueries({ queryKey: ['overview'] })
      client.invalidateQueries({ queryKey: ['shortlist'] })
    },
  })
}

export function useShortlist(status: Mark) {
  return useQuery({
    queryKey: ['shortlist', status],
    queryFn: () => api<JobPage>(`/jobs?status=${status}&sort=match&size=100`),
  })
}

export function useProfile() {
  return useQuery({ queryKey: ['profile'], queryFn: () => api<ProfileResponse>('/profile'), staleTime: Infinity })
}

export function useSaveProfile() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: { profile: Profile; cv_text?: string | null }) =>
      api<{ saved: boolean; changed: boolean; rematched?: number }>('/profile', json('PUT', body)),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ['profile'] })
      client.invalidateQueries({ queryKey: ['scoring'] })
      client.invalidateQueries({ queryKey: ['overview'] })
      client.invalidateQueries({ queryKey: ['jobs'] })
    },
  })
}

export function useStartExtract() {
  return useMutation({
    mutationFn: ({ file, text }: { file?: File | null; text?: string }) => {
      const form = new FormData()
      if (file) form.append('file', file)
      form.append('text', text ?? '')
      return api<Task<ExtractResult>>('/profile/extract', { method: 'POST', body: form })
    },
  })
}

export function useScoring() {
  return useQuery({
    queryKey: ['scoring'],
    queryFn: () => api<ScoringStatus>('/scoring'),
    refetchInterval: (query) => (query.state.data?.task?.state === 'running' ? 1500 : 30000),
  })
}

export function useScopePreview(scope: Scope | null) {
  return useQuery({
    queryKey: ['scope-preview', scope],
    queryFn: () => api<ScopePreview>('/scoring/preview', json('POST', scope)),
    enabled: scope !== null,
    placeholderData: keepPreviousData,
    staleTime: 10_000,
  })
}

export function useStartScoring() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ limit = null, scope = null, who = 'all' }: { limit?: number | null; scope?: Scope | null; who?: ReadWho }) =>
      api<Task<ScoreResult>>('/scoring', json('POST', { limit, scope, who })),
    onSuccess: (task) => {
      watchTask(task.id)
      client.invalidateQueries({ queryKey: ['scoring'] })
      client.invalidateQueries({ queryKey: ['overview'] })
    },
  })
}

export function useStartFetch() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (companyIds: number[] | null) => api<Task<FetchResult>>('/fetch', json('POST', { company_ids: companyIds })),
    onSuccess: (task) => {
      watchTask(task.id)
      client.invalidateQueries({ queryKey: ['overview'] })
    },
  })
}

export function useStopTask() {
  return useMutation({ mutationFn: (id: string) => api<Task>(`/tasks/${id}/stop`, { method: 'POST' }) })
}

export function useTask<R>(id: string | null, onDone?: (task: Task<R>) => void) {
  const query = useQuery({
    queryKey: ['task', id],
    queryFn: () => api<Task<R>>(`/tasks/${id}`),
    enabled: id !== null,
    refetchInterval: (q) => (q.state.data && q.state.data.state !== 'running' ? false : 700),
  })
  const finished = query.data && query.data.state !== 'running' ? query.data : null
  useEffect(() => {
    if (finished) onDone?.(finished)
  }, [finished?.id, finished?.state])
  return query
}

export function useCompanies() {
  return useQuery({
    queryKey: ['companies'],
    queryFn: () => api<{ providers: string[]; categories: string[]; countries: { code: string; label: string; flag: string; companies: number }[]; items: CompanyRow[] }>('/companies'),
  })
}

export function useCompanyAction() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: { ids: number[]; action: 'pause' | 'resume' | 'remove' }) =>
      api<{ changed?: number; removed?: { companies: number; jobs: number } }>('/companies/action', json('POST', body)),
    onSuccess: () => client.invalidateQueries({ predicate: (query) => query.queryKey[0] !== 'task' }),
  })
}

export function useAddCompany() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: { name: string; provider?: string | null; board_id?: string | null }) =>
      api<{ id: number; name: string; provider: string; board_id: string }>('/companies', json('POST', body)),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ['companies'] })
      client.invalidateQueries({ queryKey: ['catalog'] })
    },
  })
}

export function useCatalog() {
  return useQuery({
    queryKey: ['catalog'],
    queryFn: () => api<{ categories: string[]; items: { name: string; category: string; provider: string }[] }>('/catalog'),
  })
}

export function useAddFromCatalog() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (names: string[]) => api<{ added: number; skipped: number }>('/catalog', json('POST', { names })),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ['companies'] })
      client.invalidateQueries({ queryKey: ['catalog'] })
    },
  })
}


export interface CountryCoverage {
  code: string
  label: string
  flag: string
  jobs: number
  companies: number
  remote: number
  from_boards: number
  cities: { name: string; jobs: number }[]
}
export interface Coverage {
  it_only: boolean
  total: number
  no_country: number
  countries: CountryCoverage[]
}

export function useCoverage(allFields: boolean) {
  return useQuery({
    queryKey: ['coverage', allFields],
    queryFn: () => api<Coverage>(`/coverage${allFields ? '?all_fields=true' : ''}`),
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  })
}

export interface DiscoveredEmployer {
  name: string
  provider: string
  board_id: string
  open_jobs: number
  board_jobs: number
  confirmed: boolean
  followed: boolean
}
export interface DiscoveryState {
  boards: string[]
  employers: number
  to_check: number
  checked: number
  not_found: number
  found: DiscoveredEmployer[]
  task: Task<{ checked: number; found: number; confirmed: number }> | null
}

export function useDiscovery() {
  return useQuery({ queryKey: ['discovery'], queryFn: () => api<DiscoveryState>('/discovery') })
}

export function useStartDiscovery() {
  return useMutation({
    mutationFn: (limit: number) => api<Task<{ checked: number; found: number; confirmed: number }>>('/discovery', json('POST', { limit })),
  })
}

export function useFollowDiscovered() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (names: string[]) => api<{ added: number; skipped: number }>('/discovery/follow', json('POST', { names })),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ['discovery'] })
      client.invalidateQueries({ queryKey: ['companies'] })
      client.invalidateQueries({ queryKey: ['overview'] })
    },
  })
}


export interface FoundBoard {
  key: string
  name: string
  provider: string
  board_id: string
  jobs: number
  it_jobs: number
  in_countries: number
  countries: Record<string, number>
  followed: boolean
}
export interface BoardFinderState {
  crawl: string | null
  pages: number
  pages_done: number
  boards: number
  by_system: Record<string, number>
  checked: number
  to_check: number
  with_it_jobs: number
  matches: number
  results: FoundBoard[]
  tasks: Record<'crawl' | 'boardcheck', Task<Record<string, number>> | null>
}

export function useBoardFinder(countries: string[], minJobs: number) {
  const params = new URLSearchParams({ countries: countries.join(','), min_jobs: String(minJobs) })
  return useQuery({
    queryKey: ['boards', countries, minJobs],
    queryFn: () => api<BoardFinderState>(`/boards?${params}`),
    placeholderData: keepPreviousData,
    refetchInterval: (query) => (Object.values(query.state.data?.tasks ?? {}).some((t) => t?.state === 'running') ? 3000 : false),
  })
}

export function useStartBoardTask() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (what: { kind: 'collect' } | { kind: 'check'; limit: number }) =>
      api<Task>(`/boards/${what.kind}`, json('POST', what.kind === 'check' ? { limit: what.limit } : {})),
    onSuccess: () => client.invalidateQueries({ queryKey: ['boards'] }),
  })
}

export function useFollowBoards() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (keys: string[]) => api<{ added: number; skipped: number }>('/boards/follow', json('POST', { keys })),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ['boards'] })
      client.invalidateQueries({ queryKey: ['companies'] })
      client.invalidateQueries({ queryKey: ['overview'] })
    },
  })
}


export interface ReviewResult {
  reviewed: number
  raised: number
  lowered: number
  failed: number
  stopped: string | null
  errors: string[]
  seconds: number
}
export interface ReviewStatus {
  has_profile: boolean
  to_review: number
  reviewed: number
  raised: number
  lowered: number
  min_score: number
  model: string | null
  task: Task<ReviewResult> | null
}

export function useReview() {
  return useQuery({
    queryKey: ['review'],
    queryFn: () => api<ReviewStatus>('/review'),
    refetchInterval: (query) => (query.state.data?.task?.state === 'running' ? 3000 : 30000),
  })
}

export function useStartReview() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (limit: number | null) => api<Task<ReviewResult>>('/review', json('POST', { limit })),
    onSuccess: (task) => {
      watchTask(task.id)
      client.invalidateQueries({ queryKey: ['review'] })
      client.invalidateQueries({ queryKey: ['overview'] })
    },
  })
}


export function useSetEmployerType() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ employerId, companyId, type }: { employerId?: number; companyId?: number; type: 'product' | EmployerType }) =>
      api<{ id: number; type: EmployerType | null; decided_by: string; jobs: number }>(
        employerId ? `/employers/${employerId}/type` : `/companies/${companyId}/type`,
        json('PUT', { type }),
      ),
    onSuccess: () => {
      for (const key of ['jobs', 'job', 'facets', 'companies', 'shortlist']) client.invalidateQueries({ queryKey: [key] })
    },
  })
}

export function useSetIndustry() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ employerId, industry }: { employerId: number; industry: string }) =>
      api<{ id: number; industry: string; industry_by: string; jobs: number }>(`/employers/${employerId}/industry`, json('PUT', { industry })),
    onSuccess: () => {
      for (const key of ['jobs', 'job', 'facets', 'shortlist', 'industries']) client.invalidateQueries({ queryKey: [key] })
    },
  })
}


export interface IndustryResult {
  read: number
  failed: number
  stopped: string | null
  errors: string[]
  seconds: number
}
export interface IndustryStatus {
  pending: number
  ai: number
  list: number
  type: number
  you: number
  task: Task<IndustryResult> | null
}

export function useIndustries() {
  return useQuery({
    queryKey: ['industries'],
    queryFn: () => api<IndustryStatus>('/industries'),
    refetchInterval: (query) => (query.state.data?.task?.state === 'running' ? 3000 : 30000),
  })
}

export function useStartIndustries() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (limit: number | null) => api<Task<IndustryResult>>('/industries', json('POST', { limit })),
    onSuccess: (task) => {
      watchTask(task.id)
      client.invalidateQueries({ queryKey: ['industries'] })
      client.invalidateQueries({ queryKey: ['overview'] })
    },
  })
}

export function useMyJobs() {
  return useQuery({ queryKey: ['shortlist', 'mine'], queryFn: () => api<JobPage>('/jobs?status=mine&sort=match&size=100') })
}
