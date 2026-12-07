# Publishing an episode

Checked December 2026. Platforms change; confirm anything that looks different.

## Audio host (Buzzsprout, or similar)
- Upload `out/<slug>-podcast.mp3`. Title, description, episode number, artwork.
- Paste the chapter list into the description; most apps make timestamps clickable.
- Replacing audio on an episode that's already out (e.g. adding music later): Buzzsprout →
  episode → Edit This Episode → **Replace audio file**. URL, title and stats are kept; people
  who already downloaded keep the old file.
- Apple Podcasts and most apps follow the RSS feed automatically.

## YouTube
- Upload `out/<slug>-1080p-upload.mp4`.
- Title: "Episode N: <title> | <Show>". Description: one hook line, the chapter list
  (first line must be `0:00`), links to the show and the written version.
- Subtitles → upload `build/captions.srt` as English. Better than auto-captions on names.
- Thumbnail: 1280x720 (a still of the title card works; `render.py --stills` then crop).
- Add it to the channel's Podcast playlist (YouTube Studio → Content → Podcasts) so it shows up
  in YouTube Music and podcast search.
- End screen: last 5 to 20 s; the end card leaves room for it.

## Spotify
- Video lives on Spotify, separate from the RSS audio. Either the host pushes it (Buzzsprout's
  video plan, Spotify must approve the show) or you upload it yourself in Spotify for Creators
  once the show is claimed there (the host adds a verification email to the feed).
- Spec: MP4, 16:9, 1080p or higher, 24/25/30 fps. The burned-in captions cover accessibility,
  since Spotify takes no caption file.
- Video plays don't show up in the host's stats.

## Socials
- A 30 to 60 s vertical clip (1080x1920) of the best moment, captions burned in, link in bio or reply.
- Post the YouTube link with one strong line from the episode and the thumbnail.
- Newsletter / blog: embed the YouTube video or the host's player on the episode's page.
