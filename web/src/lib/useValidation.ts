import { useId, useLayoutEffect, useRef, useState } from 'react'

// Keep validation messages in the app language, including on browsers with
// a different locale. Focus only after the description has been rendered.
export function useValidation() {
  const id = useId()
  const form = useRef<HTMLFormElement>(null)
  const [attempt, setAttempt] = useState(0)
  useLayoutEffect(() => {
    if (!attempt) return
    const fields = Array.from(form.current!.querySelectorAll<HTMLElement>('input:invalid,select:invalid,textarea:invalid'))
    for (const field of fields) {
      field.setAttribute('aria-invalid', 'true')
      field.setAttribute('aria-describedby', id)
    }
    const target = fields[0] ?? document.getElementById(id)
    target?.focus()
    return () => {
      for (const field of fields) {
        field.removeAttribute('aria-invalid')
        field.removeAttribute('aria-describedby')
      }
    }
  }, [attempt, id])
  return {
    form, invalid: attempt > 0, errorProps: { id, tabIndex: -1, role: 'alert' },
    report: () => setAttempt(n => n + 1), clear: () => setAttempt(0),
  }
}
