---
name: podcast-producer
description: Produce narrated podcast episodes end to end: mix theme music and narrator intro/outro clips around a story (ducking, swells, backtimed ending, loudness to -16 LUFS), record short narrator inserts like a sources read-out with text-to-speech, and render an animated slideshow video (period photos with slow zooms, chapter cards, burned-in word-highlighted captions, a progress bar, an end card) for YouTube and Spotify, plus captions.srt and YouTube chapters. Use when someone wants to "add music to my podcast", "make a video version of my podcast", "turn an audio story into a YouTube video", "mix my intro and outro", "make captions and chapters", or produce/publish a podcast episode.
---

# Podcast producer

A pipeline for story-style podcasts (one narrator, a script, optional theme music), built for
Train Lore and generalized. It makes two things from the same timeline:

1. **The episode mp3**: theme music and narrator bookends mixed around the story.
2. **The episode video**: a 1920x1080 slideshow that follows the narration word by word.

Everything is driven by two JSON files and the story text. Scenes are pinned to **phrases from
the narration**, never to timestamps, so re-recording or re-mixing means re-running scripts, not
retiming by hand.

## Requirements
- ffmpeg on PATH, Python 3.10+
- A venv with `faster-whisper numpy playwright`, then `playwright install chromium` (call its python `$PY`)
- Optional: a text-to-speech service (ElevenLabs etc.) for narrator inserts

## Layout of a show
```
my-show/
  show.json                       # name, brand, music, intro/outro clips, mix knobs
  audio/theme.mp3 intro.mp3 outro.mp3   (+ <clip>.words.json, written by transcribe.py)
  brand/logo.png                  # square, 512px+
  episodes/01-slug/
    episode.json                  # title, number, sources_text, credits, scenes
    story.md                      # the script exactly as narrated (# title, ## chapters, > quotes)
    story.mp3                     # the narration
    narration/sources-outro.mp3   # optional per-episode insert
    assets/                       # images the scenes use
    build/  out/                  # generated
```
Start from `templates/example-show/`. Paths in show.json are relative to it; `{episode}` means
the episode folder and `{episode.sources_text}` pulls text from episode.json. An outro clip with
`"optional": true` is skipped when its file doesn't exist.

## Workflow
```bash
S=my-show/show.json; E=my-show/episodes/01-slug; cd <this skill>/scripts
$PY transcribe.py --show $S --episode $E      # word timings for every clip still missing them
$PY mix_episode.py --show $S --episode $E     # -> $E/out/<slug>-podcast.mp3, $E/build/mix.json
# >>> let the person listen to the mp3 and approve it before any video work <<<
python3 build_timeline.py --show $S --episode $E   # -> timeline.json, captions.srt, chapters.txt
$PY render.py --show $S --episode $E --stills 5,40,120,300   # look at every still
$PY render.py --show $S --episode $E          # full render (background it; ~25 min for 10 min of video on 6 workers)
$PY render.py --show $S --episode $E --serve  # optional: preview in a browser with audio
```
Without a mix (no `build/mix.json`), the video runs on the bare story audio with a 10 s end card.

## The music plan (show.json "mix")
Default is the plan Train Lore uses, which sounds like a produced show:
- Theme at full for `intro_full_until` (11 s), quick duck (`quick` 1.5 s) to `bed` (40% amplitude).
- Intro voice over the bed; quick swell to full; `intro_alone` (6 s) of music alone.
- A slow fade begins; the story's first word lands `story_after_fade` (3 s) later; the fade
  finishes `fade_into_story` (10 s) into the story. (Fades run linear in dB, so the music is
  already ~12 dB down when the voice starts.)
- Music creeps back in at the bed level under the last `bed_under_last_sentences` (2) sentences.
- Outro clips play over the bed, with a swell / `between_hold` (4 s) / duck between each pair.
- After the last clip: swell, `end_hold` (2 s), `end_fade` (6 s) to silence.
- The closing music is **backtimed**: it starts partway into the theme so the song's real
  ending lands on the final fade. The script stops with a clear message if the theme is too short.
