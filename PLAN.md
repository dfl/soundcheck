# Unified A/B runs for instrument models (plan)

Goal: every render, reference cut, plot and metric for an A/B comparison lives in one
predictable place, named by date and feature, with a standard set of comparison images.
Works for every klangwerx instrument (Fujara, SingingBowl, Mandarine, sitar, sympathetic)
and the standalone repos (erhu, tanpura, berimbau, rangiin_re, triode-pod, korg, ...).

## Today (survey, 2026-12-27)

- `/private/tmp`: 394 wav/png in about 74 ad-hoc dirs (`/tmp/fable_jawari`, `/tmp/body2`, `/tmp/t8`, ...), 9 GB total. Names say nothing; macOS wipes them at random.
- Repo build dirs: 337 wav under `*/build*` (tanpura/build 145, triode-pod/build 100+, erhu/build_erhu/schelleng 28). Names like `hebei_f12m.wav`, no date, no record of the commit or params.
- Sibling dirs: `~/work/dsp/fujara_renders`, `berimbau_renders/r01..r06`.
- Tools: `~/.claude/dsp-tools/stft_ab.py` (side-by-side STFT + waveform), `rangiin_re/tools/ab_file.py` (listening file), `band_compare.py`, dipstik (Julia). The Python venv borrowed from `rangiin_re/.venv`.

## Design

**Split (decided 2026-12-27):** soundcheck only orchestrates: run folders, naming, references,
playback, calling tools, filing their output, index.html. All analysis and all plots live in
dipstik (Julia). The checks stay light: `julia dipstik.jl x.wav ...` never loads the plotting
library; plots go through `julia dipstik.jl plot <kind> ...`, which does.

### 1. One root, outside all repos

```
~/work/dsp/runs/                      # SOUNDCHECK_ROOT, not in any git repo
  erhu/
    20261227-1430-bow-pressure/
    20261227-1612-schelleng-recopy/
    latest -> 20261227-1612-schelleng-recopy
  fujara/
  tanpura/
  _scratch/                           # throwaway, gc'd after 3 days
```

- Run dir name: `%Y%m%d-%H%M-<feature>`, feature is a kebab slug (`bow-pressure`, `f02-recopy`). Sorts by time, greps by feature.
- Instrument = first path level. Default taken from the repo name of the cwd (`erhu`, `klangwerx` + `--inst fujara`).
- Nothing goes in `/tmp` or `build/` any more. `build/` is for compiled code only.

### 2. Inside a run

The top level holds only what a human reviews: listen, look, read. Everything a
machine made along the way goes in `work/`.

```
20261227-1430-bow-pressure/
  index.html      # open this: plots, audio players, summary table, notes
  notes.md        # DSP.md step 2: the observed differences, with times / Hz / dB
  summary.md      # dipstik table + distances vs ref, generated
  listen.wav      # ref | gap | a | gap | b, loudness-matched
  ref.wav         # the recording cut
  a.wav           # baseline render
  b.wav           # candidate render
  ablate-noise0.wav, ...   # extra variants: any <label>.wav
  01-stft.png  02-wave.png  03-diff.png  04-ltas.png  05-env.png
  work/           # intermediate artifacts, not for review
    run.json      # repo, git sha, dirty flag, command lines, params, t0 offsets, f0
    src/          # full-length sources before cutting, or symlinks to them
    renders/      # raw renderer output before cut / gain match, score and expression files
    dip/          # raw dipstik json, one per file
    analysis/     # pitch tracks, onset lists, aligned / resampled copies, npz caches
    logs/         # stdout/stderr of each `soundcheck render` and `soundcheck dip`
```

Rules:
- Top level: at most the reviewable wavs, numbered PNGs, `index.html`, `notes.md`, `summary.md`. `soundcheck` refuses to write anything else there.
- Any tool or one-off script gets the run's `work/` path from `soundcheck path work/<kind>` (or `$SOUNDCHECK_WORK`) for its scratch, so ad-hoc analysis files also land under `work/`.
- `soundcheck promote work/analysis/pitch.png --as 06-pitch` moves an intermediate up to the top level when it turns out to be worth looking at.
- `soundcheck gc --work-only` can drop `work/` of old runs and keep the reviewable top level (renders are reproducible from `run.json` + git sha).

Files are named by role, not by content. The content description lives in `work/run.json`.
That kills names like `hebei_f12m_new2.wav`.

### 3. One CLI: `soundcheck`

