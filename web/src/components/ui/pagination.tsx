import { ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight } from 'lucide-react'
import { Button } from './button'
import { cn } from '@/lib/utils'

interface PaginationProps {
  page: number
  totalPages: number
  totalItems?: number
  limit: number
  onPageChange: (page: number) => void
  onLimitChange?: (limit: number) => void
  className?: string
}

export function Pagination({
  page,
  totalPages,
  totalItems,
  limit,
  onPageChange,
  onLimitChange,
  className,
}: PaginationProps) {
  const canGoPrev = page > 1
  const canGoNext = page < totalPages && totalPages > 1

  // Generate page numbers to show
  const getPageNumbers = () => {
    const pages: (number | 'ellipsis')[] = []
    const showPages = 5 // Max pages to show
    const maxPage = Math.max(totalPages, 1)

    if (maxPage <= showPages + 2) {
      // Show all pages
      for (let i = 1; i <= maxPage; i++) {
        pages.push(i)
      }
    } else {
      // Always show first page
      pages.push(1)

      if (page > 3) {
        pages.push('ellipsis')
      }

      // Show pages around current
      const start = Math.max(2, page - 1)
      const end = Math.min(maxPage - 1, page + 1)

      for (let i = start; i <= end; i++) {
        pages.push(i)
      }

      if (page < maxPage - 2) {
        pages.push('ellipsis')
      }

      // Always show last page
      if (maxPage > 1) {
        pages.push(maxPage)
      }
    }

    return pages
  }

  // Never hide if we're past page 1, or if we have items/pages
  const shouldShow = page > 1 || totalPages > 1 || (totalItems !== undefined && totalItems > 0)
  if (!shouldShow) return null

  return (
    <div className={cn('flex flex-wrap items-center justify-center gap-4', className)}>
      {/* Items info */}
      {totalItems !== undefined && totalItems > 0 && (
        <div className="text-sm text-muted-foreground">
          Showing {Math.min((page - 1) * limit + 1, totalItems)}-
          {Math.min(page * limit, totalItems)} of {totalItems}
        </div>
      )}

      {/* Page controls */}
      <div className="flex items-center gap-1">
        <Button
          variant="outline"
          size="icon"
          className="h-8 w-8"
          onClick={() => onPageChange(1)}
          disabled={!canGoPrev}
        >
          <ChevronsLeft className="h-4 w-4" />
        </Button>
        <Button
          variant="outline"
          size="icon"
          className="h-8 w-8"
          onClick={() => onPageChange(page - 1)}
          disabled={!canGoPrev}
        >
          <ChevronLeft className="h-4 w-4" />
        </Button>

        {getPageNumbers().map((p, i) =>
          p === 'ellipsis' ? (
            <span key={`ellipsis-${i}`} className="px-2 text-muted-foreground">
              ...
            </span>
          ) : (
            <Button
              key={p}
              variant={p === page ? 'default' : 'outline'}
              size="icon"
              className="h-8 w-8"
              onClick={() => onPageChange(p)}
            >
              {p}
            </Button>
          )
        )}

        <Button
          variant="outline"
          size="icon"
          className="h-8 w-8"
          onClick={() => onPageChange(page + 1)}
          disabled={!canGoNext}
        >
          <ChevronRight className="h-4 w-4" />
        </Button>
        <Button
          variant="outline"
          size="icon"
          className="h-8 w-8"
          onClick={() => onPageChange(totalPages)}
          disabled={!canGoNext}
        >
          <ChevronsRight className="h-4 w-4" />
        </Button>
      </div>

      {/* Limit selector */}
      {onLimitChange && (
        <select
          value={limit}
          onChange={(e) => onLimitChange(Number(e.target.value))}
          className="h-8 rounded-md border border-input bg-background px-2 text-sm"
        >
          <option value={10}>10 / page</option>
          <option value={20}>20 / page</option>
          <option value={50}>50 / page</option>
          <option value={100}>100 / page</option>
        </select>
      )}
    </div>
  )
}