- Every voice clip is loudness-matched to `voice_lufs` (-16) first. TTS clips often come out
  5 to 8 dB apart; skipping this is the most common way a mix sounds amateur. Theme "full" is
  `music_lufs` (-17). The finished file is -16 LUFS integrated, true peak about -1 dB, 128k stereo.

## Recording a narrator insert (e.g. a sources read-out)
1. Keep it short: the top two or three sources, title plus publisher, one breath each.
   If a shared lead-in clip already says "Today's sources include...", write the insert to
   continue straight on from it.
2. Generate it in the show's narrator voice (same TTS voice ID as the rest of the episode).
3. Measure both clips (`ffmpeg -i x.mp3 -af ebur128 -f null - 2>&1 | grep I:`), gain the new one
   to match, and join with a ~350 ms gap:
   ```bash
   ffmpeg -i lead-in.mp3 -i insert.mp3 -filter_complex \
     "[1:a]volume=${GAIN}dB,alimiter=limit=0.95:level=false,adelay=350[b];[0:a][b]concat=n=2:v=0:a=1" \
     -ar 44100 -ac 1 -c:a libmp3lame -b:a 160k narration/sources-outro.mp3
   ```
4. Never overwrite the shared lead-in clip; save the joined file in the episode folder.
5. Put the full spoken text in episode.json `sources_text` so captions spell it right.

## Writing the scenes (episode.json "scenes")
Each scene: `type`, `at` (a phrase as spoken, or seconds, or `"@end"`), optional `until`,
`src` (an image in `assets/`). Background scenes run until the next one starts; `"layer": "over"`
scenes sit on top (lower thirds, stats, stamps). Repeated phrases resolve in story order; nested
items (`items[].at`, `line.at`) search from their parent's anchor. `"min": 4` holds a scene at
least that long. See `references/scenes.md` for every type and its fields.

Good defaults, learned the hard way:
- One visual change every 6 to 12 s. A photo per paragraph, a chapter card per `##`.
- Small old photos and postcards look best as framed cards over a blurred copy of themselves
  (automatic below 1600 px wide); never stretch them to fill.
- Slow Ken Burns: change scale 5 to 12% over the whole shot (`kb: [[1.0, x, y], [1.08, x2, y2]]`).
- Credit every image on screen (`credit`) and again on the end card (`credits`).
- Label hand-built explainer graphics as illustrations so nobody takes them for archival.
- Public-domain images: Wikimedia Commons via its API. Pace downloads; if rate-limited, wait or
  ask the person to download it by hand. Don't fake a browser user-agent to get around it.
- Bookends: `showopen` at 0, a `lower` over the intro (who makes the show), `title` at the
  intro's last line, `sources` at the sources insert, `endcard` at the final outro's first words.

## After rendering
- Verify: `ffprobe` shows h264 1920x1080 at the fps you set plus AAC; pull a frame or two from the
  finished file; play the start and end.
- `out/<slug>-1080p-upload.mp4` (CRF 24) is the one to upload; the CRF 18 master is big because of
  the film grain. Keep `out/` out of git (GitHub rejects files over 100 MB).
- Hand over: the upload mp4, the podcast mp3, `build/chapters.txt`, `build/captions.srt`.
- Publishing steps: `references/distribution.md`.

## Gotchas
- Stage layers need explicit z-index (`#bg`, `#over`, grain, chrome) or chrome vanishes behind scenes.
- Six headless browsers loading at once overflow a default HTTP server backlog; `render.py` raises it.
- `seek(t)` must be a pure function of time: no CSS transitions, no timers, seeded randomness.
- Whisper mishears names; captions use the script's spelling. Add habitual mishearings to
  show.json `spelling_fixes` (`{"heard": "written"}`) so anchors still match.
- Initials ("J.", "Dr.") don't end a caption line.
