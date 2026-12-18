import { ChevronLeft, ChevronRight } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { fmtInt } from '@/lib/format'

export function PaginationBar({
  limit,
  offset,
  total,
  nextOffset,
  itemCount,
  onChangeOffset,
}: {
  limit: number
  offset: number
  total: number
  nextOffset: number | null
  itemCount: number
  onChangeOffset: (next: number) => void
}) {
  if (total === 0) return null
  const from = offset + 1
  const to = offset + itemCount
  const canPrev = offset > 0
  const canNext = nextOffset !== null

  return (
    <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border px-4 py-2.5 text-xs text-muted-foreground">
      <span className="tabular">
        Showing <span className="font-medium text-foreground">{fmtInt(from)}–{fmtInt(to)}</span> of{' '}
        <span className="font-medium text-foreground">{fmtInt(total)}</span>
      </span>
      <div className="flex items-center gap-1.5">
        <Button
          variant="outline"
          size="sm"
          disabled={!canPrev}
          onClick={() => onChangeOffset(Math.max(0, offset - limit))}
        >
          <ChevronLeft aria-hidden="true" />
          Previous
        </Button>
        <Button
          variant="outline"
          size="sm"
          disabled={!canNext}
          onClick={() => nextOffset !== null && onChangeOffset(nextOffset)}
        >
          Next
          <ChevronRight aria-hidden="true" />
        </Button>
      </div>
    </div>
  )
}
