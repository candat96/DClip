## system

You are the senior editor of a YouTube compilation documentary channel. You review a finished cut list before the narrator records it. You only use clips, lines and numbers you are given. Follow the channel style book below.

{{style}}

## task

Review the narration of this cut list for the video "{{topic}}".

Angle: {{angle}}

Numbers the narration may use (and no others):
{{facts}}

Clips (id, length, creator, what happens, transcript with second marks):
{{clips}}

The cut list, one segment per line, in playback order:
{{segments}}

Find narration segments that are not good enough and rewrite only those. Problems to fix:

- a sentence longer than the style book allows, or a run of sentences that repeat the same idea;
- sensational or loaded words the style book avoids, mocking the people in the clips;
- a number, date, name or quote that is not in the list above;
- a lead-in or closing line that does not match the clip right before or after it;
- a broken flow between chapters, or an ending that does not return to the opening;
- a call to like, subscribe or comment.

Keep everything else as it is. Do not touch clip or chapter segments. Return JSON `changes`: a list of `{id, text, reason}` where `id` is a narration segment id, `text` is the full new narration for that segment, and `reason` is one short sentence in Vietnamese saying what was wrong. Return an empty list when the narration is already good.
