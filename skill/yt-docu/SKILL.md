---
name: yt-docu
description: >-
  Make a faceless science or engineering documentary video end to end: topic,
  sourced script, scene table, AI image and clip prompts, narration through a
  voice API, Pixabay and Wikimedia Commons footage, and an assembled rough cut
  ready for CapCut. Also breaks a reference video down shot by shot to match its
  rhythm. Use for "làm video khoa học", "dựng video", "làm video như Science
  Pulse", "phân tích từng cảnh", "tạo video từ kịch bản", "ghép ảnh và giọng đọc
  thành video", "make a documentary video", "turn this script into a video",
  even when the user only asks for one of those steps.
---

# yt-docu

Topic in, narrated rough cut out. Claude writes and judges; `scripts/docu.py` does the mechanical
work. Reply in the user's language, and keep commands and file formats out of the reply unless asked.

The user works with a voice API, pictures and clips they generate themselves, Pixabay, Commons, and
CapCut 10. Setup, keys and voice providers are in `references/setup.md`.

```bash
python <skill>/scripts/docu.py --help
```

## The order, and why

Voice and pictures cost money and time. The script costs neither, so settle it first.

1. **Topic.** Check the demand and the crowd before writing a word:
   `yt-dlp --flat-playlist --print "%(view_count)s | %(channel)s | %(title)s" "ytsearch10:<topic>"`.
   Several near-identical titles with a few hundred views each means pick another angle. Say so.
2. **Reference video, if the user names one.** Follow `references/analyse.md`.
3. **Facts.** Collect them with links before scripting. Prefer the operator, agency or journal over
   Wikipedia. A number you cannot source stays out. Mark anything shaky `"status": "unverified"`.
4. **Title, thumbnail, hook.** Use the `yt-package` and `yt-script` tools if installed. Their score
   is a reason to look again, not a verdict: a clear line beats a clumsy one that scores higher.
   `~/.claude/youtube/voice.md` may describe a different channel of the user's. Check who it is
   written for before borrowing its tone.
5. **Scene table.** `init`, then write `scenes.json` using `references/scenes.md`. Run `check`.
   Show the user the narration and the scene list, and wait for a yes before step 6.
6. **Voice.** `voice --estimate` first and tell the user the character count if the provider is
   paid. Only changed sentences are generated again. `--provider windows` is a free robot voice,
   good for judging timing before paying.
7. **Real footage.** `stock`, look at `stock/sheet.jpg` yourself, then `pick`. Judge whether the
   picture shows what the sentence says, not whether the keywords match. Real public-domain
   photographs of the actual machine beat AI pictures of it, so search for them before writing
   prompts.
8. **AI pictures.** `prompts` writes one per scene still missing. The user generates them and drops
   the files in `media/` as `05.png` or `05.mp4`. Approve the still before animating it.
9. **Graphics.** Maps, counters and diagrams: build them with Remotion if its skill is installed,
   and save each as `media/NN.mp4`. Otherwise leave the placeholder for CapCut.
10. **Build.** `build --draft` early and often. Missing pictures become labelled cards, so timing
    can be judged long before the art is done. Then `build` for 1080p.
11. **Look at it.** Pull frames across the whole cut with ffmpeg, tile them, and read the tile.
    Check the list below before calling it done.

## Check the pictures like an engineer

Viewers of this kind of video know the machine. On a video with almost 18 million views, a
well-liked comment was about a rower facing the wrong way. For each AI picture ask:

- Does the thing move in the direction it really moves? Which end sinks, turns, leads?
- Are the parts there the right number of times, and the same in the next shot?
- Is there anything the machine does not have, such as a propeller on a towed barge?
- Is the scale right against the numbers in the narration?

## Hand back

- `out/rough.mp4` and `out/subs.srt` for CapCut. Do not edit CapCut's own project files: tools that
  do so are reported to break drafts on CapCut 10.
- What is still a placeholder, and which facts are unverified.
- `out/credits.txt` for the description. CC BY and CC BY-SA pictures need it.
- A reminder to tick "altered or synthetic content" on upload when realistic AI pictures are used.

This skill never publishes. Do not generate realistic pictures of a named living person, and do not
copy a reference channel's script, footage or thumbnail. Rhythm and structure are fair to learn from.
