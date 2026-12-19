const tails = new Map<string, Promise<void>>()

export async function runExclusive<T>(name: string, work: () => T | Promise<T>): Promise<T> {
  const locks = globalThis.navigator?.locks
  // Never retry a failed Web Lock request outside the lock.
  if (locks) return locks.request(name, work)

  // Node and browsers without Web Locks serialize by name within this realm.
  // Across unsupported tabs the queue still relies on IndexedDB transactions,
  // stable idempotency keys and server version checks.
  const previous = tails.get(name) ?? Promise.resolve()
  let release!: () => void
  const current = new Promise<void>(resolve => { release = resolve })
  tails.set(name, current)
  await previous
  try {
    return await work()
  } finally {
    release()
    if (tails.get(name) === current) tails.delete(name)
  }
}
