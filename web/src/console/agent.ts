// AI-7 is a separate HTTP API. See services/ai/agent.template.yaml and
// garmahat_ai/handlers/agent.py on main. Never forward the dashboard snapshot.
export const maxQuestion = 500

export function agentEndpoint(raw?: string) {
  if (raw && /^https:\/\/[a-z0-9]+\.execute-api\.[a-z0-9-]+\.amazonaws\.com\/(?:[\w-]+\/)?agent\/ask$/.test(raw)) return raw
}

export async function ask(token: string, question: string, signal: AbortSignal) {
  const endpoint = agentEndpoint(import.meta.env.VITE_AGENT_ASK_URL)
  if (!endpoint || !token || !question.trim() || question.length > maxQuestion) throw new Error('unavailable')
  const response = await fetch(endpoint, {
    method: 'POST', credentials: 'omit', redirect: 'error', cache: 'no-store', referrerPolicy: 'no-referrer',
    headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
    body: JSON.stringify({ question: question.trim() }),
    signal: AbortSignal.any([signal, AbortSignal.timeout(30000)]),
  })
  if (!response.ok) throw new Error('request failed')
  const data = await response.json()
  if (typeof data?.answer !== 'string' || !data.answer.trim() || !Array.isArray(data.tools_used) ||
    typeof data.source !== 'string' || data.source === 'unavailable') throw new Error('no answer')
  return data.answer as string
}
