#!/usr/bin/env python3
"""Turn an episode into a render-ready timeline for the video stage.

    python3 build_timeline.py --show show.json --episode episodes/01-my-story

Reads episode.json (scenes), the story text (Markdown), every clip's word timings
(<clip>.words.json from transcribe.py) and build/mix.json (from mix_episode.py) if it exists.
Writes <episode>/build/timeline.json, captions.srt (upload to YouTube) and chapters.txt
(paste into the YouTube description).

Every scene's "at"/"until" is a PHRASE from the narration, not a timestamp, so re-recording or
re-mixing never means retiming by hand. "@end" means the end of the audio; numbers are seconds.
"""
import argparse, difflib, json, os, re, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import showconfig

FIXES = {}  # heard -> written, from show.json "spelling_fixes" (whisper's habitual mishearings)
INITIALS = r"(?:[A-Z]\.)+|Dr\.|Mr\.|Mrs\.|Ms\.|St\.|Jr\.|Sr\."


def norm(w):
    w = w.lower().replace("’", "'").replace("&", "and")
    w = re.sub(r"[^a-z0-9$.']", "", w).strip(".'")
    return FIXES.get(w, w)


def tokenize(blocks):
    toks = []
    for bi, (tag, text) in enumerate(blocks):
        # the title is read as "Title. Subtitle." so treat the colon as a sentence end
        if tag == "h1":
            text = text.replace(":", ".")
        for w in text.split():
            toks.append({"w": w, "n": norm(w), "b": bi, "tag": tag})
        toks[-1]["end_block"] = True
    return toks


def align(toks, segs):
    heard = [w for s in segs for w in s["words"]]
    for w in heard:
        w["n"] = norm(w["w"])
    a = [t["n"] for t in toks]
    b = [w["n"] for w in heard]
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal" or (tag == "replace" and i2 - i1 == j2 - j1):
            for k in range(i2 - i1):
                toks[i1 + k]["s"], toks[i1 + k]["e"] = heard[j1 + k]["s"], heard[j1 + k]["e"]
        elif tag == "replace" and j2 > j1:
            # spread the heard span across the written words
            s0, e0 = heard[j1]["s"], heard[j2 - 1]["e"]
            n = i2 - i1
            for k in range(n):
                toks[i1 + k]["s"] = s0 + (e0 - s0) * k / n
                toks[i1 + k]["e"] = s0 + (e0 - s0) * (k + 1) / n
    # anything still untimed: interpolate from neighbours
    for i, t in enumerate(toks):
        if "s" not in t:
            prev = next((toks[j]["e"] for j in range(i - 1, -1, -1) if "e" in toks[j]), 0.0)
            nxt = next((toks[j]["s"] for j in range(i + 1, len(toks)) if "s" in toks[j]), prev + 0.3)
            t["s"], t["e"] = prev, max(prev + 0.05, min(nxt, prev + 0.3))
    unmatched = sum(1 for op in sm.get_opcodes() if op[0] != "equal")
    return toks, unmatched


def make_captions(toks, max_chars=64):
    cues, cur = [], []
    def flush():
        if cur:
            cues.append({"s": cur[0]["s"], "e": cur[-1]["e"],
                         "words": [{"w": t["w"], "s": round(t["s"], 3), "e": round(t["e"], 3)} for t in cur]})
            cur.clear()
    for i, t in enumerate(toks):
        cur.append(t)
        text = " ".join(x["w"] for x in cur)
        nxt = toks[i + 1] if i + 1 < len(toks) else None
        initials = re.fullmatch(INITIALS, t["w"]) is not None
        sentence_end = re.search(r"[.!?][\"')]*$", t["w"]) is not None and not initials
        gap = nxt and nxt["s"] - t["e"] > 0.55
        soft = re.search(r"[,;:]$", t["w"]) and len(text) > max_chars * 0.55
        if t.get("end_block") or sentence_end or gap or soft or len(text) > max_chars - 8:
            flush()
    flush()
    for i, c in enumerate(cues):  # hold each cue until the next starts (no flicker), max +1.2s
        nxt = cues[i + 1]["s"] if i + 1 < len(cues) else c["e"] + 2
        c["e"] = round(min(nxt, c["e"] + 1.2), 3)
        c["s"] = round(c["s"], 3)
    return cues


