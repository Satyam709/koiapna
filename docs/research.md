# Research

Why we built KoiApna this way, with sources. Checked on 15 December 2026.

## What we found

**Beds sit empty while people sleep elsewhere.** On the night of 14 December 2026, the first 30 permanent shelters in DUSIB's public report held 1,064 people in 4,990 places, about 21%. The AIIMS–Safdarjung subway, with a listed capacity of 0, held 210. ([DUSIB occupancy report](https://www.delhishelterboard.in/occupancy-report/)) In January 2026 the Delhi High Court ordered hospital subways turned into shelters. ([LiveLaw](https://www.livelaw.in/high-court/delhi-high-court/delhi-high-court-emergency-shelter-medical-care-519073))

*We inferred the meaning of the report's columns, it covers early winter, and NGOs dispute DUSIB's figures.*

**People have reasons to avoid shelters.** They describe demands for ID or a phone number (DUSIB says neither is required), theft, bedbugs, fights and distance. ([Article 14](https://tribe.article-14.com/post/how-govt-in-india-s-capital-keeps-homeless-out-of-shelters-by-insisting-on-ids-phone-numbers-67e0cbb7de7ab), [The Quint](https://www.thequint.com/news/india/delhi-homeless-shelter-prefer-roadside-cold), [ThePrint](https://theprint.in/india/governance/delhis-homeless-prefer-cold-nights-on-the-streets-to-government-shelters/202656)) One NGO supervisor says rescue-and-drop fails because people return to the street the next day. ([The Patriot](https://thepatriot.in/delhi-ncr/false-promises-freezing-nights-delhi-shelter-boards-claims-exposed-62638/amp))

**Shelters need supplies.** Advocates report worn, unclean blankets, too little food and weak coordination. ([IDR](https://idronline.org/article/urban/the-toll-of-coldwaves-on-urban-homeless-populations/))

**Nobody publishes how the night went.** We found no public totals for reports, calls or response times. The only rescue figure we found was about 75 people near AIIMS in January 2026. ([NewsMill/ANI](https://thenewsmill.com/2026/01/delhi-govt-expands-night-shelters-on-cm-rekha-guptas-directions-amid-severe-cold/))

**The stakes are high, and the numbers contested.** An NGO counted 474 homeless deaths between 15 November 2024 and 10 January 2025. DUSIB disputes that cold was the cause. ([IDR](https://idronline.org/article/urban/the-toll-of-coldwaves-on-urban-homeless-populations/), [The Quint](https://www.thequint.com/news/india/homeless-people-deaths-delhi-cold-winter-claims-ngo-chd-dusib-denial-delhi-police))

## What already exists

| Area | Today | What KoiApna adds |
|---|---|---|
| Rescue | DUSIB's Rain Basera app, the 14461 helpline and night vans | A one-tap hand-off, a blanket and meal now, and a "did help arrive?" follow-up |
| NGO patrols | Several groups, [coordinated by hand](https://www.theweek.in/wire-updates/national/2026/01/04/delhi-ngos-intensify-rescue-efforts-medical-outreach-for-vulnerable-amid-biting-cold.html) | One shared dispatch, with no double trips |
| Surplus food | [Feeding India](https://www.wedmegood.com/feeding-india), [Robin Hood Army](https://en.wikipedia.org/wiki/Robin_Hood_Army) | Delivery against a safety deadline, matched to live meal needs |
| Blankets | [Donatekart](https://donatekart.com/howitworks) (you pay, they buy), [Goonj](https://goonj.org/wp-content/uploads/2018/09/FAQsA.pdf) (drop-off centres) | Your own blanket, matched to a need and tracked until it is handed over |

We didn't find a service that matches a citizen's own items to live needs and proves delivery.

## What we decided

| Decision | Why |
|---|---|
| Move warmth, don't allocate beds | Beds weren't the main gap, and shelters run by government contractors control their own admissions |
| Hand rescue to 14461 | It is the official service, and we shouldn't duplicate it |
| One engine for all four flows | A single van trip can carry blankets and food, and each guarantee is built once |
| AI gives facts, rules decide | Decisions about people and food must be explainable and repeatable |
| Only vetted volunteers meet people | The public can give and report, but never gets a task involving a vulnerable person |
| "Refused shelter, still got a blanket" counts as help | It is a common outcome, and we found nobody measuring it |

## Rules and data

- **Surplus food:** India's 2019 FSSAI rules protect good-faith donors, require distributors to register, and define a donation record. In KoiApna, only volunteers from registered organisations carry food, and each food offer can export a record in that style. ([FSSAI](https://www.fssai.gov.in/upload/uploadfiles/files/Press_Release_Gazette_Notification_Surplus_Food_06_08_2019.pdf), [S.S. Rana](https://ssrana.in/articles/fssai-food-donation-regulations/)) The exact time and temperature limits in Schedule 1 still need checking.
- **Shelter data:** a one-time DUSIB snapshot with every contact detail removed. See the [data credits](../data/CREDITS.md). Reuse terms are not stated.
- **NGO IDs:** a [Darpan ID](https://ngodarpan.gov.in) is self-declared, so it should be checked by hand and not treated as proof of vetting.
