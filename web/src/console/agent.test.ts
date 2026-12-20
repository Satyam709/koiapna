import { afterEach, expect, it, vi } from 'vitest'
import { ask } from './agent'

afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs() })

it('sends just the question to the separate AI-7 URL and handles unavailable data', async () => {
  const send = vi.fn().mockResolvedValueOnce(Response.json({ answer: 'test', tools_used: [], source: 'tools' }))
    .mockResolvedValueOnce(Response.json({ answer: 'test', tools_used: [], source: 'unavailable' }))
  vi.stubGlobal('fetch', send)
  const query = () => ask('test', ' सवाल ', new AbortController().signal)
  vi.stubEnv('VITE_AGENT_ASK_URL', 'https://untrusted.example/agent/ask')
  await expect(query()).rejects.toThrow()
  expect(send).not.toHaveBeenCalled()
  vi.stubEnv('VITE_AGENT_ASK_URL', 'https://example.execute-api.test-1.amazonaws.com/agent/ask')
  expect(await query()).toBe('test')
  expect(JSON.parse(send.mock.calls[0]![1].body)).toEqual({ question: 'सवाल' })
  expect(send.mock.calls[0]![1].headers.Authorization).toBe('Bearer test')
  await expect(query()).rejects.toThrow()
})