class Anchors:
    def __init__(self, toks):
        self.toks = toks
        self.norms = [t["n"] for t in toks]

    def find(self, phrase, start=0):
        want = [norm(w) for w in phrase.split() if norm(w)]
        for i in range(start, len(self.norms) - len(want) + 1):
            if self.norms[i:i + len(want)] == want:
                return i, i + len(want) - 1
        raise SystemExit(f'Anchor phrase not found after word {start}: "{phrase}"')


def resolve(obj, anc, cursor):
    """Replace every "at"/"until" phrase with seconds. "at" moves the cursor forward,
    so repeated phrases resolve in story order; nested items search from their parent."""
    if isinstance(obj, list):
        for x in obj:
            cursor = resolve(x, anc, cursor)
        return cursor
    if not isinstance(obj, dict):
        return cursor
    local = cursor
    if isinstance(obj.get("at"), str):
        i, _ = anc.find(obj["at"], cursor)
        obj["at"] = round(anc.toks[i]["s"], 3)
        local = i
    if isinstance(obj.get("until"), str):
        _, j = anc.find(obj["until"], local)
        obj["until"] = round(anc.toks[j]["e"], 3)
    if isinstance(obj.get("at"), (int, float)) and "dur" in obj and "until" not in obj:
        obj["until"] = round(obj["at"] + obj["dur"], 3)
    for v in obj.values():
        if isinstance(v, (list, dict)):
            resolve(v, anc, local)
    return local


def loudness(audio, fps, duration):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", audio, "-ac", "1", "-ar", "8000",
                          "-f", "f32le", "-"], capture_output=True, check=True).stdout
    import array, math
    samples = array.array("f", raw)
    per = 8000 / fps
    out = []
    for f in range(int(duration * fps) + 1):
        seg = samples[int(f * per):int((f + 1) * per)]
        out.append(math.sqrt(sum(x * x for x in seg) / len(seg)) if seg else 0.0)
    peak = sorted(out)[int(len(out) * 0.98)] or 1
    return [round(min(1.0, v / peak), 3) for v in out]


