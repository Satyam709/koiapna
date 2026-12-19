import { Volunteer } from './volunteer/Volunteer'
import { Rescue } from './features/food/Rescue'
import { StreetReport } from './features/street-report/StreetReport'
import { lazy, Suspense, useLayoutEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, Route, Routes, useLocation } from 'react-router'
import { Home } from './features/home/Home'
import { GiveWarmth } from './features/give-warmth/GiveWarmth'
import { ItemPage } from './features/give-warmth/ItemPage'
import type { Receipt } from './features/give-warmth/donationReducer'
import { messages, type Language } from './lib/i18n'
import './style.css'

const Dashboard = lazy(() => import('./console/Dashboard'))
const Replay = lazy(() => import('./console/Replay'))

function preferredLanguage(): Language {
  try {
    return localStorage.getItem('language') === 'hi' ? 'hi' : 'en'
  } catch {
    return 'en'
  }
}

function App() {
  const [receipt, setReceipt] = useState<Receipt>()
  const [language, setLanguage] = useState<Language>(preferredLanguage)
  const { pathname } = useLocation()
  const previous = useRef(pathname)
  const content = useRef<HTMLDivElement>(null)
  const copy = messages[language]
  const next = language === 'en' ? 'hi' : 'en'
  useLayoutEffect(() => {
    document.documentElement.lang = language
    try { localStorage.setItem('language', language) } catch { /* Session-only preference. */ }
  }, [language])

  useLayoutEffect(() => {
    const root = content.current!
    const navigated = previous.current !== pathname
    previous.current = pathname
    if (navigated) {
      root.focus({ preventScroll: true })
      window.scrollTo(0, 0)
    }
    // Lazy routes initially render a loading message. Only move focus if
    // the user has not moved on while waiting for the new screen.
    const update = () => {
      const heading = root.querySelector('h1')
      const view = pathname.split('/')[2]
      const tabs = copy.desk.tabs
      const title = pathname.startsWith('/coordinator/') && view && Object.hasOwn(tabs, view)
        ? tabs[view as keyof typeof tabs] : heading?.textContent || copy.food.loading
      document.title = title + ' · ' + copy.brand
      if (heading && document.activeElement === root) {
        heading.tabIndex = -1
        heading.focus({ preventScroll: true })
      }
      return !!heading
    }
    if (update()) return
    const observer = new MutationObserver(() => { if (update()) observer.disconnect() })
    observer.observe(root, { childList: true, subtree: true })
    return () => observer.disconnect()
  }, [pathname, copy])

  return <>
    <a href="#content" className="skip-link">{copy.skip}</a>
    <header>
      <Link to="/"><img src="/mark.svg" alt="" width="40" />{copy.brand}</Link>
      <button lang={next} onClick={() => setLanguage(next)}>
        {messages[next].language}
      </button>
    </header>
    <div id="content" ref={content} tabIndex={-1}>
      <Routes>
        <Route path="/coordinator/:view?/:id?" element={<Suspense fallback={<main role="status">{copy.food.loading}</main>}><Dashboard copy={copy} /></Suspense>} />
        <Route path="/replay/:replayId?" element={<Suspense fallback={<main role="status">{copy.food.loading}</main>}><Replay copy={copy} /></Suspense>} />
        <Route path="/volunteer/:taskId?" element={<Volunteer copy={copy} />} />
        <Route path="/food-rescue" element={<Rescue copy={copy} page="title" />} />
        <Route path="/needs" element={<Rescue copy={copy} page="needs" />} />
        <Route path="/scan" element={<Rescue copy={copy} page="scan" />} />
        <Route path="/" element={<Home copy={copy} />} />
        <Route path="/street-report" element={<StreetReport key="form" copy={copy} language={language} />} />
        <Route path="/street-report/:caseId/followup" element={<StreetReport key="followup" copy={copy} language={language} />} />
        <Route path="/give-warmth" element={<GiveWarmth copy={copy} language={language} onCreated={setReceipt} />} />
        <Route path="/give-warmth/success/:itemCode" element={<ItemPage language={language} step="code" copy={copy} receipt={receipt} />} />
        <Route path="/track/:itemCode" element={<ItemPage language={language} step="tracking" copy={copy} />} />
        <Route path="*" element={<main><h1>{copy.missing}</h1><Link to="/">{copy.home}</Link></main>} />
      </Routes>
    </div>
  </>
}

createRoot(document.getElementById('root')!).render(<BrowserRouter><App /></BrowserRouter>)
