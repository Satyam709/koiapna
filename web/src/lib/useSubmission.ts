import { useEffect, useRef, useState } from 'react'

type Send<T> = (signal: AbortSignal) => Promise<{ data?: T; response: Response; error?: unknown }>

export function useSubmission<T>(onSuccess: (data: T) => void) {
  const pending = useRef<AbortController | null>(null)
  const prepared = useRef<Send<T> | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<number>()
  const [code, setCode] = useState<string>()

  useEffect(() => () => {
    pending.current?.abort()
    prepared.current = null
  }, [])

  function reset() {
    prepared.current = null
    setError(undefined)
    setCode(undefined)
  }

  async function submit(prepare: () => Send<T>) {
    if (pending.current) return
    const controller = new AbortController()
    pending.current = controller
    setBusy(true)
    setError(undefined)
    setCode(undefined)
    try {
      prepared.current ??= prepare()
      const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(30000)])
      const { data, response, error: failure } = await prepared.current(signal)
      if (controller.signal.aborted) return
      if (data) {
        reset()
        onSuccess(data)
      } else {
        setError(response.status)
        const detail = (failure as { error?: { code?: string } } | undefined)?.error
        setCode(detail?.code)
      }
    } catch {
      if (!controller.signal.aborted) setError(0)
    } finally {
      pending.current = null
      if (!controller.signal.aborted) setBusy(false)
    }
  }
  return { busy, error, code, submit, reset }
}
