# Garmahat: research and feasibility

Final version, checked against live sources on 2026-12-15. Design: `docs/superpowers/specs/2026-12-15-garmahat-design.md`.

## Verdict

**Feasible, allowed, and different from what exists, as long as we lead with warmth logistics, not rescue.**

- Delhi already has an official rescue system: DUSIB's **Rain Basera** app (since 2015), the **14461** helpline and night vans. Its results aren't published. It also tackles a problem that isn't mainly a shortage of beds.
- **The evidence points to a gap in where warmth reaches people:**
  - beds sit mostly empty while people sleep where they need or feel safe to be;
  - many refuse shelters;
  - shelters lack clean blankets and food;
  - NGOs coordinate by hand.
- Food rescue and blanket drives exist **separately**. We found **no** service that matches a citizen's actual items to live needs with proof of delivery, and none that coordinates many NGOs on one dispatch.
- **Renamed** from "Raat Basera" to **Garmahat**, because the official app is called "Rain Basera".

---

## 1. The event (WeMakeDevs × AWS Winter Hacks)

- **When and where:** Dec 17 (Thu) 8 AM to Dec 20 (Sun) midnight IST, 2026. Online.
- **Who:** university students in India, aged 18+, teams of 1–4. **Student verification on AWS Builder Center is required before Dec 17, 8 AM IST**, plus check-in on the event page.
- **Theme:** "Winter and the festive season": *"make winter easier for someone or bring a little festive cheer."* The page doesn't say whether off-theme entries are penalised.
- **Judging (no weights published):**
  - Idea and impact;
  - Built on AWS ("mandatory to win a prize", and it must be shown in the video);
  - Design and usability;
  - Execution ("Does it work? Not perfect, not polished. Working.");
  - Demo video (3 minutes or less, YouTube, public or unlisted). There's no live demo.
- **Submission:** a public repo, the video, and a writeup covering the problem, the build, where AWS fits, and the AI tools used.
- **Rules:**
  - Planning and learning before the start are encouraged.
  - **Old projects and repo history from before the event disqualify the team.**
  - Public APIs, open-source libraries and templates are allowed with credit and a licence that permits use.
  - AI tools are allowed but must be listed.
  - The rules page was last updated Dec 8, 2026.
- **Prizes:** AWS credits ($3,000 for 1st, $1,000 each for 2nd–8th). Separately, up to 10 Amazon fast-track interviews for students graduating in 2027 or 2028.
- **The event page's own "Blanket Run" idea:** hard part = *"Keeping stock accurate when two volunteers claim the same bundle or a shelter's needs change mid-route."* Suggested stack: Amplify, Lambda, DynamoDB.
- **What earlier stops of this tour rewarded** (First Commit: 1,180 projects for 7 prizes; Environmental Hacks):
  - one named person at one specific moment;
  - rules in code making the decisions, with AI only writing the wording;
  - a demo judges can replay without logging in;
  - measured numbers;
  - 8–15 AWS services.