Own small repo `~/work/dsp/soundcheck`, Python standard library plus ffmpeg/ffplay, no analysis code. `soundcheck` on PATH (installed with `uv tool install --editable .`; `ab` is taken by Apache Bench).

| command | does |
|---|---|
| `soundcheck new <feature> [--inst erhu]` | makes the run dir, writes work/run.json (git sha, dirty), prints the path, updates `latest` |
| `soundcheck add <file>[@t0] [--as ref\|a\|b\|<label>] [--len S]` | copies or cuts the file in (ffmpeg decode for mp3/opus, DSP.md rule 16), records source + offset |
| `soundcheck render -- <cmd ... {out}>` | runs a renderer with `{out}` replaced by a path in the run, logs the command line |
| `soundcheck plot [--win MS] [--fmax HZ] [--f0 HZ]` | calls `dipstik plot` on the run's files in role order, writes the numbered PNGs at the top level |
| `soundcheck dip` | dipstik health + partial decay + cepstral distance vs ref, about 6 in parallel, writes `work/dip/*.json` and `summary.md` |
| `soundcheck listen` | builds `listen.wav` |
| `soundcheck ref add <name> <file>` | register a standard reference for the instrument (see 3a) |
| `soundcheck play <role\|ref\|file>[@t0] [--len S]` | play a file or a section of it (see 3b) |
| `soundcheck ls [inst]`, `soundcheck open [run]` | list runs; open the run's index.html |
| `soundcheck star`, `soundcheck gc` | keep a run forever; delete unstarred runs older than N days (dry run by default) |

Every command defaults to `latest` of the current instrument, so the usual round is:

```
soundcheck new bow-pressure
soundcheck add ~/rec/hebei.wav@12.3 --as ref --len 1.5
soundcheck render -- ./erhu_render phrase.txt --out {out} --as a
soundcheck render -- ./erhu_render phrase.txt --pressure 0.4 --out {out} --as b
soundcheck plot --win 30 --f0 293.7 && soundcheck dip
```

### 3a. Standard references

Some recordings are compared against again and again (the Fujara master, the erhu style takes). They are registered once per instrument:

```
runs/fujara/refs/
  master.src.mp3 -> ~/work/dsp/klangwerx/Futujara set - Demo ....mp3   # symlink to the original
  master.wav                                                            # one ffmpeg decode, float32
```

- `soundcheck ref add master <file>` makes the symlink and the decode; `soundcheck ref ls` lists them.
- Anywhere a file is accepted, a bare name means a registered reference: `soundcheck add master@12.3 --as ref --len 1.5`, `soundcheck play master@12.3 --len 1.5`.
- run.json records the reference name and the original path, so the cut can be redone.
- All cuts come from the same decode, so every run agrees on where 12.3 s is (DSP.md rule 16).

### 3b. Playing a section

`afplay` cannot start mid-file (its `-t` only limits duration); sox `play ... trim` starts mp3s 47 ms late (rule 16). `soundcheck play` wraps `ffplay -nodisp -autoexit -ss T0 -t LEN`:

- `soundcheck play b`: a role in the current run.
- `soundcheck play master@12.3 --len 1.5`: a section of a registered reference.
- `soundcheck play listen`: the A/B listening file.
- `--dry-run` prints the command instead of playing.

### 4. The comparison images (drawn by `dipstik plot`)

All plots share one time axis per row and one dB scale per figure. Real (ref) always first.

1. **`stft`**: side-by-side STFT, ref | a | b, same dB scale (what `stft_ab.py` does now). Linear 0-5 kHz plus a log-frequency strip.
2. **`wave`**: waveforms stacked, A on top, B below (and ref above both), same y scale; RMS envelope in dB overlaid on each. Optional attack zoom (`--zoom 0.12@0.05`).
3. **`diff`**: STFT of B minus A in dB, diverging colormap (blue = B quieter, red = B louder, clipped at +-20 dB), after alignment. Shows where in time and frequency the change landed.
4. **`ltas`**: long-term spectrum of each file overlaid in one plot, plus the Robel true envelope (cepstral order about SR/(2 f0)), and a lower panel with the envelope difference. For timbre / EQ questions (DSP.md rule 3).
5. **`env`**: per-partial dB vs time (h1..hN from `--f0`), A and B as solid/dashed in the same color per partial. For decay and level questions (rule 4).
6. **`residual`** (only when it makes sense, see below): aligned waveform B - A, and its STFT.

