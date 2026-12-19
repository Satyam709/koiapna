# Garmahat design review

Full-page Chromium captures from the local MSW environment. Figures and map locations come from the demo fixtures. The mock map uses a plain background without external tiles.

| Screen | Desktop | Mobile |
|---|---|---|
| Home | [1280 px](home-1280.jpg) | [360 px](home-360.jpg) |
| Home · हिन्दी | [1280 px](home-hi-1280.jpg) | [360 px](home-hi-360.jpg) |
| Give warmth | [1280 px](donation-1280.jpg) | [360 px](donation-360.jpg) |
| Item photo | [1280 px](photo-1280.jpg) | [360 px](photo-360.jpg) |
| Donation assessment | [1280 px](assessment-1280.jpg) | [360 px](assessment-360.jpg) |
| Drop-off | [1280 px](handoff-1280.jpg) | [360 px](handoff-360.jpg) |
| Pickup request | [1280 px](pickup-1280.jpg) | [360 px](pickup-360.jpg) |
| Confirmation | [1280 px](confirmation-1280.jpg) | [360 px](confirmation-360.jpg) |
| Tracking | [1280 px](tracking-1280.jpg) | [360 px](tracking-360.jpg) |
| Street report | [1280 px](street-1280.jpg) | [360 px](street-360.jpg) |
| Follow-up | [1280 px](followup-1280.jpg) | [360 px](followup-360.jpg) |
| Food rescue | [1280 px](food-1280.jpg) | [360 px](food-360.jpg) |
| NGO needs | [1280 px](needs-1280.jpg) | [360 px](needs-360.jpg) |
| Collection point | [1280 px](scan-1280.jpg) | [360 px](scan-360.jpg) |
| Volunteer tasks | [1280 px](volunteer-1280.jpg) | [360 px](volunteer-360.jpg) |
| Coordinator dashboard | [1280 px](dashboard-1280.jpg) | [360 px](dashboard-360.jpg) |
| Coordinator dashboard · हिन्दी | [1280 px](dashboard-hi-1280.jpg) | [360 px](dashboard-hi-360.jpg) |
| Task queue | [1280 px](tasks-1280.jpg) | [360 px](tasks-360.jpg) |
| Street reports | [1280 px](cases-1280.jpg) | [360 px](cases-360.jpg) |
| Event history | [1280 px](activity-1280.jpg) | [360 px](activity-360.jpg) |
| Public replay | [1280 px](replay-1280.jpg) | [360 px](replay-360.jpg) |

## Implementation files

Paths are relative to `web/`. The screenshots are review artifacts and are excluded from the production bundle.

- Updated [e2e/accessibility.spec.ts](../e2e/accessibility.spec.ts)
- Updated [e2e/shell.spec.ts](../e2e/shell.spec.ts)
- Updated [pwa/privacy.spec.ts](../pwa/privacy.spec.ts)
- Updated [src/console/Dashboard.tsx](../src/console/Dashboard.tsx)
- Updated [src/console/MapView.tsx](../src/console/MapView.tsx)
- Updated [src/console/Metrics.tsx](../src/console/Metrics.tsx)
- Updated [src/console/Queues.tsx](../src/console/Queues.tsx)
- Updated [src/console/Replay.tsx](../src/console/Replay.tsx)
- Updated [src/console/console.css](../src/console/console.css)
- Updated [src/features/food/Needs.tsx](../src/features/food/Needs.tsx)
- Updated [src/features/food/Offer.tsx](../src/features/food/Offer.tsx)
- Updated [src/features/food/Rescue.tsx](../src/features/food/Rescue.tsx)
- Updated [src/features/food/Scan.tsx](../src/features/food/Scan.tsx)
- Updated [src/features/food/Voice.tsx](../src/features/food/Voice.tsx)
- Updated [src/features/food/food.css](../src/features/food/food.css)
- Updated [src/features/give-warmth/GiveWarmth.tsx](../src/features/give-warmth/GiveWarmth.tsx)
- Updated [src/features/give-warmth/ItemPage.tsx](../src/features/give-warmth/ItemPage.tsx)
- Updated [src/features/give-warmth/Location.tsx](../src/features/give-warmth/Location.tsx)
- Updated [src/features/give-warmth/PhotoCapture.tsx](../src/features/give-warmth/PhotoCapture.tsx)
- Updated [src/features/give-warmth/give-warmth.css](../src/features/give-warmth/give-warmth.css)
- Updated [src/features/home/Home.tsx](../src/features/home/Home.tsx)
- Updated [src/features/street-report/ReportForm.tsx](../src/features/street-report/ReportForm.tsx)
- Updated [src/features/street-report/StreetReport.tsx](../src/features/street-report/StreetReport.tsx)
- Updated [src/features/street-report/report.css](../src/features/street-report/report.css)
- Updated [src/lib/i18n.ts](../src/lib/i18n.ts)
- Updated [src/main.tsx](../src/main.tsx)
- Updated [src/style.css](../src/style.css)
- Updated [src/volunteer/Actions.tsx](../src/volunteer/Actions.tsx)
- Updated [src/volunteer/Volunteer.tsx](../src/volunteer/Volunteer.tsx)
- Updated [src/volunteer/volunteer.css](../src/volunteer/volunteer.css)
- Updated [vite.config.ts](../vite.config.ts)
- Added [src/console/markerLayout.ts](../src/console/markerLayout.ts)
- Added [src/features/home/home.css](../src/features/home/home.css)
- Added [src/features/home/warmth.webp](../src/features/home/warmth.webp)
- Added [src/ui/Header.tsx](../src/ui/Header.tsx)
- Added [src/ui/Kit.tsx](../src/ui/Kit.tsx)
- Added [src/ui/RecordTable.tsx](../src/ui/RecordTable.tsx)
- Added [src/ui/copy.ts](../src/ui/copy.ts)
- Added [src/ui/fonts/dm-sans-LICENSE.txt](../src/ui/fonts/dm-sans-LICENSE.txt)
- Added [src/ui/fonts/dm-sans-latin-wght-normal.woff2](../src/ui/fonts/dm-sans-latin-wght-normal.woff2)
- Added [src/ui/fonts/lora-LICENSE.txt](../src/ui/fonts/lora-LICENSE.txt)
- Added [src/ui/fonts/lora-latin-wght-italic.woff2](../src/ui/fonts/lora-latin-wght-italic.woff2)
- Added [src/ui/fonts/lora-latin-wght-normal.woff2](../src/ui/fonts/lora-latin-wght-normal.woff2)
- Added [src/ui/fonts/noto-sans-devanagari-LICENSE.txt](../src/ui/fonts/noto-sans-devanagari-LICENSE.txt)
- Added [src/ui/fonts/noto-sans-devanagari-devanagari-wght-normal.woff2](../src/ui/fonts/noto-sans-devanagari-devanagari-wght-normal.woff2)
