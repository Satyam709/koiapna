import type { coordinatorConfig } from '../../coordinatorConfig'

declare const __COORDINATOR__: ReturnType<typeof coordinatorConfig>

// Keep the lazy map entry point in builds even when this stage uses the list.
export const settings = Object.freeze(__COORDINATOR__)
