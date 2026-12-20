import { afterEach, expect, it, vi } from 'vitest'

afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); vi.resetModules() })

it('never sends credentials when the client is missing', async () => {
  vi.stubEnv('VITE_COGNITO_CLIENT_ID', '')
  const send = vi.fn()
  vi.stubGlobal('fetch', send)
  const { signIn } = await import('./cognito')
  await expect(signIn('staff@example.test', 'test')).rejects.toThrow()
  expect(send).not.toHaveBeenCalled()
})

it('uses Cognito password auth, accepts only a completed ID token sign-in and fails closed', async () => {
  vi.stubEnv('VITE_COGNITO_CLIENT_ID', 'example')
  vi.stubEnv('VITE_COGNITO_REGION', 'ap-southeast-2')
  const send = vi.fn().mockResolvedValueOnce(Response.json({ AuthenticationResult: { IdToken: 'id', AccessToken: 'access' } }))
    .mockResolvedValueOnce(Response.json({ ChallengeName: 'NEW_PASSWORD_REQUIRED' }))
    .mockResolvedValueOnce(Response.json({ AuthenticationResult: { AccessToken: 'access' } }))
    .mockResolvedValueOnce(new Response(null, { status: 400 }))
  vi.stubGlobal('fetch', send)
  const { signIn } = await import('./cognito')
  const login = () => signIn('staff@example.test', 'test')
  expect(await login()).toBe('id')
  expect(JSON.parse(send.mock.calls[0]![1].body)).toEqual({ AuthFlow: 'USER_PASSWORD_AUTH', ClientId: 'example',
    AuthParameters: { USERNAME: 'staff@example.test', PASSWORD: 'test' } })
  expect(await login()).toBeNull()
  await expect(login()).rejects.toThrow()
  await expect(login()).rejects.toThrow()
})
