#!/usr/bin/env python3
"""Render an episode's stage to a 1080p MP4 (H.264 + AAC) for YouTube and Spotify.

    python3 render.py --show show.json --episode eps/01                      # full video
    python3 render.py --show show.json --episode eps/01 --stills 5,80,140    # PNG stills at those seconds
    python3 render.py --show show.json --episode eps/01 --from 260 --to 300  # one stretch, for review
    python3 render.py --show show.json --episode eps/01 --serve              # preview in a browser

Headless Chromium draws every frame through window.seek(t); several browsers render chunks in
parallel and ffmpeg joins them and adds the episode audio. Needs playwright
(pip install playwright && playwright install chromium) and ffmpeg. Run build_timeline.py first.
Writes <episode>/out/<slug>-1080p.mp4 (master, CRF 18) and <slug>-1080p-upload.mp4 (CRF 24, ~1/3 the size).
"""
import argparse, base64, functools, http.server, json, multiprocessing as mp, os, subprocess, threading, time

STAGE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stage")


def serve(show_dir, ep_dir, port=0):
    roots = {"/stage/": STAGE, "/show/": show_dir, "/ep/": ep_dir}

    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
        def translate_path(self, path):
            path = path.split("?", 1)[0].split("#", 1)[0]
            for prefix, root in roots.items():
                if path.startswith(prefix):
                    rel = os.path.normpath(path[len(prefix):]).lstrip("/")
                    if rel.startswith(".."):
                        break
                    return os.path.join(root, rel)
            return os.path.join(STAGE, "__nothing__")

    class Server(http.server.ThreadingHTTPServer):
        request_queue_size = 128  # several browsers load the stage at once

    srv = Server(("127.0.0.1", port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv.server_address[1]


def open_stage(p, port):
    browser = p.chromium.launch(args=["--force-color-profile=srgb", "--disable-lcd-text"])
    page = browser.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: m.type in ("warning", "error") and print("  [stage]", m.text, flush=True))
    url = f"http://127.0.0.1:{port}/stage/index.html"
    for attempt in range(4):
        errors.clear()
        page.goto(url)
        try:
            page.evaluate("window.__ready")
            if page.evaluate("typeof window.seek") == "function" and not errors:
                return browser, page
        except Exception as e:
            errors.append(str(e))
        time.sleep(1 + attempt)
    raise SystemExit("Stage failed to load: " + (errors[0] if errors else "seek() missing"))


def worker(args):
    idx, f0, f1, fps, port, out = args
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser, page = open_stage(p, port)
        cdp = page.context.new_cdp_session(page)
        enc = subprocess.Popen(
            ["ffmpeg", "-v", "error", "-y", "-f", "image2pipe", "-framerate", str(fps), "-c:v", "mjpeg", "-i", "-",
             "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
             "-x264-params", f"keyint={fps * 2}", out], stdin=subprocess.PIPE)
        for f in range(f0, f1):
            page.evaluate(f"seek({f / fps})")
            shot = cdp.send("Page.captureScreenshot", {"format": "jpeg", "quality": 94, "optimizeForSpeed": True})
            enc.stdin.write(base64.b64decode(shot["data"]))
            if idx == 0 and (f - f0) % (fps * 10) == 0:
                print(f"  worker 0: {100 * (f - f0) / max(1, f1 - f0):.0f}%", flush=True)
        enc.stdin.close(); enc.wait()
        browser.close()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", required=True)
    ap.add_argument("--episode", required=True)
    ap.add_argument("--stills", help="comma-separated seconds; writes PNGs instead of video")
    ap.add_argument("--from", dest="t0", type=float, default=0)
    ap.add_argument("--to", dest="t1", type=float)
    ap.add_argument("--workers", type=int, default=max(1, min(6, (os.cpu_count() or 4) - 2)))
    ap.add_argument("--serve", action="store_true", help="serve the stage for a browser preview")
    ap.add_argument("--no-upload-copy", action="store_true")
    a = ap.parse_args()

    show_dir = os.path.dirname(os.path.abspath(a.show))
    ep = os.path.abspath(a.episode)
    tl = json.load(open(os.path.join(ep, "build", "timeline.json")))
    fps, dur, slug = tl["fps"], tl["duration"], tl["slug"]
    outdir = os.path.join(ep, "out"); os.makedirs(outdir, exist_ok=True)

    if a.serve:
        port = serve(show_dir, ep, 8765)
        print(f"http://127.0.0.1:{port}/stage/index.html?t=30        one moment")
        print(f"http://127.0.0.1:{port}/stage/index.html?play=1      plays with audio   (Ctrl-C to stop)")
        threading.Event().wait()

    port = serve(show_dir, ep)
    if a.stills:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser, page = open_stage(p, port)
            for t in a.stills.split(","):
                page.evaluate(f"seek({float(t)})")
                path = os.path.join(outdir, f"still-{float(t):07.2f}.png")
                page.screenshot(path=path)
                print(path)
            browser.close()
        return

    t1 = min(a.t1 or dur, dur)
    F0, F1 = int(a.t0 * fps), int(t1 * fps)
    n = a.workers
    step = (F1 - F0 + n - 1) // n
    jobs = [(i, F0 + i * step, min(F1, F0 + (i + 1) * step), fps, port, os.path.join(outdir, f".part{i}.mp4"))
            for i in range(n) if F0 + i * step < F1]
    print(f"Rendering {F1 - F0} frames ({(F1 - F0) / fps:.1f}s) on {len(jobs)} workers...", flush=True)
    with mp.get_context("spawn").Pool(len(jobs)) as pool:
        parts = pool.map(worker, jobs)

    lst = os.path.join(outdir, ".parts.txt")
    open(lst, "w").write("".join(f"file '{p}'\n" for p in parts))
    full = a.t0 == 0 and t1 >= dur
    final = os.path.join(outdir, f"{slug}-1080p.mp4" if full else f"{slug}-{int(a.t0)}-{int(t1)}.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst,
                    "-ss", str(a.t0), "-i", tl["audio"], "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                    "-af", "apad", "-t", f"{(F1 - F0) / fps:.3f}", "-movflags", "+faststart", final], check=True)
    for p in parts:
        os.remove(p)
    os.remove(lst)
    print("Wrote", final)
    if full and not a.no_upload_copy:  # film grain makes the master big; this copy is what you upload
        up = final.replace("-1080p.mp4", "-1080p-upload.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", final, "-c:v", "libx264", "-preset", "slow", "-crf", "24",
                        "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", up], check=True)
        print("Wrote", up)


if __name__ == "__main__":
    main()
