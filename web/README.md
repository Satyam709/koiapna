# Garmahat web

Use Node 20.19+ or 22.12+ and run these commands from web/. The checkout must
include the sibling contracts/ts and contracts/fixtures directories.

- `npm ci` installs the locked dependencies.
- `npm run dev:mock` forces MSW. WEB-1 covers GET /health only.
- `npm run dev` defaults to mocks. For live development set VITE_API=live
  and VITE_API_URL in .env.local. The URL defaults to same origin.
- `npm test` runs Vitest. `npm run build` type-checks and builds the live PWA.
- `PLAYWRIGHT_BROWSERS_PATH=0 npx playwright install chromium --only-shell` then `npm run e2e:mock`
  runs the 360px browser tests.
- `npm run preview` serves the production build. Use a different origin
  from the development server so service worker scopes stay separate.

Import api from src/lib/api.ts. Create one send function with api.postAction()
per submission and reuse it with the same path and body for retries. For a
persisted action pass its saved UUID to api.postAction(key). Never reuse a key
for a new submission. Request paths and bodies come from contracts/ts/api.d.ts.

Production caches static shell assets only. Live API requests require connectivity.
