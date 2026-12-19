import { Volunteer } from './volunteer/Volunteer'
import { Rescue } from './features/food/Rescue'
import { StreetReport } from './features/street-report/StreetReport'
import { lazy, Suspense, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, Route, Routes } from 'react-router'
import { Home } from './features/home/Home'
import { GiveWarmth } from './features/give-warmth/GiveWarmth'
import { ItemPage } from './features/give-warmth/ItemPage'
import type { Receipt } from './features/give-warmth/donationReducer'
import { messages, type Language } from './lib/i18n'
import './style.css'

const Dashboard = lazy(() => import('./console/Dashboard'))
const Replay = lazy(() => import('./console/Replay'))

function App() {
  const [receipt, setReceipt] = useState<Receipt>()
  const [language, setLanguage] = useState<Language>(() =>
    localStorage.getItem('language') === 'hi' ? 'hi' : 'en')
  const copy = messages[language]
  const next = language === 'en' ? 'hi' : 'en'
  useEffect(() => {
    document.documentElement.lang = language
    document.title = copy.brand
    localStorage.setItem('language', language)
  }, [language, copy])

  return <>
    <header>
      <Link to="/"><img src="/mark.svg" alt="" width="40" />{copy.brand}</Link>
      <button lang={next} onClick={() => setLanguage(next)}>
        {next === 'hi' ? 'हिन्दी' : 'English'}
      </button>
    </header>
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
      <Route path="/give-warmth/success/:itemCode" element={<ItemPage step="code" copy={copy} language={language} receipt={receipt} />} />
      <Route path="/track/:itemCode" element={<ItemPage step="tracking" copy={copy} language={language} />} />
      <Route path="*" element={<main><h1>{copy.missing}</h1><Link to="/">{copy.home}</Link></main>} />
    </Routes>
  </>
}

createRoot(document.getElementById('root')!).render(<BrowserRouter><App /></BrowserRouter>)
