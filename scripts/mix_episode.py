#!/usr/bin/env python3
"""Mix a full episode: theme music + narrator intro + the story + outro clips.

    python3 mix_episode.py --show show.json --episode episodes/01-my-story

Writes <episode>/out/<slug>-podcast.mp3 and <episode>/build/mix.json (where each piece landed,
which build_timeline.py uses so the video follows the same timing).

Music plan (all knobs in show.json "mix", defaults in showconfig.py):
  theme at full -> quick duck to the bed level -> intro voice -> quick swell, music alone ->
  slow fade begins; the story starts a few seconds later; the fade ends a few seconds into it.
  Music creeps back in under the story's closing sentences -> first outro clip -> swell, hold,
  duck between each further clip -> swell after the last -> fade to silence. The closing music is
  backtimed so the theme's own ending lands on that fade.
No music in show.json? The voices are simply laid end to end with short gaps.
"""
import argparse, json, os, re, subprocess, sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import showconfig

SR = 44100
FLOOR_DB = -50.0
INITIALS = re.compile(r"(?:[A-Z]\.)+|Dr\.|Mr\.|Mrs\.|Ms\.|St\.|Jr\.|Sr\.")


def load(path, ch):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-ac", str(ch), "-ar", str(SR), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, ch).copy()


def lufs(x):
    p = subprocess.run(["ffmpeg", "-nostats", "-f", "f32le", "-ar", str(SR), "-ac", str(x.shape[1]), "-i", "-",
                        "-af", "ebur128", "-f", "null", "-"], input=x.tobytes(), capture_output=True)
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", p.stderr.decode())[-1])


def bounds(x, thresh_db=-45.0, win=0.05):
    """First and last moment above the threshold: where speech (or music) really starts and stops."""
    m = np.abs(x).mean(1)
    n = int(SR * win)
    rms = np.sqrt(np.add.reduceat(m ** 2, np.arange(0, len(m), n)) / n)
    on = np.nonzero(20 * np.log10(rms + 1e-9) > thresh_db)[0]
    return on[0] * win, (on[-1] + 1) * win


def closing_sentences_start(words_json, n):
    W = [w for s in json.load(open(words_json)) for w in s["words"]]
    ends = [i for i, w in enumerate(W) if re.search(r"[.!?][\"')]*$", w["w"].strip()) and not INITIALS.fullmatch(w["w"].strip())]
    if len(ends) <= n:
        return W[0]["s"]
    return W[ends[-n - 1] + 1]["s"]


