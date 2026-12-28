# soundcheck

**One folder per A/B comparison, and a page to look and listen.**

![Compare panel](docs/compare.png)

When you model an instrument (or a hardware unit, or a recording), every round is a comparison:
the recording against one or more renders. The files pile up in `/tmp`, `build/` and the
desktop, and a week later nobody knows which plot belonged to which render. soundcheck keeps
each comparison in one dated folder, with the files you look at on top and everything else
in `work/`, and builds a page where you can see and hear the difference.

It orchestrates; the analysis and plots come from [dipstik](https://github.com/dfl/dipstik).

## Quick start

```bash
soundcheck new brighter-attack                 # ~/work/dsp/runs/<inst>/20261227-1430-brighter-attack/
soundcheck add rec.mp3@12.3 --len 1.5 --as ref # cut 1.5 s from 12.3 s (sample-accurate)
soundcheck render --as a -- ./render score.txt {out}
soundcheck plot                                # numbered PNGs + the Compare panel
soundcheck open                                # the page
```

`<inst>` is the git repository you run it from (or `--inst`, or `$SOUNDCHECK_INST`).

## The page

- **ref | ◧ | a**: see and hear that file; they switch at the same moment, so tapping
  between them is a blink comparison. ◧ is a wipe: drag the divider.

  ![Wipe: ref left, a right](docs/wipe.png)
- **a − ref**: where a has more (orange) or less (blue) than the reference, cell by cell,
  aligned and level-matched. Inside it, **− ± +** play what a lacks, both, or what a adds,
  and light up only that part of the picture.

  ![+ : only what a adds](docs/adds.png)
- Drag on the picture to loop a region; click a plot below to seek there.
- Fill = what you see, blue underline = what you hear. Keys are in the tooltips.

## A run

```
20261227-1430-brighter-attack/
  ref.wav  a.wav  b.wav       the files, by role
  01-stft.png ... 07-changes.png
  notes.md                    what you saw: times, Hz, dB
  summary.md                  soundcheck dip: levels, pitch, distance to ref
  index.html                  the page
  work/                       run.json, sources, renders, logs, dipstik output
```

Standard references (a master recording you compare against again and again) are
registered once per instrument: `soundcheck ref add master master.mp3`, then
`soundcheck add master@12.3 --as ref` in any run.

## Commands

| | |
|---|---|
| `new <feature>` | start a run |
| `add file[@t0] --as role [--len s]` | copy or cut a file into the run (ffmpeg, so mp3 delay is trimmed) |
| `render --as role -- cmd ... {out}` | run a renderer into the run; its command line is recorded |
| `exec -- cmd {ref} {a} {work}` | run anything on the run's files, logged |
| `plot` | dipstik plots and the Compare panel |
| `dip [-- dipstik flags]` | dipstik checks on every file, a table in `summary.md` |
| `listen` / `play a@1.2 --len 0.5` | loudness-matched `listen.wav` / play one section |
| `open`, `ls`, `path`, `index`, `ref` | the page, list runs, paths, rebuild pages, references |

Runs are picked with `--run` (name, prefix or part of the feature); the default is the latest.

## Install

```bash
uv tool install --editable .        # puts `soundcheck` on your PATH
```

Needs ffmpeg and ffplay, and [dipstik](https://github.com/dfl/dipstik) with Julia
(`$SOUNDCHECK_DIPSTIK` points to `dipstik.jl`, default `~/work/dsp/dipstik/dipstik.jl`).
Runs go to `$SOUNDCHECK_ROOT`, default `~/work/dsp/runs`.

## Tests

```bash
uv run pytest
```

## License

MIT
