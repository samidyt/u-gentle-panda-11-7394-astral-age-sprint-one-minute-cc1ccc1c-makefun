[![make.fun](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c.svg)](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)
[![Rank](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/samidyt/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c-makefun/rank.svg)](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)
[![Reward](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/samidyt/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c-makefun/reward.svg)](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)

# Astral Age — One Minute of Star Magic

A program that generates a 60-second vertical (1080×1920) pilot for an 80s
New Age space magic fantasy series — end to end, from code alone. Entry for
the [make.fun bounty "Astral Age Sprint: One Minute of Star Magic"](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c).

## The video

Eight shots, ~7.5 seconds each, following one hooded traveller:

1. **Opening** — the traveller on a chrome cliff under a huge magenta
   nebula, a glowing sigil ring burning in the sky, a ringed planet rising.
2. **Crystal field** — chrome monoliths, glowing crystals, a comet overhead.
3. **Close-up** — the hooded face, a cyan sigil on the brow, starfield eyes.
4. **Sigil ritual** — arms raised, concentric rune rings, a floating chrome
   pyramid, light bursting outward.
5. **Chrome temple** — a floating geometric temple of chrome and neon.
6. **Nebula sea** — aurora ribbons over a cliff edge, ringed planet rising.
7. **Transformation** — the cloak's hem dissolves into rising stars; a crown
   of sigils ignites above the hood.
8. **Closing** — the traveller remembered: the same cliff and pose as the
   opening, now radiant, holding a small star. Title card: **ASTRAL AGE**.

Everything is original: the traveller, the visuals and the audio were all
made by this program. No real people, no borrowed clips, art, music, logos
or characters.

## How it works

`generate_video.py` (Python 3 + numpy + Pillow + ffmpeg):

- renders the 8 scene stills procedurally — layered nebula skies, starfields,
  chrome-gradient geometry, glowing sigils, and the hooded traveller
  silhouette (gradient cloak, luminous rim, glowing eyes);
- synthesizes the audio bed from scratch with numpy — detuned synth-pad
  chords (Am9 – Fmaj7 – Cmaj7 – G6), a low drone, and a pentatonic sparkle
  arpeggio — written as a WAV, no samples;
- assembles with ffmpeg: slow Ken Burns zoom/pan per shot, 0.5 s crossfades,
  H.264 + AAC, 30 fps;
- builds `keyframes.jpg` with the exact commands from the bounty
  `RULES.txt` (8 stills, 1004×886 sheet — what the judge sees).

Run it:

```bash
python3 generate_video.py   # writes video.mp4 and keyframes.jpg, prints the path
```

## Files

- `video.mp4` — the finished pilot: 1080×1920, 60.5 s, H.264 + AAC.
- `keyframes.jpg` — the 8-still judging sheet made from `video.mp4`.
- `generate_video.py` — the generator (scenes, audio, assembly).
- `main.py` — the make.fun entrypoint: copies `keyframes.jpg` to
  `$MAKEFUN_OUTPUT_DIR/entry.png` and prints the path (stdlib only).

## License

MIT — see [LICENSE](LICENSE).
