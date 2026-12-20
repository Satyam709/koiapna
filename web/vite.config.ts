import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { loadEnv } from 'vite'
import { coordinatorConfig } from './coordinatorConfig'
import { defineConfig } from 'vitest/config'
import { VitePWA } from 'vite-plugin-pwa'
import { resolve } from 'node:path'

export default defineConfig(({ mode, command }) => {
  const settings = coordinatorConfig(loadEnv(mode, process.cwd(), 'VITE_'))
  if (command === 'build') {
    console.info('Coordinator map:', settings.map ? 'configured' : 'list only',
      '| live feed:', settings.feed ? 'configured' : 'polling')
  }
  return {
    define: { __COORDINATOR__: JSON.stringify(settings) },
    server: { fs: { allow: ['.', '../contracts/fixtures', '../contracts/ts'].map(p => resolve(p)) } },
    test: { include: ['src/**/*.test.ts'] },
    plugins: [{
      name: 'msw-dev-worker',
      configureServer(server) {
        const path = createRequire(import.meta.url).resolve('msw/mockServiceWorker.js')
        const script = readFileSync(path)
        server.middlewares.use('/mockServiceWorker.js', (_, res) => {
          res.setHeader('Content-Type', 'application/javascript')
          res.end(script)
        })
      },
    }, VitePWA({
      registerType: 'autoUpdate',
      manifest: {
        id: '/', scope: '/', lang: 'en',
        description: 'Share warm clothing and meals, report people in need and coordinate local relief.',
        name: 'Garmahat', short_name: 'Garmahat',
        theme_color: '#173b35', background_color: '#fffaf1',
        display: 'standalone', start_url: '/',
        icons: [192, 512].map(size => ({
          src: '/icon-' + size + '.png', sizes: size + 'x' + size, type: 'image/png'
        }))
      },
      workbox: {
        // Precache only the built shell. API, media and map requests stay network-only.
        cleanupOutdatedCaches: true,
        globPatterns: ['index.html', 'assets/*.{js,css,woff2,webp}', 'mark.svg', 'registerSW.js'],
        globIgnores: ['**/mockServiceWorker.js', '**/maplibre-gl-*'],
        navigateFallback: 'index.html',
        navigateFallbackAllowlist: [
          /^\/(?:food-rescue|needs|scan)?\/?$/,
          /^\/(?:give-warmth(?:\/success\/[^/]+)?|track\/[^/]+)\/?$/,
          /^\/street-report(?:\/[^/]+\/followup)?\/?$/,
          /^\/(?:volunteer|replay)(?:\/[^/]+)?\/?$/,
          /^\/coordinator(?:\/[^/]+){0,2}\/?$/,
        ],
      },
    })]
  }
})
