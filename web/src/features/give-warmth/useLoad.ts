import { useEffect, useState } from 'react'

type Result<T> = { data?: T; response: Response }
type Resource<T> = { status: 'loading' | 'error' | 'missing'; httpStatus?: number } | { status: 'ready'; data: T }

export function useLoad<T>(load: (signal: AbortSignal) => Promise<Result<T>>) {
  const [resource, setResource] = useState<Resource<T>>({ status: 'loading' })
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(15000)])
    setResource({ status: 'loading' })
    load(signal).then(({ data, response }) => {
      if (controller.signal.aborted) return
      if (response.status === 404) setResource({ status: 'missing' })
      else if (data != null && response.ok) setResource({ status: 'ready', data })
      else setResource({ status: 'error', httpStatus: response.status })
    }).catch(() => {
      if (!controller.signal.aborted) setResource({ status: 'error' })
    })
    return () => controller.abort()
  }, [load, attempt])
  return { resource, retry: () => setAttempt(n => n + 1) }
}