**When is a residual meaningful?** Only for two renders of the same score that should be sample-close (a refactor, a bug fix, an optimisation: green-to-green). The tool aligns by cross-correlation, gain-matches, and reports residual level in dB below A. For real vs model, phases never line up, so `soundcheck plot` skips the residual and shows the spectral overlay and diff instead. Mode is chosen automatically (`ref` present and compared = spectral; `a`/`b` only and correlation > 0.9 = residual) and can be forced with `--mode`.

All plots: dpi and size fixed so they are readable when opened with Read, titles carry file role, t0, window and f0.

### 5. index.html per run and per instrument

`soundcheck plot` also writes `index.html`: the PNGs, an `<audio>` player per wav, the dipstik table and notes.md up top; work/run.json params and a link list of `work/` in a collapsed section at the bottom. `~/work/dsp/runs/<inst>/index.html` lists all runs newest first with a thumbnail of `01-stft.png`. Local files only, opened in a browser.

### 6. Hooking it into the workflow

- `DSP.md`: new rule 0, "Every comparison starts with `soundcheck new <feature>`; renders and plots go only into the run dir; never /tmp or build/." Tools section points to `soundcheck` instead of stft_ab.py.
- `stft_ab.py` stays as a thin shim calling `soundcheck stft` so old commands keep working.
- Each instrument repo's renderer gets an `--out` flag if it lacks one (erhu `tools/erhu_render.py`, Fujara test renderer, tanpura, berimbau). One small commit per repo.
- Optional Claude Code PreToolUse hook: warn when a Bash command writes `*.wav` or `*.png` under `/tmp` or `build/`.

### 7. Cleaning up what exists

1. `soundcheck import <dir> --inst X --feature Y` moves an old dir into a run (date from the newest file mtime, work/run.json marked `imported`).
2. Inventory list first (dir, file count, size, newest date, guessed instrument) written to `runs/_import_inventory.md` for the user to mark keep / import / delete.
3. Nothing is deleted without that list being approved.

## Integration with the existing tools

soundcheck does not analyse or draw. It owns the folder and the naming, and calls dipstik
and the other tools on the run's files.

| tool | today (global CLAUDE.md / DSP.md) | with soundcheck |
|---|---|---|
| `stft_ab.py` | `stft_ab.py out.png real.wav@12.3 model.wav@0.5 --len 1.5 --win 30 --f0 98.2`, output path chosen by hand | ported to `dipstik plot stft` (same look, same flags); `soundcheck plot` calls it and files `01-stft.png`; `stft_ab.py` stays as a shim calling dipstik |
| dipstik | `julia dipstik.jl x.wav --json ...` by hand, results read from the terminal | `soundcheck dip [--freqs ...]` runs it on every role, about 6 in parallel (dipstik checks stereo per channel since e0034d0); raw json in `work/dip/`; `summary.md` table: DC, peak, clipping, decay per partial, cepstral distance to ref, and the real-vs-real floor when a second take (`ref2`) is in the run |
| Basic Pitch, rangiin_re tools, one-off scripts | write wherever | `soundcheck exec -- <cmd> {ref} {a} {b} {work}`: placeholders become the run's paths, stdout/stderr go to `work/logs/`, the command line goes into run.json. `soundcheck render` is the same thing with `{out}` |
| Python venv | borrowed from `rangiin_re/.venv` | not needed for A/B work: dipstik has its own Julia project (WAV, FFTW, CairoMakie) |

Doc updates once `plot` and `dip` exist (build step 7), shown to the user before editing:
- `~/.claude/CLAUDE.md`, DSP section: "Look first" points to `soundcheck plot`, "Then measure" to `soundcheck dip`, plus one line: every comparison starts with `soundcheck new <feature>`.
- `~/.claude/DSP.md`: rule 0 (runs only, never /tmp or build/), Tools section rewritten around soundcheck with the raw dipstik / stft_ab commands kept as the fallback.

## Code to extract from rangiin_re/tools (survey 2026-12-27)

Ported to Julia in dipstik's `src/analysis.jl` as plain functions (signal in, numbers out; no
global SR, no hard-coded paths), each with a test on a synthetic tone, checked against the Python
original on one real file. Best version of each, by file:function:

