Synthetic upload fixtures (no real people, no real items):

- `blanket.jpg`: a drawn plaid rectangle, for upload plumbing tests (`curl -F image=@contracts/fixtures/media/blanket.jpg $API/items/check`).
- `blank.jpg`: plain white photo, for the "couldn't see an item" path.
- `not_an_image.txt`: must get 415 UNSUPPORTED_MEDIA_TYPE.

Oversize files are generated in tests (`b"\xff\xd8" + bytes(5 * 1024 * 1024)`), not committed.
Real eval photos live with their owners (`services/ai/eval/golden/`).
