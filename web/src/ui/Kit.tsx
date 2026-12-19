import type { ComponentProps, ReactNode, Ref } from 'react'

const paths = {
  arrow: 'M4 12h16m-7-7 7 7-7 7',
  diagonal: 'M5 19 19 5M6 5h13v13',
  down: 'M12 4v16m-7-7 7 7 7-7',
  globe: 'M2 12a10 10 0 1 0 20 0 10 10 0 1 0-20 0m0 0h20M12 2c-6 5-6 15 0 20 6-5 6-15 0-20',
  menu: 'M3 5h18M3 12h18M3 19h18',
  close: 'M5 5l14 14M19 5 5 19',
  meal: 'M2 13h20c-1 4-4 7-8 7h-4c-4 0-7-3-8-7ZM7 10c2-3-2-4 0-6m5 6c2-3-2-4 0-8m5 8c2-3-2-4 0-6',
  pin: 'M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0Zm-5 0a3 3 0 1 0-6 0 3 3 0 0 0 6 0',
  people: 'M15 21v-2a5 5 0 0 0-5-5H7a5 5 0 0 0-5 5v2M12 7a3.5 3.5 0 1 1-7 0 3.5 3.5 0 0 1 7 0Zm4-3a3.5 3.5 0 0 1 0 7m1 3a5 5 0 0 1 5 5v2',
  heart: 'M12 21 3.5 12.3C-2 6 6-1 12 6c6-7 14 0 8.5 6.3Z',
  clock: 'M2 12a10 10 0 1 0 20 0 10 10 0 1 0-20 0m10-6v6l4 2',
  blanket: 'M4 5h13a4 4 0 0 1 0 8H7a2 2 0 0 1 0-4h10M7 13a3 3 0 0 0 0 6h14M10 5v10l2-2 2 2V5',
  grid: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  list: 'M8 5h13M8 12h13M8 19h13M3 5h.5M3 12h.5M3 19h.5',
  activity: 'M2 12h5l3-8 4 16 3-8h5',
  refresh: 'M20 10a8 8 0 1 0 0 5m0-11v6h-6',
  camera: 'M3 7h4l2-3h6l2 3h4v13H3zM16 13a4 4 0 1 1-8 0 4 4 0 0 1 8 0',
  photo: 'M3 3h18v18H3zM3 17l5-5 4 4 4-5 5 6M11 8a2 2 0 1 1-4 0 2 2 0 0 1 4 0',
  mic: 'M9 5a3 3 0 1 1 6 0v7a3 3 0 1 1-6 0zM5 11a7 7 0 0 0 14 0m-7 7v4m-4 0h8',
}

export function Icon({ name, size = 20 }: { name: keyof typeof paths; size?: number }) {
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
    <path d={paths[name]} />
  </svg>
}

export function Button({ icon, children, ...props }: ComponentProps<'button'> & { icon?: keyof typeof paths }) {
  return <button type="button" {...props}>{icon && <Icon name={icon} size={18} />}{children}</button>
}

export function Badge({ children }: { children: ReactNode }) {
  return <small className="badge">{children}</small>
}

export function Dialog({ dialogRef, title, drawer, children }: {
  dialogRef: Ref<HTMLDialogElement>; title: string; drawer?: boolean; children: ReactNode
}) {
  return <dialog ref={dialogRef} aria-label={title} className={drawer ? 'drawer' : undefined}>{children}</dialog>
}

export function Panel({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <article className={'panel ' + className}>{children}</article>
}

export function Notice({ children, error = false }: { children: ReactNode; error?: boolean }) {
  return <p role={error ? 'alert' : 'status'}>{children}</p>
}

export function StepMeter({ current, total, label }: { current: number; total: number; label: string }) {
  return <div className="step-meter">
    <small>{label} {current} / {total}</small>
    <div aria-hidden="true">{Array.from({ length: total }, (_, i) =>
      <span key={i} className={i < current ? 'complete' : ''} />)}</div>
  </div>
}

export function Field({ label, ...props }: ComponentProps<'input'> & { label: string }) {
  return <label>{label}<input {...props} /></label>
}

export function Toast({ children }: { children: ReactNode }) {
  return <p className="notification" role="status">{children}</p>
}
