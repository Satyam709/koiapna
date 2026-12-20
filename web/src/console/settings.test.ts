import { expect, it } from 'vitest'
import { coordinatorConfig } from '../../coordinatorConfig'

it('only publishes complete, matching public settings', () => {
  const env = {
    VITE_LOCATION_STYLE_URL: 'https://maps.geo.test-1.amazonaws.com/test',
    VITE_LOCATION_BROWSER_KEY: 'public-marker',
    VITE_APPSYNC_GRAPHQL_URL: 'https://test.appsync-api.test-1.amazonaws.com/graphql',
    VITE_APPSYNC_REALTIME_URL: 'wss://test.appsync-realtime-api.test-1.amazonaws.com/graphql',
    PRIVATE: 'excluded',
  }
  const settings = coordinatorConfig(env)
  expect(settings.feed?.graphql).toBe(env.VITE_APPSYNC_GRAPHQL_URL)
  expect(settings.map?.key).toBe(env.VITE_LOCATION_BROWSER_KEY)
  expect(JSON.stringify(settings)).not.toContain(env.PRIVATE)
  expect(coordinatorConfig({})).toEqual({ map: null, feed: null })
  expect(coordinatorConfig({ ...env, VITE_LOCATION_STYLE_URL: env.VITE_LOCATION_STYLE_URL + '?key=private',
    VITE_APPSYNC_REALTIME_URL: 'wss://other.appsync-realtime-api.test-1.amazonaws.com/graphql' }))
    .toEqual({ map: null, feed: null })
})
