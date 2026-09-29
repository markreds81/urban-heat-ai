import { useReducer } from 'react'

import type { LoadStatus } from './meteoReducer'

/**
 * Small, reusable state machine for "fetch one thing, guard against a
 * stale/out-of-order response" - shared by the three independent async
 * pieces in useAvailabilityCalendar.ts (daily buckets, hourly buckets,
 * instant summary). A plain `useState` trio of the same shape works too,
 * but `useReducer` here (matching hooks/meteoReducer.ts's own convention)
 * keeps "start loading" and "apply the result" as one atomic transition
 * each, rather than several separate `setState` calls that could in
 * principle be applied out of order.
 */
export interface FetchState<T> {
  status: LoadStatus
  data: T
  error: string | null
}

export type FetchAction<T> = { type: 'loading' } | { type: 'loaded'; data: T } | { type: 'failed'; message: string }

export function fetchReducer<T>(state: FetchState<T>, action: FetchAction<T>): FetchState<T> {
  switch (action.type) {
    case 'loading':
      return { ...state, status: 'loading', error: null }
    case 'loaded':
      return { status: 'loaded', data: action.data, error: null }
    case 'failed':
      return { ...state, status: 'error', error: action.message }
  }
}

export function useFetchState<T>(initialData: T) {
  return useReducer(fetchReducer<T>, { status: 'idle', data: initialData, error: null })
}
