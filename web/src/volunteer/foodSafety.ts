import type { Task } from './api'

// The backend accepts arrival exactly at safe_until. The dispatch deadline
// can be earlier and says nothing about whether the food is unsafe.
export function unsafeMeal(task: Pick<Task, 'kind' | 'status' | 'safe_until'>, pickupRecorded: boolean, now: number) {
  if (task.kind !== 'meals') return false
  if (task.status === 'expired') return pickupRecorded
  return (task.status === 'picked' || (task.status === 'claimed' && pickupRecorded))
    && task.safe_until !== null && now > Date.parse(task.safe_until)
}
