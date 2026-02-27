import { useSearchParams } from 'react-router-dom'
import { useCallback } from 'react'

interface UsePaginationOptions {
  defaultLimit?: number
  paramPrefix?: string
}

interface PaginationState {
  page: number
  limit: number
  offset: number
}

interface PaginationActions {
  setPage: (page: number) => void
  setLimit: (limit: number) => void
  nextPage: () => void
  prevPage: () => void
  getParam: (key: string) => string | null
  setParam: (key: string, value: string | null) => void
  setParams: (params: Record<string, string | null>) => void
}

export function usePagination(
  options: UsePaginationOptions = {}
): PaginationState & PaginationActions {
  const { defaultLimit = 20, paramPrefix = '' } = options
  const [searchParams, setSearchParams] = useSearchParams()

  const prefix = paramPrefix ? `${paramPrefix}_` : ''
  const pageParam = `${prefix}page`
  const limitParam = `${prefix}limit`

  const page = parseInt(searchParams.get(pageParam) || '1', 10)
  const limit = parseInt(searchParams.get(limitParam) || String(defaultLimit), 10)
  const offset = (page - 1) * limit

  const setPage = useCallback(
    (newPage: number) => {
      setSearchParams((prev) => {
        const next = new URLSearchParams(prev)
        if (newPage === 1) {
          next.delete(pageParam)
        } else {
          next.set(pageParam, String(newPage))
        }
        return next
      })
    },
    [setSearchParams, pageParam]
  )

  const setLimit = useCallback(
    (newLimit: number) => {
      setSearchParams((prev) => {
        const next = new URLSearchParams(prev)
        if (newLimit === defaultLimit) {
          next.delete(limitParam)
        } else {
          next.set(limitParam, String(newLimit))
        }
        // Reset to page 1 when limit changes
        next.delete(pageParam)
        return next
      })
    },
    [setSearchParams, limitParam, pageParam, defaultLimit]
  )

  const nextPage = useCallback(() => setPage(page + 1), [setPage, page])
  const prevPage = useCallback(() => setPage(Math.max(1, page - 1)), [setPage, page])

  const getParam = useCallback(
    (key: string) => searchParams.get(key),
    [searchParams]
  )

  const setParam = useCallback(
    (key: string, value: string | null) => {
      setSearchParams((prev) => {
        const next = new URLSearchParams(prev)
        if (value === null || value === '') {
          next.delete(key)
        } else {
          next.set(key, value)
        }
        return next
      })
    },
    [setSearchParams]
  )

  const setParams = useCallback(
    (params: Record<string, string | null>) => {
      setSearchParams((prev) => {
        const next = new URLSearchParams(prev)
        for (const [key, value] of Object.entries(params)) {
          if (value === null || value === '') {
            next.delete(key)
          } else {
            next.set(key, value)
          }
        }
        return next
      })
    },
    [setSearchParams]
  )

  return {
    page,
    limit,
    offset,
    setPage,
    setLimit,
    nextPage,
    prevPage,
    getParam,
    setParam,
    setParams,
  }
}
