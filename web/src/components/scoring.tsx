import { useState, type ReactNode } from 'react'
import { CheckCheck, Sparkles } from 'lucide-react'
import { useOverview, useScopePreview, useStartScoring, type Scope, type ReadWho } from '../api'
import { duration, number, plural } from '../format'
import { Badge, Button, Modal, ProgressBar, useToast } from '../ui'

const BIG_RUN_JOBS = 500
const BIG_RUN_SECONDS = 30 * 60

export function useScoringRun() {
  const start = useStartScoring()
  const running = useOverview().data?.tasks.score ?? null
  const toast = useToast()
  const run = (options: { scope?: Scope | null; limit?: number | null; who?: ReadWho }) =>
    start.mutate(options, { onError: (error) => toast(error.message, { tone: 'danger' }) })
  return { run, running, starting: start.isPending }
}

export function ScoreScopeButton({ scope, what, size = 'sm' }: { scope: Scope; what?: ReactNode; size?: 'sm' | 'md' }) {
  const preview = useScopePreview(scope).data
  const { run, running, starting } = useScoringRun()
  const [confirm, setConfirm] = useState(false)

  if (running) {
    return (
      <div className="flex w-44 flex-col gap-1">
        <span className="tabular text-xs font-semibold text-accent-ink">
          Reading {running.total ? `${number(running.done)} / ${number(running.total)}` : '…'}
        </span>
        <ProgressBar done={running.done} total={running.total} />
      </div>
    )
  }
  if (!preview?.has_profile) return null
  if (!preview.pending) {
    return preview.jobs ? (
      <Badge tone="ok" icon={<CheckCheck className="size-3" />}>
        All read
      </Badge>
    ) : null
  }

  const big = preview.pending > BIG_RUN_JOBS || (preview.estimate_seconds ?? 0) > BIG_RUN_SECONDS
  const go = () => {
    setConfirm(false)
    run({ scope })
  }
  return (
    <>
      <Button
        size={size}
        variant="primary"
        icon={<Sparkles className="size-3.5" />}
        loading={starting}
        onClick={() => (big ? setConfirm(true) : go())}
        title="Let the AI read these jobs, then match them to your profile"
      >
        Read {number(preview.pending)}
        {preview.estimate_seconds != null && <span className="font-normal opacity-75">· ~{duration(preview.estimate_seconds)}</span>}
      </Button>
      <Modal
        open={confirm}
        onClose={() => setConfirm(false)}
        title={`Read ${plural(preview.pending, 'job')}?`}
        footer={
          <>
            <Button variant="ghost" onClick={() => setConfirm(false)}>
              Cancel
            </Button>
            <Button variant="solid" icon={<Sparkles className="size-4" />} onClick={go}>
              Start reading
            </Button>
          </>
        }
      >
        {what && <p className="mb-2">{what}</p>}
        That's {preview.estimate_seconds != null ? <>about <b className="text-ink">{duration(preview.estimate_seconds)}</b></> : 'a while'} on your PC (at most 2,000 per run). The AI reads each job once; jobs are saved as they're read, so you can stop any time and carry on later. Narrowing the filters first makes it quicker.
      </Modal>
    </>
  )
}