def fmt_ts(t, srt=True):
    h, m, s = int(t // 3600), int(t % 3600 // 60), t % 60
    if srt:
        return f"{h:02d}:{m:02d}:{int(s):02d},{int(round((s % 1) * 1000)):03d}"
    return f"{h}:{m:02d}:{int(s):02d}" if h else f"{m}:{int(s):02d}"


def piece_tokens(tag, text, words_path, offset):
    if not os.path.exists(words_path):
        raise SystemExit(f"Missing {words_path}: run transcribe.py --show ... --episode ... first")
    toks = [{"w": w, "n": norm(w), "b": -1, "tag": tag} for w in text.split()]
    if not toks:
        return []
    toks[-1]["end_block"] = True
    toks, _ = align(toks, json.load(open(words_path)))
    for t in toks:
        t["s"] += offset; t["e"] += offset
    return toks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", required=True)
    ap.add_argument("--episode", required=True)
    a = ap.parse_args()
    plan = showconfig.load(a.show, a.episode)
    show, epi, ep, slug = plan["show"], plan["episode"], plan["episode_dir"], plan["slug"]
    FIXES.update({k.lower(): v.lower() for k, v in show.get("spelling_fixes", {}).items()})
    fps = plan["fps"]

    mix_path = os.path.join(ep, "build", "mix.json")
    mix = json.load(open(mix_path)) if os.path.exists(mix_path) else None
    story_piece = next(p for p in plan["pieces"] if p["key"] == "story")
    audio = mix["audio"] if mix else story_piece["audio"]
    duration = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                     "-of", "csv=p=0", audio], capture_output=True, text=True).stdout)

    blocks = showconfig.read_story(story_piece["text_file"])
    if not os.path.exists(story_piece["words"]):
        raise SystemExit(f"Missing {story_piece['words']}: run transcribe.py first")
    story, unmatched = align(tokenize(blocks), json.load(open(story_piece["words"])))
    toks = []
    if mix:
        for t in story:
            t["s"] += mix["story_offset"]; t["e"] += mix["story_offset"]
        for p in plan["pieces"]:
            if p["key"] == "story":
                toks += story
            elif p["key"] in mix["pieces"]:
                toks += piece_tokens(p["key"], p["text"], p["words"], mix["pieces"][p["key"]]["file_start"])
    else:
        toks = story
    captions = make_captions(toks)
    anc = Anchors(toks)

    scenes = epi["scenes"]
    for sc in scenes:
        if sc.get("at") == "@end":
            sc["at"] = round(duration, 3)
    resolve(scenes, anc, 0)
    bg = [s for s in scenes if s.get("layer", "bg") == "bg"]
    for x, y in zip(bg, bg[1:]):  # "min" holds a scene on screen at least that long
        if "min" in x and y["at"] - x["at"] < x["min"]:
            y["at"] = round(x["at"] + x["min"], 3)
    for x, y in zip(bg, bg[1:]):
        x.setdefault("until", y["at"])
    tail = 0 if mix else epi.get("end_card_seconds", 10)
    total = duration + tail
    bg[-1].setdefault("until", total)

    chapters = [{"title": show.get("first_chapter", "Welcome") if mix else "Introduction", "at": 0.0}]
    if mix and story[0]["s"] > 1:
        chapters.append({"title": "Introduction", "at": round(story[0]["s"], 3)})
    num = 0
    for t in story:
        if t["tag"] == "h2" and chapters[-1].get("b") != t["b"]:
            num += 1
            chapters.append({"title": blocks[t["b"]][1], "at": round(t["s"], 3), "b": t["b"], "num": num})
    for c in chapters:
        c.pop("b", None)
    if mix:
        after = [k for k in mix["pieces"] if mix["pieces"][k]["start"] > mix["pieces"]["story"]["end"]]
        if after:
            chapters.append({"title": show.get("last_chapter", "Sources & credits"), "at": round(mix["pieces"][after[0]]["start"], 3)})
    elif tail:
        chapters.append({"title": "Credits", "at": round(duration, 3)})

    def web(p):  # URL the stage's preview player can fetch (render.py serves /ep and /show)
        for root, url in ((ep, "/ep/"), (plan["show_dir"], "/show/")):
            r = os.path.relpath(p, root)
            if not r.startswith(".."):
                return url + r
        return ""

    out = os.path.join(ep, "build")
    os.makedirs(out, exist_ok=True)
    timeline = {
        "slug": slug, "fps": fps, "width": 1920, "height": 1080,
        "audio": audio, "audio_url": web(audio), "audio_duration": duration, "duration": total,
        "show": show.get("name", ""), "brand": plan["brand"],
        "episode": {k: epi.get(k) for k in ("number", "title", "subtitle", "next")},
        "credits": epi.get("credits", []) + show.get("credits", []),
        "chapters": chapters, "captions": captions, "scenes": scenes,
        "loudness": loudness(audio, fps, total),
    }
    json.dump(timeline, open(os.path.join(out, "timeline.json"), "w"))
    with open(os.path.join(out, "captions.srt"), "w") as f:
        for i, c in enumerate(captions, 1):
            f.write(f"{i}\n{fmt_ts(c['s'])} --> {fmt_ts(c['e'])}\n{' '.join(w['w'] for w in c['words'])}\n\n")
    with open(os.path.join(out, "chapters.txt"), "w") as f:
        for c in chapters:
            f.write(f"{fmt_ts(c['at'], srt=False)} {c['title']}\n")
    print(f"{len(toks)} words ({unmatched} story spans not matched word for word), {len(captions)} captions, "
          f"{len(scenes)} scenes, {total:.1f}s at {fps}fps" + (" on the full mix" if mix else " on the bare story"))
    print(open(os.path.join(out, "chapters.txt")).read())


if __name__ == "__main__":
    main()
