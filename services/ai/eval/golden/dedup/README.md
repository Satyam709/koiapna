# Dedup golden pairs (synthetic)

23 pairs for `python eval/run_eval.py dedup` (rows in `../dedup_pairs.csv`): 12 same-person, 11 different.

- **All images are AI-generated** (ElevenLabs, gpt-image-2.5), not photos of real people. No faces are visible;
  bodies are under blankets or heads are bowed or turned away. Safe to send to a free-tier Gemini key.
- Each "same" B photo is an edit of its A photo, so it really is the same scene and person: other angle,
  fog, flash, night vs dawn, a new pose, a volunteer's blanket on top, a rainy car window.
- The "different" pairs are mostly traps: the same shutter or wall with another person, the same donated
  grey blanket in two places, a vendor's pile of blankets, a stray dog on a blanket, an adult vs a child.
- `same11`, `same12` and `diff11` show people with no blanket (thin clothes only).
- `case` in the CSV says what each pair tests. `metres` and `minutes` are realistic for the scene;
  `same02`, `same06`, `same08`, `diff02` and `diff08` are hours apart (outside the 45 min window).
- `diff01_a` had a tiny distant figure in the background; it is blurred out.
