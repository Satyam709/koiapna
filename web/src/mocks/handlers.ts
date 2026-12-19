import { consoleHandlers } from './consoleHandlers'
import { volunteerHandlers } from './volunteerHandlers'
import { foodHandlers } from './foodHandlers'
import { reportHandlers } from './reportHandlers'
import { giveWarmthHandlers } from './giveWarmthHandlers'
import { http, HttpResponse } from 'msw'
import health from '../../../contracts/fixtures/health.json'
import failure from '../../../contracts/fixtures/error_internal.json'
import type { components } from '../../../contracts/ts/api'

export const handlers = [
  ...giveWarmthHandlers(),
  ...reportHandlers(),
  ...foodHandlers(),
  ...consoleHandlers(),
  ...volunteerHandlers(),
  http.get('/health', () => {
    if (localStorage.getItem('mock:health') === 'error') {
      return HttpResponse.json(failure, { status: 500 })
    }
    return HttpResponse.json(health as components['schemas']['Health'])
  }),
]
