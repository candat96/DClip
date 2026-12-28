---
name: yt-retention
description: >-
  Read a YouTube Studio audience-retention export and find where viewers
  actually leave, then say what to change. Use for "why do people stop
  watching", "my retention is bad", a pasted retention chart or CSV, or "fix
  my pacing".
---

# yt-retention

The retention graph is the only honest feedback YouTube gives you. Almost nobody exports it.

```bash
python -X utf8 retention.py retention.csv --duration 600
python -X utf8 retention.py retention.csv --transcript transcript.srt
```

Getting the file: Studio -> a video -> Analytics -> Engagement -> the audience-retention chart ->
the download icon -> "Audience retention".

## Three different problems

- **HOOK LEAK** - what is lost in the first 30 seconds. Under 25% is healthy. This is always the
  first thing to fix and it is always the first fifteen seconds of script, never the edit (compilations are the exception, see below).
- **CLIFFS** - single steep drops. A cliff is a moment: a topic change with no signposting, a
  sponsor read, a long setup. With `--transcript` the tool prints what was being said there, which
  is what makes the report actionable instead of interesting.
- **SLIDE** - the steady bleed across the middle. A flat slide is pacing. The fix is cutting, not
  rewriting.

## Compilation videos (clips plus a narrator)

The usual leak here IS an edit problem: the hook clips end and then a statistic, a question and a
chapter card play for 20-30 seconds before anyone speaks again. Check these in order:

1. **Seconds from the last hook clip to the first full clip.** More than 12 is the leak. Keep one line
   of at most 20 words, about 8 seconds, and move the number behind the first clip.
2. **The first chapter card.** Drop it. The first card belongs where the second part starts.
3. **When the title's promise is answered.** It should be the first full clip, not the third.
4. **Look-alike clips.** Two in a row that make the same point: cut one or move it late.
5. **Where the strongest first-hand story sits.** If it is after minute four, bring it forward.

## What to hand back

Name the single biggest leak and one change for it. Not a list of five. Then, only if asked, the
rest. And if the hook leak is healthy and the slide is flat, say the video is fine and the problem
is packaging - send them to `/yt-package`.

## The gate

Nothing here publishes. This skill writes and you publish. Every output ends in a block the user
copies, and the last line of every run is the question: **ship it, or change it?**
