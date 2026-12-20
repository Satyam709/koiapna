// Only the public, stage-specific coordinator settings may enter the bundle.
export function coordinatorConfig(env: Record<string, string | undefined>) {
  function endpoint(value: string | undefined, protocol: string) {
    try {
      const url = new URL(value ?? '')
      if (url.protocol === protocol && !url.username && !url.password && !url.search && !url.hash && !url.port) return url
    } catch { /* Optional or invalid configuration */ }
  }
  const style = endpoint(env.VITE_LOCATION_STYLE_URL, 'https:')
  const key = env.VITE_LOCATION_BROWSER_KEY?.trim()
  const graphql = endpoint(env.VITE_APPSYNC_GRAPHQL_URL, 'https:')
  const realtime = endpoint(env.VITE_APPSYNC_REALTIME_URL, 'wss:')
  const map = style && /^maps\.geo\.[a-z0-9-]+\.amazonaws\.com$/.test(style.hostname) && key
    ? { style: style.href, key } : null
  const feed = graphql && realtime && /^[a-z0-9-]+\.appsync-api\.[a-z0-9-]+\.amazonaws\.com$/.test(graphql.hostname)
    && realtime.hostname === graphql.hostname.replace('.appsync-api.', '.appsync-realtime-api.')
    ? { graphql: graphql.href, realtime: realtime.href } : null
  return { map, feed }
}
