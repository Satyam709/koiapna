# Golden evaluation sets (collected after kickoff)

**Items (`items/`, at least 25 photos).** Use teammates' own blankets, jackets, sweaters, caps and socks. Add one row per photo to `labels.csv`:

- `file`: the photo's file name.
- `decision`: what a careful human would decide: `accept`, `wash_first`, `reject` or `needs_review`.
- `condition`: `new`, `good`, `worn` or `torn`.

Cover every rule: at least 3 torn items, 3 stained, 3 non-warm items (a bag, a towel), 2 blank or dark frames, and child sizes.

**Triage (`triage/`, at least 20 photos).** Use only **consenting teammates** (sitting, lying under a blanket, standing) or **openly licensed** images, and record each licence in this file. **Never photograph real homeless people.** Add one row per photo:

- `file`: the photo's file name.
- `faces`: the number of visible faces.
- `child`: `1` if a child is in the photo (openly licensed images only), else `0`.

Run the evals with live AWS credentials:

```
make eval-items
make eval-triage
```

Photos of people stay out of git: `.gitignore` excludes `triage/*.jpg`. Share them in the team drive.
