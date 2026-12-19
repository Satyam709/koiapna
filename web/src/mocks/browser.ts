import { setupWorker } from 'msw/browser'
import { handlers } from './handlers'

const worker = setupWorker(...handlers)
let startup: ReturnType<typeof worker.start> | undefined

export function startMocks() {
  startup ??= worker.start({ quiet: true, onUnhandledRequest: 'error' }).catch(error => {
    startup = undefined
    throw error
  })
  return startup
}