Sources: [event page](https://www.wemakedevs.org/aws/winter), [rules](https://www.wemakedevs.org/aws/rules), [First Commit winners](https://www.wemakedevs.org/aws/first-commit/projects), [Env Hacks winners](https://www.wemakedevs.org/aws/env/projects)

## 2. Delhi's official system and what's known about results

| Fact | Source |
|---|---|
| 197 permanent DUSIB shelters, plus about 250 temporary "pagoda" tents in winter (2025–26) | [NewsMill/ANI, Jan 2026](https://thenewsmill.com/2026/01/delhi-govt-steps-up-winter-relief-measures-for-homeless/) |
| GPS rescue vans 10 PM–4 AM, 24×7 control room, Rain Basera app for reporting | [ThePrint](https://theprint.in/india/delhi-govt-to-roll-out-250-temporary-winter-shelters-for-homeless-on-november-15/2778790), [eGov 2015](https://egov.eletsonline.com/2015/12/delhi-govt-will-rescue-homeless-via-mobile-app/) |
| Control room: toll-free 14461, WhatsApp 9871013284. App by missed call to 8826400500. | [delhishelterboard.in](https://delhishelterboard.in/) |
| **The only published rescue figure:** about 75 people rescued from the AIIMS-Safdarjung area (Jan 2026) | [NewsMill/ANI](https://thenewsmill.com/2026/01/delhi-govt-expands-night-shelters-on-cm-rekha-guptas-directions-amid-severe-cold/) |
| **No public totals** for app reports, control-room calls or response times. App usage unknown: the Play Store page couldn't be fetched, and you saw very few reviews. | — |
| Capacity claims conflict: ~9,000 to ~20,000. Homeless population: 16,760 official vs ~3 lakh NGO estimate. | [Article 14](https://tribe.article-14.com/post/how-govt-in-india-s-capital-keeps-homeless-out-of-shelters-by-insisting-on-ids-phone-numbers-67e0cbb7de7ab), [DNA](https://www.dnaindia.com/delhi/report-why-homeless-prefer-to-sleep-on-roads-than-in-night-shelters-2575443) |

## 3. The mismatch: empty beds, people elsewhere

- **Occupancy (DUSIB public report, night of 14 Dec 2026):** the first 30 permanent shelters held **1,064 people in 4,990 places, about 21%**. One held 10 people in 540 places. Caveats: column meanings were inferred, and it's early winter ([DUSIB occupancy report](https://www.delhishelterboard.in/occupancy-report/)).
- **Overflow where people are:** the AIIMS-Safdarjung subway, listed capacity 0, held **210 people**. Tents near hospitals were over capacity. In **Jan 2026 the Delhi High Court** ordered hospital subways converted into shelters because shelters there were packed ([LiveLaw](https://www.livelaw.in/high-court/delhi-high-court/delhi-high-court-emergency-shelter-medical-care-519073)).
- **Why people avoid shelters:**
  - demands for ID or a phone number, despite DUSIB saying they're not required;
  - theft, lice and bedbugs, fights, distance.
  - Sources: [Article 14](https://tribe.article-14.com/post/how-govt-in-india-s-capital-keeps-homeless-out-of-shelters-by-insisting-on-ids-phone-numbers-67e0cbb7de7ab), [The Quint](https://www.thequint.com/news/india/delhi-homeless-shelter-prefer-roadside-cold), [ThePrint](https://theprint.in/india/governance/delhis-homeless-prefer-cold-nights-on-the-streets-to-government-shelters/202656)
- **Refusals:** about 1,167 people refused repeated rescue attempts ([DNA](https://www.dnaindia.com/delhi/report-why-homeless-prefer-to-sleep-on-roads-than-in-night-shelters-2575443); older figure). An NGO supervisor says rescue-and-drop fails because people return the next day ([The Patriot, Dec 2024](https://thepatriot.in/delhi-ncr/false-promises-freezing-nights-delhi-shelter-boards-claims-exposed-62638/amp)).
- **Shelter conditions:**
  - a minister's inspection (June 2025) found ghost employees, poor hygiene and security gaps ([Tribune](https://www.tribuneindia.com/news/delhi/govt-cracks-down-on-irregularities-at-night-shelters-in-delhi));
  - advocates report worn, unclean blankets, too little food and weak coordination between agencies ([IDR, Jan 2025](https://idronline.org/article/urban/the-toll-of-coldwaves-on-urban-homeless-populations/)).
- **Deaths:** an NGO (CHD/NFHHR) counted **474 homeless deaths** between 15 Nov 2024 and 10 Jan 2025. **DUSIB disputes that cold was the cause.** The NHRC took suo motu cognisance.
  - Sources: [IDR](https://idronline.org/article/urban/the-toll-of-coldwaves-on-urban-homeless-populations/), [The Quint](https://www.thequint.com/news/india/homeless-people-deaths-delhi-cold-winter-claims-ngo-chd-dusib-denial-delhi-police), [Free Press Journal](https://www.freepressjournal.in/amp/india/nhrc-takes-suo-motu-cognizance-of-474-homeless-deaths-in-delhi-during-winter-season)
  - **Always quote it as "NGO count, disputed".**

**What this means for the design:** don't own beds or rescue. Own **warmth that reaches people where they are**, plus supplies to the NGO-run shelters that ask for them, plus **measuring the night**.

## 4. What already exists

| Area | Existing | Gap Garmahat fills |
|---|---|---|
| Rescue | DUSIB app, helpline and vans (results unpublished) | One-tap hand-off, NGO blanket and meal now, merged duplicate reports, a "did help arrive?" follow-up |
| NGO outreach | Sofia Educational & Welfare Society (2 night patrols, about 2,000 blankets a season), Raahgiri Foundation, Aapke Saath Foundation, Wishes and Blessings ("6 Weeks of Warmth"), CHD (advocacy). Coordinated by hand. ([The Week, Jan 2026](https://www.theweek.in/wire-updates/national/2026/01/04/delhi-ngos-intensify-rescue-efforts-medical-outreach-for-vulnerable-amid-biting-cold.html), [The Logical Indian](https://thelogicalindian.com/turning-winter-into-warmth-wishes-and-blessings-steps-up-relief-for-north-indias-most-vulnerable/)) | One shared dispatch across orgs: no overlap, claims, deadlines, a live map |
| Wedding food | [Feeding India pickup form](https://www.wedmegood.com/feeding-india) (2026 status unconfirmed), [Robin Hood Army](https://en.wikipedia.org/wiki/Robin_Hood_Army) (WhatsApp; volunteers pay their own costs), [Pick'n'Treat](https://theprint.in/ani-press-releases/urban-pulse-innovations-pvt-ltd-launches-pickntreat-mobile-app-to-tackle-indias-food-waste-and-hunger-crisis/2365216), FSSAI IFSA, student prototypes such as [SwaadSetu](https://devfolio.co/projects/swaadsetu-4d6f) | Deadline dispatch based on when food stops being safe, FSSAI record, linked to live meal needs |
| Blankets | [Donatekart](https://donatekart.com/howitworks) (you pay, they buy and deliver new items), give.do and Milaap fundraisers, [Goonj](https://goonj.org/wp-content/uploads/2018/09/FAQsA.pdf) (drop-off centres) | **A citizen's own item matched to a live need, with chain of custody and "your blanket reached…"** |
| Other cities | No comparable shelter or warmth app found | — |

Claim novelty carefully: say "we didn't find…", never "first ever".

## 5. Rules and data we build on

- **FSSAI (Recovery and Distribution of Surplus Food) Regulations, 2019:**
  - good-faith donors are protected;
  - **distribution agencies must register with FSSAI**;
  - **Schedule 2 donation records** (donor, recipient, date, product, batch).
  - Compliance date moved to 1 Jan 2021.
  - Schedule 1 time and temperature limits are **not yet verified**.
  - Sources: [FSSAI release](https://www.fssai.gov.in/upload/uploadfiles/files/Press_Release_Gazette_Notification_Surplus_Food_06_08_2019.pdf), [S.S. Rana](https://ssrana.in/articles/fssai-food-donation-regulations/), [IFSA partners](https://sharefood.fssai.gov.in/partner.html)
- **DUSIB occupancy report:**
  - public, refreshed daily, marked "Beta";
  - per shelter: code, name and location text, type, capacity, 7-day and 30-day occupancy, agency and division contacts;
  - **no coordinates, no API**, caretaker fields often blank;
  - figures disputed by NGOs.
  - **Use:** a credited snapshot; **never contact the listed numbers**.
- **NGO Darpan:**
  - a public search portal with IDs like `AB/2010/0001234`;
  - **the ID is self-declared, not proof of vetting**;
  - **no official API**, so check by hand ([ngodarpan.gov.in](https://ngodarpan.gov.in)).

## 6. AWS feasibility (us-east-1)

| Service | Status |
|---|---|
| S3 Vectors | GA Dec 2025; us-east-1 and Mumbai; 31 regions by Mar 2026 ([AWS](https://aws.amazon.com/about-aws/whats-new/2025/12/amazon-s3-vectors-generally-available)) |
| Polly Hindi | **Kajal**, neural, bilingual Hindi and Indian English, available in us-east-1 ([voices](https://docs.aws.amazon.com/polly/latest/dg/available-voices.html)) |
| Transcribe Hindi | hi-IN, batch and streaming ([languages](https://docs.aws.amazon.com/transcribe/latest/dg/supported-languages.html)) |
| Bedrock Nova and Titan, Rekognition, Location, Step Functions, AppSync, DynamoDB, EventBridge, SNS, SES, Amplify, Cognito | Standard in us-east-1 (not re-checked one by one) |
| Credits | New accounts get up to $200; more can be requested from the organisers |

## 7. Do and don't

**Do:**
- Lead with blankets and food.
- Hand rescue off to DUSIB.
- Credit DUSIB data.
- Use fictional NGOs.
- Label simulated data.
- Send every alert to team phones.
- Cache AI outputs for the public replay.
- List the AI tools used.

**Don't:**
- Present it as an official service or use "Rain/Raat Basera" or DUSIB branding.
- Allocate beds.
- Contact real shelter numbers.
- Show faces.
- Claim partnerships or "first ever".
- Quote death figures without "NGO count, disputed".

## 8. Still unverified
- The Rain Basera app's current features and usage.
- FSSAI Schedule 1 limits.
- Whether Feeding India's wedding pickup is active in 2026.
- The reuse terms for DUSIB data (ask organisers).
- A dated wedding-food-waste source.
