const region = import.meta.env.VITE_COGNITO_REGION?.trim()
const clientId = import.meta.env.VITE_COGNITO_CLIENT_ID?.trim()
export const canSignIn = !!region && /^[a-z]{2}-[a-z]+-\d+$/.test(region) &&
  !!clientId && /^[a-zA-Z0-9_]+$/.test(clientId)

export async function signIn(email: string, password: string) {
  if (!canSignIn) throw new Error('unconfigured')
  const response = await fetch('https://cognito-idp.' + region + '.amazonaws.com/', {
    method: 'POST', credentials: 'omit', redirect: 'error', cache: 'no-store', referrerPolicy: 'no-referrer',
    headers: {
      'Content-Type': 'application/x-amz-json-1.1',
      'X-Amz-Target': 'AWSCognitoIdentityProviderService.InitiateAuth',
    },
    body: JSON.stringify({ AuthFlow: 'USER_PASSWORD_AUTH', ClientId: clientId,
      AuthParameters: { USERNAME: email.trim(), PASSWORD: password } }),
    signal: AbortSignal.timeout(20000),
  })
  if (!response.ok) throw new Error('sign-in failed')
  const result = await response.json()
  if (result.ChallengeName) return null
  const token = result.AuthenticationResult?.IdToken
  if (typeof token !== 'string' || !token.trim()) throw new Error('missing ID token')
  return token
}
