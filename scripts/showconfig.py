"""Load a show (show.json) and one of its episodes (episode.json) into one plan.

Paths in show.json are relative to show.json's folder; "{episode}" stands for the episode folder.
Paths in episode.json are relative to the episode folder. A clip's word timings live next to it
as <clip>.words.json (transcribe.py writes them).
"""
import json, os, re

DEFAULT_MIX = {
    "voice_lufs": -16.0,         # every narration clip is matched to this
    "music_lufs": -17.0,         # the theme at "full"
    "bed": 0.40,                 # music level under narration (amplitude; 0.4 is about -8 dB)
    "quick": 1.5,                # quick duck / swell, seconds
    "intro_full_until": 11.0,    # theme alone at full before the intro voice
    "intro_alone": 6.0,          # music alone at full after the intro voice
    "story_after_fade": 3.0,     # the story starts this long after the slow fade begins
    "fade_into_story": 10.0,     # the slow fade ends this long into the story
    "bed_under_last_sentences": 2,  # music creeps back in under this many closing sentences
    "outro_fade_in": 3.0,
    "gap_after_story": 1.2,      # breath before the first outro clip
    "between_hold": 4.0,         # music alone at full between outro clips
    "end_hold": 2.0,             # music alone at full after the last clip
    "end_fade": 6.0,             # fade to silence
    "target_lufs": -16.0,        # finished episode loudness (podcast standard)
}

DEFAULT_BRAND = {
    "episode_label": "Episode",
    "logo": "",
    "tagline": "",
    "palette": {},
    "font": "",
    "endcard_headline": "Thanks for listening.",
    "endcard_lines": [],
}


def words_path(audio):
    return os.path.splitext(audio)[0] + ".words.json"


def load(show_json, episode_dir):
    show_json = os.path.abspath(show_json)
    sdir = os.path.dirname(show_json)
    edir = os.path.abspath(episode_dir)
    show = json.load(open(show_json))
    ep = json.load(open(os.path.join(edir, "episode.json")))

    def spath(p):
        p = p.replace("{episode}", edir)
        return p if os.path.isabs(p) else os.path.normpath(os.path.join(sdir, p))

    def text_of(t):
        m = re.fullmatch(r"\{episode\.(\w+)\}", t or "")
        return ep.get(m.group(1), "") if m else (t or "")

    pieces = []
    if show.get("intro"):
        a = spath(show["intro"]["audio"])
        pieces.append({"key": "intro", "audio": a, "words": words_path(a), "text": text_of(show["intro"].get("text"))})
    story_audio = os.path.join(edir, ep["story_audio"])
    pieces.append({"key": "story", "audio": story_audio, "words": words_path(story_audio),
                   "text_file": os.path.join(edir, ep["story_text"])})
    for i, o in enumerate(show.get("outro", [])):
        a = spath(o["audio"])
        if not os.path.exists(a) and o.get("optional"):
            continue
        pieces.append({"key": o.get("key", f"outro{i}"), "audio": a, "words": words_path(a), "text": text_of(o.get("text"))})

    brand = dict(DEFAULT_BRAND, **show.get("brand", {}))
    return {
        "show": show, "episode": ep, "show_dir": sdir, "episode_dir": edir,
        "slug": ep.get("slug") or os.path.basename(edir),
        "music": spath(show["music"]) if show.get("music") else None,
        "pieces": pieces,
        "mix": dict(DEFAULT_MIX, **show.get("mix", {})),
        "brand": brand,
        "fps": ep.get("fps", show.get("fps", 24)),
    }


def read_story(text_file):
    """Story text as narrated, from Markdown: '# Title', '## Chapter', '> quote', paragraphs.
    Returns [(tag, text)] with tag in h1/h2/blockquote/p."""
    blocks, para = [], []
    def flush():
        if para:
            blocks.append(("p", " ".join(para))); para.clear()
    for line in open(text_file, encoding="utf-8"):
        line = line.strip()
        if not line:
            flush(); continue
        m = re.match(r"(#{1,2})\s+(.*)", line)
        if m:
            flush(); blocks.append(("h1" if m.group(1) == "#" else "h2", m.group(2))); continue
        if line.startswith(">"):
            flush(); blocks.append(("blockquote", line.lstrip("> ").strip())); continue
        para.append(line)
    flush()
    return blocks
