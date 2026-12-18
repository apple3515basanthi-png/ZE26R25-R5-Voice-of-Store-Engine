'use client'

import type { SWRResponse } from 'swr'
import { ErrorState, PageSkeleton } from './primitives'

/** Renders loading / error states for an SWR request and its data otherwise. */
export function DataView<T>({
  query,
  children,
  loading,
}: {
  query: SWRResponse<T, Error>
  children: (data: T) => React.ReactNode
  loading?: React.ReactNode
}) {
  if (query.error) {
    return <ErrorState message={query.error.message} onRetry={() => query.mutate()} />
  }
  if (query.data === undefined) {
    return <>{loading ?? <PageSkeleton />}</>
  }
  return <>{children(query.data)}</>
}
