import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, Route, Routes } from 'react-router'
import { Home } from './features/home/Home'
import { messages, type Language } from './lib/i18n'
import './style.css'

function App() {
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
      <Route path="/" element={<Home copy={copy} />} />
      <Route path="*" element={<main><h1>{copy.missing}</h1><Link to="/">{copy.home}</Link></main>} />
    </Routes>
  </>
}

createRoot(document.getElementById('root')!).render(<BrowserRouter><App /></BrowserRouter>)
