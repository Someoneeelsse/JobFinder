import { MessageSquareText, Square } from 'lucide-react'
import { useOverview, useReview, useStartReview, useStopTask } from '../api'
import { duration, number } from '../format'
import { Button, ProgressBar, cx, useToast } from '../ui'

export function ReviewPanel({ tone = 'light' }: { tone?: 'light' | 'dark' }) {
  const review = useReview().data
  const reading = useOverview().data?.tasks.score
  const start = useStartReview()
  const stop = useStopTask()
  const toast = useToast()
  if (!review?.has_profile) return null
  const task = review.task?.state === 'running' ? review.task : null
  const dark = tone === 'dark'
  const batch = Math.min(review.to_review, 30)

  return (
    <div className={cx('flex flex-col gap-3', dark ? 'text-paper' : 'text-text')}>
      {task ? (
        <>
          <div className="flex items-baseline justify-between gap-3">
            <span className={cx('font-display font-bold', dark ? 'text-2xl' : 'text-base text-ink')}>
              Reviewing <span className={cx('tabular', dark ? 'text-paper/60' : 'text-muted')}>{number(task.done)} / {number(task.total)}</span>
            </span>
            <button type="button" onClick={() => stop.mutate(task.id)} className={cx('inline-flex items-center gap-2 text-sm font-semibold', dark ? 'text-paper/80 hover:text-paper' : 'text-muted hover:text-ink')}>
              <Square className="size-3.5" /> Stop
            </button>
          </div>
          <ProgressBar done={task.done} total={task.total} className={dark ? 'bg-paper/15' : undefined} />
          <span className={cx('truncate text-sm', dark ? 'text-paper/60' : 'text-faint')}>
            {task.label}
            {task.done > 0 && ` · about ${duration((task.elapsed / task.done) * (task.total - task.done))} left`}
          </span>
        </>
      ) : (
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="min-w-0">
            <div className={cx('font-display font-bold tracking-tight', dark ? 'text-2xl' : 'text-base text-ink')}>
              {review.to_review ? `${number(review.to_review)} top matches waiting for a second opinion` : 'Every top match has a second opinion'}
            </div>
            <p className={cx('mt-1 text-sm', dark ? 'text-paper/65' : 'text-muted')}>
              The AI reads the posting with your CV (matches scored {review.min_score}+), may move the score by up to 15 points with a reason, and says what to stress when applying.
              {review.reviewed > 0 && ` So far ${number(review.reviewed)} reviewed: ${number(review.raised)} raised, ${number(review.lowered)} lowered.`}
            </p>
            {reading && <p className={cx('mt-1 text-sm font-semibold', dark ? 'text-warn-soft' : 'text-warn')}>Starts after the jobs are read (both use the same model).</p>}
          </div>
          {review.to_review > 0 && (
            <Button
              variant="primary"
              size={dark ? 'lg' : 'sm'}
              icon={<MessageSquareText className="size-4" />}
              loading={start.isPending}
              disabled={!!reading}
              onClick={() => start.mutate(null, { onError: (e) => toast(e.message, { tone: 'danger' }) })}
            >
              Review {number(batch)}
            </Button>
          )}
        </div>
      )}
    </div>
  )
}
