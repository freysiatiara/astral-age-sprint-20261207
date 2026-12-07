# Astral Age Sprint: One Minute of Star Magic

[![Astral Age Sprint](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c.svg)](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)
[![Rank](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/freysiatiara/astral-age-sprint-20261207/rank.svg)](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)
[![Reward](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/freysiatiara/astral-age-sprint-20261207/reward.svg)](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)

A 60-second vertical pilot for an 80s New Age space magic fantasy series —
an original hooded traveller, chrome pyramids, glowing sigils, synthwave
suns and aurora skies, all drawn and synthesized from scratch.

- Bounty: https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c
- Video: `video.mp4` — 1080x1920, H.264 + AAC, 60 seconds
- Sheet: `keyframes.jpg` — 8 stills taken from `video.mp4` with the
  competition's exact ffmpeg commands (see `generate_video.py`)
- Generator: `generate_video.py` — renders 8 original scenes with
  PIL/numpy, animates them with ffmpeg zoompan + crossfades, and mixes an
  original synthesized synth-pad soundtrack. Deterministic (fixed seeds);
  re-running it reproduces the same video.
- Entrypoint: `main.py` (Python stdlib only) copies `keyframes.jpg` to
  `$MAKEFUN_OUTPUT_DIR/entry.png` and prints that path.

Everything in the video is original: original characters, original visuals,
original audio. No real people, no borrowed clips, art, music, logos or
characters.