| function | from | used by |
|---|---|---|
| `load_mono` (resample, pick channel) | `body_from_notes.mono` | everything |
| `ltas`, `true_envelope` (dB, gated frames) | `true_env.py` (same as `cep_env.true_env`, which is in ln units) | ltas plot |
| per-frame true-envelope diff, same-pitch frames only | `cep_env.py` main | ltas plot, timbre checks |
| harmonic peaks + floor between harmonics, 1/6-octave diff | `harm_diff.harmonics` / `analyse` | ltas plot, HNR |
| `flux_onsets` (log flux, 1024/5 ms, 0.4-13 kHz, p75, 70 ms) | `fable2_rebuild.py:89-92` (inline) | stroke compare (DSP.md rule 15) |
| `env_db` 10 ms, stroke shape (attack 10-90 %, 60 ms decay slope) | `stroke_time_compare.env` / `strokes` | wave plot, stroke compare |
| `peak_to_floor` (p98 - p20, 1-3 kHz, 0.25 s) | `fable3_render.pf` | rule 14 check |
| `noise_floor` per band (between-harmonics and p20 modes) | `noise_bed.floor_db` | rule 12 check |
| per-harmonic dB vs time, AM depth after 0.4 s detrend | `fable2_flicker.py:11-15` | env plot |
| cents track of harmonic k, median of 3 strongest | `alto_copyvib.track` | pitch plot, wobble |
| partial decay dB/s (heterodyne DFT at k f0, within 45 dB of max) | `fit_string_decay.decay_rates` | env plot, cross-check of dipstik `--partials` |
| `refine_f0` (harmonic-sum grid +-3 %), octave check | `body_from_notes.refine_f0` + `body_from_bowed.track_f0` | --f0 auto |
| `min_phase_ir` from a dB curve | `body_from_notes.min_phase_ir` | "EQ the diff" follow-up |

New, not in rangiin_re: cross-correlation alignment, onset matching (count, matched within +-40 ms,
signed offset), fast pitch wobble std (track near 1 kHz, 40 ms frames, std after 0.3 s detrend),
LUFS-style loudness match (today every script matches RMS, over the whole file or the first second).

## Build order (each step usable on its own)

1. [done] soundcheck repo + venv, `soundcheck new` / `soundcheck add` / `soundcheck ls`, run.json. Tests on synthetic sines. [done] `ref`, `play`.
2. [done] dipstik: own Julia project, `dipstik plot stft` (port of stft_ab.py) + `dipstik plot wave`; `soundcheck plot` calls them. Try on one real erhu run.
3. [done] dipstik `src/analysis.jl` (stft, ltas, true envelope, alignment, harmonic tracks, decay rates) and `plot diff`, `plot ltas`, `plot env`. Still to port for checks: flux onsets + onset matching, peak-to-floor, noise floor per band, cents track + pitch wobble, refine_f0, min_phase_ir.
4. [done] residual mode (dipstik `plot residual`, `residual_stats`); soundcheck adds it when the run has renders and no `ref`.
5. [done] `soundcheck dip` (6 parallel, summary.md, distance to ref or the first file), `listen` (LUFS match, RMS for short clips, peak <= -1 dBFS), `exec` / `render`.
6. [done] index.html per run and per instrument.
7. [done] DSP.md update, stft_ab.py shim, `--out` in the renderers.
8. Inventory of old dirs, then import / delete with approval.
9. `soundcheck gc` / `soundcheck star`, optional hook.

## Decisions (2026-12-27)

- Root: `~/work/dsp/runs/` (override with `$SOUNDCHECK_ROOT`).
- References: cut clips are copied into the run; whole recordings are symlinked in `work/src/`.
- `soundcheck gc` retention: unstarred runs 30 days, `_scratch` 3 days.

## Audiovisual diff (done 2026-12-27)

- dipstik `layers`: per-file spectrograms on one aligned, gain-matched grid and dB scale; changes images (adds / louder / same / quieter / lacks, nih-faust-jit names); residue audio (sample residual for renders, spectral lacks/adds otherwise); layers.json.
- dipstik `plot changes` (07) and `--axes-dir` (pixel boxes of time axes).
- run page Compare panel: buttons a, b, ... (see and hear that file, switched at the same moment), diff (picture only, sound stays), hear what b lacks / adds; drag to loop alternating with the first file, click to seek, changes mode with legend, residue sources, ctrl/alt+wheel zoom, playheads and click-to-seek on the PNG plots. Play copies are 24-bit in work/play/.
- Not done: opacity / wipe modes, linked zoom of the PNG plots, per-region re-alignment for long phrases.

