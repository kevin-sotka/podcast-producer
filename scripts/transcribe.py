#!/usr/bin/env python3
"""Word timings with faster-whisper. The transcript only supplies timing; captions take their
spelling from the script text, so mishearings don't matter much.

    python3 transcribe.py clip.mp3 clip.words.json          # one file
    python3 transcribe.py --show show.json --episode eps/01  # every clip of an episode still missing timings
"""
import argparse, json, os, sys

_model = None


def transcribe(audio, out):
    global _model
    from faster_whisper import WhisperModel
    _model = _model or WhisperModel(os.environ.get("WHISPER_MODEL", "small.en"), device="cpu", compute_type="int8")
    segs, _ = _model.transcribe(audio, word_timestamps=True, beam_size=5)
    data = []
    for s in segs:
        data.append({"start": s.start, "end": s.end, "text": s.text,
                     "words": [{"w": w.word, "s": w.start, "e": w.end} for w in s.words]})
        print(f"{s.start:7.2f} {s.text}", flush=True)
    json.dump(data, open(out, "w"), indent=1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("audio", nargs="?")
    ap.add_argument("out", nargs="?")
    ap.add_argument("--show")
    ap.add_argument("--episode")
    ap.add_argument("--force", action="store_true", help="re-transcribe even if timings exist")
    a = ap.parse_args()
    if a.audio and a.out:
        return transcribe(a.audio, a.out)
    if not (a.show and a.episode):
        ap.error("give AUDIO OUT, or --show and --episode")
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import showconfig
    plan = showconfig.load(a.show, a.episode)
    for p in plan["pieces"]:
        if a.force or not os.path.exists(p["words"]):
            print(f"== {p['key']}: {p['audio']}")
            transcribe(p["audio"], p["words"])
        else:
            print(f"== {p['key']}: timings already at {p['words']}")


if __name__ == "__main__":
    main()
