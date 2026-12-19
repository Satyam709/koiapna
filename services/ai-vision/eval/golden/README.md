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

## Current set: a small smoke test (Dec 20)

15 item photos and 6 triage photos, all openly licensed from Wikimedia Commons, plus 2 blank frames made locally.
It is **below the target size** (25 and 20) and has **no stained items**. Real teammate photos should replace it.

| File | Licence | Source |
|---|---|---|
| `items/item_wool-blanket_0.jpg` | CC BY 4.0 | https://commons.wikimedia.org/wiki/File:Blanket_(AM_2007.16.1-2).jpg |
| `items/item_wool-blanket_1.jpg` | CC BY-SA 4.0 | https://commons.wikimedia.org/wiki/File:3_packs_of_Leader_Super_Deluxe_Wool_Blanket_20210207.jpg |
| `items/item_folded-blankets_0.jpg` | Public domain | https://commons.wikimedia.org/wiki/File:EFTA00000980_-_Wooden_closet_holds_several_winter_coats_hanging_on_hooks_with_folded_blankets_on_the_shelf_above.jpg |
| `items/item_folded-blankets_1.jpg` | CC BY-SA 4.0 | https://commons.wikimedia.org/wiki/File:Grey_knitted_blanket.jpg |
| `items/item_woolen-socks_0.jpg` | CC BY-SA 4.0 | https://commons.wikimedia.org/wiki/File:Carape_3.jpg |
| `items/item_woolen-socks_1.jpg` | Public domain | https://commons.wikimedia.org/wiki/File:Woolen_socks_drying.JPG |
| `items/item_knitted-hat_1.jpg` | CC BY-SA 2.0 | https://commons.wikimedia.org/wiki/File:Pillar_box_with_knitted_hat,_Consett_-_geograph.org.uk_-_7606302.jpg |
| `items/item_plastic-chair_0.jpg` | CC BY-SA 3.0 | https://commons.wikimedia.org/wiki/File:Plastic_Tuinstoel.jpg |
| `items/item_plastic-chair_1.jpg` | CC BY-SA 2.0 fr | https://commons.wikimedia.org/wiki/File:Eames_chair-IMG_4624.jpg |
| `items/item_steel-cooking-pot_0.jpg` | CC BY-SA 4.0 | https://commons.wikimedia.org/wiki/File:Lota_(water_vessel_)_and_cooking_pot_(Himachal_Pradesh).jpg |
| `items/item_steel-cooking-pot_1.jpg` | CC BY-SA 4.0 | https://commons.wikimedia.org/wiki/File:Lota_(water_vessel_)_and_cooking_pot_(Himachal_Pradesh),2.jpg |
| `items/item_worn-blanket_0.jpg` | CC0 | https://commons.wikimedia.org/wiki/File:Blanket_(drawing).jpg |
| `items/torn_torn-sweater_0.jpg` (not in git: shows a person) | CC BY 2.0 | https://commons.wikimedia.org/wiki/File:Young_woman_in_yellow_sweater_poses_confidently_in_park_during_sunny_afternoon_with_serene_walkway_and_trees_in_background.jpg |
| `triage/people_people-sitting-together-outdoors_0.jpg` | Public domain | https://commons.wikimedia.org/wiki/File:Girl_sitting_on_the_backs_of_her_father_and_watching.jpg |
| `triage/people_people-sitting-together-outdoors_1.jpg` | CC BY-SA 4.0 | https://commons.wikimedia.org/wiki/File:Des_Suisses_%C3%A0_Dlem_Laghmik.jpg |
| `triage/people_people-sitting-together-outdoors_2.jpg` | CC BY-SA 4.0 | https://commons.wikimedia.org/wiki/File:DSC_8248_A_woman_and_a_young_child_sit_together_on_a_white_Honda_scooter_parked_outdoors_on_a_sunny_day.jpg |
| `triage/people_portrait-smiling-woman_0.jpg` | CC BY-SA 4.0 | https://commons.wikimedia.org/wiki/File:Water_reflection_of_a_smiling_woman_planting_rice.jpg |
| `triage/people_portrait-smiling-woman_2.jpg` | CC BY-SA 4.0 | https://commons.wikimedia.org/wiki/File:Smiling_woman_holding_a_cup_and_a_bottle_of_beer.jpg |
| `triage/torn_torn-sweater_1.jpg` | CC BY 3.0 | https://commons.wikimedia.org/wiki/File:(%EB%89%B4%EC%8A%A4%EC%9D%B8%EC%8A%A4%ED%83%80)_180914_KBS_%27%EB%AE%A4%EC%A7%81%EB%B1%85%ED%81%AC%27_%EB%94%94%ED%81%AC%EB%9F%B0%EC%B9%98_%EC%B6%9C%EA%B7%BC%EA%B8%B8_%EC%A7%81%EC%BA%A0_%EC%98%81%EC%83%81_2m13s.jpg |

Photos of people (the triage photos and the torn sweater) are git-ignored: get them from the team drive.
On Windows Git Bash, set `MSYS_NO_PATHCONV=1` before running the evals, or `/garmahat/...` becomes a file path.
