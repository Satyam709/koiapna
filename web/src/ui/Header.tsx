import { useRef, useState } from 'react'
import { Link, NavLink, useLocation } from 'react-router'
import { messages, type Copy, type Language } from '../lib/i18n'
import { Button, Dialog } from './Kit'

export function Header({ copy, next, switchLanguage }: { copy: Copy; next: Language; switchLanguage: () => void }) {
  const drawer = useRef<HTMLDialogElement>(null)
  const { pathname } = useLocation()
  const t = copy.ui
  const [section, setSection] = useState<'menu' | 'tools' | 'help'>('menu')
  function show(nextSection: typeof section) {
    setSection(nextSection)
    drawer.current?.showModal()
  }
  const close = () => drawer.current?.close()
  return <header className="masthead">
    <div className="wrap">
      <Link className="brand" to="/"><img src="/mark.svg" alt="" width="38" height="38" />{copy.brand}</Link>
      <nav aria-label={t.menu}>
        <NavLink to="/">{t.home}</NavLink>
        {pathname === '/' ? <>
          <a href="#ways">{t.ways}</a><a href="#impact">{t.impact}</a>
        </> : <button aria-haspopup="dialog" onClick={() => show('help')}>{t.help}</button>}
        <button aria-haspopup="dialog" onClick={() => show('tools')}>{t.tools}</button>
      </nav>
      <Button icon="globe" className="language" lang={next} onClick={switchLanguage}>{messages[next].language}</Button>
      <Button icon="menu" aria-haspopup="dialog" className="menu-toggle" aria-label={t.menu}
        onClick={() => show('menu')} />
    </div>
    <Dialog drawer dialogRef={drawer} title={t[section]}>
      <Button icon="close" aria-label={t.close} onClick={close} />
      <nav onClick={event => { if ((event.target as Element).closest('a')) close() }}>
        <NavLink to="/">{t.home}</NavLink>
        {section !== 'tools' && <>
          <small>{t.help}</small>
          <NavLink to="/give-warmth">{copy.donation.title}</NavLink>
          <NavLink to="/food-rescue">{copy.food.title}</NavLink>
          <NavLink to="/street-report">{copy.report.title}</NavLink>
          <NavLink to="/volunteer">{copy.volunteer.title}</NavLink>
        </>}
        {section !== 'help' && <>
          <small>{t.tools}</small>
          <NavLink to="/needs">{copy.food.needs}</NavLink>
          <NavLink to="/scan">{copy.food.scan}</NavLink>
          <NavLink to="/coordinator">{copy.desk.title}</NavLink>
          <NavLink to="/replay">{copy.desk.replay}</NavLink>
        </>}
      </nav>
    </Dialog>
  </header>
}
