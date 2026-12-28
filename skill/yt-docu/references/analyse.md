# Breaking a reference video down

The goal is its rhythm: shot length, how shots enter, how pictures and words line up. Its pictures,
words and thumbnail stay its own.

Tool: [rea-video](https://github.com/JuneYaooo/rea-video) (Apache-2.0), installed apart from other
Python packages. On Windows: `~/.local/share/rea-video/venv/Scripts/rea-video.exe`. It runs
locally. Its `--vlm` option uploads the video to a model provider, so leave it off unless the user
agrees; Claude can look at the frames instead.

1. Get a file. If the user has none, fetch a short low-resolution section for study only:
   `yt-dlp -f "bv*[height<=720]+ba" --download-sections "*0-75" --merge-output-format mp4 -o ref.mp4 <url>`.
   Take the first minute, plus a middle section when the whole structure matters. Never put it in `media/`.
2. `rea-video --lang en survey ref.mp4 -o ref-out`. It stops with a list of images and answer files.
   Look at each image, answer in the format the task file gives, run the same command again, and
   repeat until `status` is `done`. A black tile between two shots means a fade; a straight vertical
   edge moving across means a wipe.
3. `docu.py pace ref-out [project]` prints every shot with its length and entry, then the averages
   beside the user's own project.
4. For the full report (how each shot was made, labels, sound), run
   `rea-video --lang en decompose ref.mp4 -o ref-out --ocr-lang en --no-asr --no-moments` in the
   background. It took minutes on a 75 second clip here, and downloads its audio models once.
5. Write the user a table: time, picture, how it was probably made, camera, label, words spoken.
   Say "probably" for how it was made. Then write the new `scenes.json` with a similar spread of
   lengths and entries, for the user's own subject.

## Measured example

First 75 seconds of a 17.9 million view video in this niche (Science Pulse, 159 days in a rowing
boat): 15 shots, 5.0 s on average, from 3.0 to 7.4 s. Enters: 6 cuts, 5 fades through black, 3 wipes.
Labels sit lower left, one to three words or a number and unit, and appear a little after the
picture. Order: the scene, the threat, the name, the danger in daylight, the inside, a real photograph
in a blurred frame, a route map, the number, then the questions.
