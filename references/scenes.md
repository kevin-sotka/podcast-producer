# Scene types

Every scene has `type` and `at`. Times: a phrase as spoken (matched loosely: case and punctuation
ignored), a number of seconds, or `"@end"` (end of the audio). `until` is optional on background
scenes (they last until the next background scene) and needed on `"layer": "over"` scenes.

| type | layer | fields | what it does |
|---|---|---|---|
| `showopen` | bg | `src`, `tagline`? | Logo with a glow that follows the audio, show name settling in, tagline. Under the theme and intro. Captions stay on. |
| `title` | bg | `src` | Episode eyebrow ("Show · Episode N"), title, subtitle over a slow push-in. No captions. |
| `photo` | bg | `src`, `credit`, `kb`, `frame` (`card`/`cover`), `tilt` | Ken Burns on an image. Wide images 1600 px+ fill the frame; smaller ones become framed cards. |
| `chapter` | bg | `num`, `title`, `src`, `min` | Chapter title card. Use one per `##` heading, `"min": 4`. No captions. |
| `quote` | bg | `src`, `text` | Pull quote; each word lights up as it's spoken. `text` must match the narration word for word. No captions. |
| `list` | bg | `src`, `heading`, `items: [{at, t}]` | Image card on the left, a grid of items appearing as each is named. |
| `slogan` | bg or over | `kicker`, `text`, `small` | Big centered phrase over a dimmed, blurred frame. |
| `finale` | bg | `src`, `line: {at, t}` | Slow push-in with rising wisps; the closing line fades in and captions step aside. |
| `sources` | bg | `src`, `items: [{at, t, by}]`, `more` | Each source appears as the narrator names it. |
| `endcard` | bg | `src` | "Thanks for listening", the next episode (`episode.next`), `brand.endcard_lines`, credits. Hides captions and the corner logo. |
| `lower` | over | `name`, `role`, `until` | Lower-third name card. |
| `stat` | over | `big`, `small`, `pos` (`right`/`right-low`), `until` | A number in a box on the right. |
| `stamp` | over | `text`, `pos: [x%, y%]`, `rot`, `until` | A rubber stamp slammed onto the frame. |

`kb` is `[[scale, x%, y%], [scale, x%, y%]]`: start and end zoom and focus point.

## Adding your own
Add an entry to `TYPES` in `stage/stage.js`:
```js
myscene: {
  nocap: false,               // true hides captions while this scene is on top
  fadeIn: 0.7,                // seconds
  build(s) { return el(`<div class="scene myscene">...</div>`); },
  update(s, t, lt, node) { /* t = episode time, lt = time since the scene began */ },
},
```
Draw everything from `t`/`lt` (no CSS transitions or timers). Helpers: `ramp(t, start, dur)`,
`eOut`, `lerp`, `clamp`, `ss`, `rng(seed)`, `svg(inner)`, `wordsBetween(a, b)` (spoken words with
times), `IMGS[src]` (preloaded images), `asset(file)`. Bespoke explainers (an animated route map,
a bar chart that fills as numbers are read, a "versus" card) are where a video stops looking like
a slideshow: anchor each beat to the phrase that introduces it.

## Brand
show.json `brand.palette` sets CSS variables: `bg`, `paper`, `ink`, `ink_dim`, `accent`,
`accent_hi`, `accent_dim`, `alert`. `brand.font` sets the typeface. The progress bar is a little
locomotive on a track with a station per chapter; restyle `#rail` in `stage/stage.css` for a
different show.
