# scenes.json

`assets/scenes.example.json` is a working file. One entry in `scenes` is one picture on screen.

| Field | Needed | Meaning |
|---|---|---|
| `say` | yes | Narration under this picture. A sentence may run over several scenes; the tool still voices it in one breath. End the last part with `.`, `?` or `!` |
| `vi` | no | Vietnamese translation, for the user to review |
| `type` | yes | `ai_clip`, `ai_image`, `stock`, `archive`, `graphic` |
| `image` | AI, graphic | What is in frame. English |
| `motion` | ai_clip | One movement only |
| `query` | stock, archive | Two to five plain words. `archive` searches Commons only |
| `on_screen` | no | Up to five words, or a number and its unit |
| `enter` | no | `cut` (default), `fade` through black, `wipe` left to right |
| `move` | no | Stills only: `in`, `out`, `left`, `right`, `none` |
| `start` | no | Seconds to skip at the front of a clip |

Top level: `title`, `thumb_text`, `style` (added to every AI prompt), `size`, `fps`, `gap` (pause
after each sentence, 0.22 s), `music_volume`, and `sources`, a list of `{fact, url, status}`.
Put a licensed track at `media/music.mp3` and it is mixed under the voice.

## Writing the narration

- About 160 words a minute. Aim for scenes of 3 to 6 seconds, so 8 to 16 words.
- 0:00-0:30 one concrete moment, no greeting. 0:30-1:10 the scale, then three open questions.
  The middle answers them one by one, broken up by dated incidents. The end answers the title and
  returns to the first picture.
- Translate a number into something the viewer has stood next to.
- Say "about" and "by his own account" where that is the truth.
- Keep one narrator. Machine-translated scripts slip from "he" to "I" and viewers notice.

## Choosing the picture

- Real footage for real things: sea, trains, the machine itself.
- AI for what nobody filmed: the inside, the night, the accident.
- A graphic whenever the sentence is a comparison, a route, or a mechanism.
- A clip for the first scene, and never more than three stills in a row.
- `fade` when time or place changes, `wipe` when the same place shows another part, `cut` otherwise.

## Writing prompts

Name the subject, its orientation, the camera height, the light. State physics the model will get
wrong ("stern sinking, bow pointing at the sky"). Use one approved picture as the reference image
for every later shot of the same machine.
