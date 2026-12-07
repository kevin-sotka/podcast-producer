# podcast-producer

An agent skill (Claude Code and other `SKILL.md`-aware agents) that produces narrated podcast
episodes: the music mix and a YouTube/Spotify video, from one script and one narration file.

- **Episode mix.** Theme music ducks under a narrator intro, swells, fades into the story, creeps
  back under the last two sentences, and plays out under the outro clips. The closing music is
  backtimed so the song ends on the final fade. Every voice is loudness-matched and the episode
  lands at -16 LUFS.
- **Episode video.** A 1080p slideshow that follows the narration word by word: a show open,
  period photos with slow zooms, chapter title cards, pull quotes that light up as they're
  spoken, lower thirds, a sources card, an end card, burned-in captions with the current word
  highlighted, and a progress bar with a station per chapter.
- **Uploads.** `captions.srt` and a YouTube chapter list come out of every build.

Scenes are pinned to phrases from the narration ("at": "Then he went bigger."), not timestamps.
Re-record the narration or change the music plan and everything moves with it.

Built for [Train Lore](https://kevin-sotka.github.io/train_lore/), a Pacific Northwest railroad
history podcast from Meatbag Made.

## Install
```bash
git clone <this repo> ~/.claude/skills/podcast-producer
python3 -m venv ~/.venvs/podcast && ~/.venvs/podcast/bin/pip install faster-whisper numpy playwright
~/.venvs/podcast/bin/playwright install chromium
brew install ffmpeg      # or your platform's package
```
Then ask your agent to "produce episode 1 of my show" or "make a video version of this episode".

## Use it directly
```bash
PY=~/.venvs/podcast/bin/python; S=my-show/show.json; E=my-show/episodes/01-slug
cd ~/.claude/skills/podcast-producer/scripts
$PY transcribe.py --show $S --episode $E
$PY mix_episode.py --show $S --episode $E
python3 build_timeline.py --show $S --episode $E
$PY render.py --show $S --episode $E --stills 5,40,120
$PY render.py --show $S --episode $E
```
Start from `templates/example-show/`. [SKILL.md](SKILL.md) has the full workflow,
[references/scenes.md](references/scenes.md) the scene types, and
[references/distribution.md](references/distribution.md) the publishing steps.

## How the video is made
`stage/` is one HTML page where every frame is a pure function of time (`window.seek(t)`).
`render.py` runs several headless Chromium instances in parallel, captures each frame, pipes
them to ffmpeg, and joins the chunks with the episode audio. Deterministic, so any frame can be
re-rendered and checked on its own.

Style choices borrowed from documentary and history channels: slow Ken Burns moves (5 to 12%),
chapter title cards and animated explainers (in the spirit of *Fall of Civilizations*, *Epic
History TV*, *Historia Civilis*), narration that works with eyes closed (*Biographics*),
uploaded captions and chapters (YouTube's podcast guidance), and audiogram-style burned-in
captions for platforms without caption upload (Spotify).

## License
MIT. See [LICENSE](LICENSE).