class Envelope:
    """Music gain as keyframes. Quick moves ease in dB; long fades run linear in dB."""
    def __init__(self, t0=0.0, g0=1.0):
        self.keys = [(t0, g0, "hold")]

    def to(self, t0, dur, g, shape="ease"):
        self.keys.append((t0, self.keys[-1][1], "hold"))
        self.keys.append((t0 + dur, g, shape))
        return t0 + dur

    def render(self, n):
        t = np.arange(n) / SR
        out = np.zeros(n, np.float32)
        db = lambda g: 20 * np.log10(max(g, 10 ** (FLOOR_DB / 20)))
        for (ta, ga, _), (tb, gb, shape) in zip(self.keys, self.keys[1:]):
            sel = (t >= ta) & (t < tb)
            if not sel.any():
                continue
            u = (t[sel] - ta) / max(tb - ta, 1e-9)
            if shape == "ease":
                u = u * u * (3 - 2 * u)
            g = 10 ** ((db(ga) + (db(gb) - db(ga)) * u) / 20)
            if gb == 0:
                g = g * (1 - u ** 8)
            if ga == 0:
                g = g * (1 - (1 - u) ** 8)
            out[sel] = g
        last_t, last_g, _ = self.keys[-1]
        out[t >= last_t] = last_g
        if self.keys[0][0] > 0:
            out[t < self.keys[0][0]] = 0
        return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", required=True)
    ap.add_argument("--episode", required=True)
    a = ap.parse_args()
    plan = showconfig.load(a.show, a.episode)
    K, ep, slug = plan["mix"], plan["episode_dir"], plan["slug"]

    pieces = plan["pieces"]
    for p in pieces:
        if not os.path.exists(p["audio"]):
            raise SystemExit(f"Missing audio for {p['key']}: {p['audio']}")
        p["x"] = load(p["audio"], 1)
        p["x"] *= 10 ** ((K["voice_lufs"] - lufs(p["x"])) / 20)
        p["b"] = bounds(p["x"])
    keys = [p["key"] for p in pieces]
    si = keys.index("story")
    intro = pieces[0] if si == 1 else None
    story, outros = pieces[si], pieces[si + 1:]
    if not os.path.exists(story["words"]):
        raise SystemExit(f"Missing {story['words']}: run transcribe.py first")

    theme = None
    if plan["music"]:
        theme = load(plan["music"], 2)
        theme *= 10 ** ((K["music_lufs"] - lufs(theme)) / 20)
        theme_end = bounds(theme, -60)[1]

    place = {}
    Q, BED = K["quick"], K["bed"]
    if theme is None:  # voices only, end to end
        t = 0.5
        for p in pieces:
            place[p["key"]] = t - p["b"][0]
            t = place[p["key"]] + p["b"][1] + (K["gap_after_story"] if p is story else 0.8)
        total = t + 0.5
        music = None
    else:
        # ---- opening ----
        env = Envelope()
        if intro:
            t = env.to(K["intro_full_until"], Q, BED)
            place["intro"] = t - intro["b"][0]
            t = env.to(place["intro"] + intro["b"][1] + 0.2, Q, 1.0) + K["intro_alone"]
        else:
            t = K["intro_full_until"]
        fade_start = t
        story_first = fade_start + K["story_after_fade"]
        place["story"] = story_first - story["b"][0]
        env.to(fade_start, K["story_after_fade"] + K["fade_into_story"], 0.0, shape="lin")
        n_open = min(len(theme), int(SR * (story_first + K["fade_into_story"] + 0.5)))

        # ---- closing ----
        bed_in = place["story"] + closing_sentences_start(story["words"], K["bed_under_last_sentences"]) - 0.3
        story_end = place["story"] + story["b"][1]
        o = Envelope(bed_in, 0.0)
        o.to(bed_in, K["outro_fade_in"], BED, shape="lin")
        t = story_end + K["gap_after_story"]
        for i, p in enumerate(outros):
            if i > 0:
                t = o.to(t, Q, 1.0) + K["between_hold"]
                t = o.to(t, Q, BED)
            place[p["key"]] = t - p["b"][0]
            t = place[p["key"]] + p["b"][1] + 0.2
        t = o.to(t, Q, 1.0) + K["end_hold"]
        end = o.to(t, K["end_fade"], 0.0, shape="lin")
        total = end + 0.5
        theme_off = theme_end - (end - bed_in)
        if theme_off < 0:
            raise SystemExit(f"The closing needs {end - bed_in:.1f}s of music but the theme is only {theme_end:.1f}s. "
                             "Shorten the holds or use a longer theme.")
        music = (env, n_open, o, bed_in, theme_off)

    N = int(SR * total)
    mix = np.zeros((N, 2), np.float32)
    if music:
        env, n_open, o, bed_in, theme_off = music
        mix[:n_open] += theme[:n_open] * env.render(n_open)[:, None]
        i0 = int(SR * bed_in)
        seg = theme[int(SR * theme_off):int(SR * theme_off) + (N - i0)]
        mix[i0:i0 + len(seg)] += seg * o.render(N)[i0:i0 + len(seg), None]
    for p in pieces:
        i = int(SR * place[p["key"]])
        mix[i:i + len(p["x"])] += p["x"][:N - i]

    mix *= 10 ** ((K["target_lufs"] - lufs(mix)) / 20)
    os.makedirs(os.path.join(ep, "out"), exist_ok=True)
    os.makedirs(os.path.join(ep, "build"), exist_ok=True)
    out = os.path.join(ep, "out", f"{slug}-podcast.mp3")
    show = plan["show"]
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-",
                    "-af", "alimiter=limit=0.891:level=false:attack=2:release=50",
                    "-c:a", "libmp3lame", "-b:a", "128k", "-id3v2_version", "3",
                    "-metadata", f"artist={show.get('name', '')}", "-metadata", f"album={show.get('name', '')}",
                    "-metadata", f"title={plan['episode'].get('title', slug)}", out],
                   input=mix.tobytes(), check=True)

    cue = {
        "duration": round(total, 3),
        "audio": out,
        "story_offset": round(place["story"], 3),
        "pieces": {p["key"]: {"file_start": round(place[p["key"]], 3),
                              "start": round(place[p["key"]] + p["b"][0], 3),
                              "end": round(place[p["key"]] + p["b"][1], 3)} for p in pieces},
    }
    json.dump(cue, open(os.path.join(ep, "build", "mix.json"), "w"), indent=2)
    for k, v in cue["pieces"].items():
        print(f"  {k:10s} {v['start']:7.1f}s to {v['end']:7.1f}s")
    print(f"Wrote {out} ({total:.1f}s)")


if __name__ == "__main__":
    main()
