# Magrow

A local macro recorder for Windows — record mouse and keyboard, play it back in a loop.
Like TinyTask, but you can read every line of it.

*[Leia em português](README.pt-BR.md)*

![Magrow main window](docs/janela.png)

## Why

Every macro recorder is, technically, a global keystroke capturer — it has to be. That
makes "just download this .exe" a bad deal: you are installing something that sees
everything you type, and you cannot check what it does with it.

Magrow is the same tool written so you can audit it:

- **One file.** No obfuscation, no bundled binary. Search it for `socket`, `requests`,
  `urllib`, `subprocess` — there are none.
- **No network.** The program never opens a connection. Block `python.exe` in your
  firewall and nothing changes.
- **Minimal, visible persistence.** No registry keys, no service, no scheduled task, no
  copying itself anywhere. It touches disk in exactly two places, both next to the
  program and only when you ask: the `macros/` folder and `config.json`.
- **Capture is gated.** Events are only accumulated while recording is on — see the
  `if not self.active: return` at the top of every `Recorder` callback.
- **Optional window scoping.** Turn on *capture only while the target window is focused*
  and nothing you type outside the game is ever read — the check runs before anything
  else in `Recorder._in_scope`.

## Install

Requires Python 3.8+ ([python.org](https://www.python.org/downloads/) — check
**"Add python.exe to PATH"** during install).

```
pip install -r requirements.txt
python Magrow.py
```

On Windows you can also drop `Magrow.bat` next to `Magrow.py` and double-click it. If
Python is missing it offers to install it through `winget` (Windows' own package manager,
no admin needed); then it installs the two dependencies and launches the app. Nothing to
download by hand.

## Usage

| Key | Action |
|-----|--------|
| F9  | start recording (press again to stop) |
| F10 | stop everything — recording or playback (panic button) |
| F11 | play |
| F8  | compact mode: hide the window, keep a floating panel |

All four are rebindable in the Settings tab.

- **Library** (left) — every macro in the `macros/` folder, one click to load.
- **Repeats** — `0` means loop until you press stop.
- **Speed** — 0.25x to 4x.
- **Compact mode** — a 252px always-on-top panel with the same transport buttons, so you
  can drive the macro without leaving the game.
- **Target window** — anchors the macro to the game window, so moving it no longer breaks
  the recording. Detected automatically when you start recording from inside the game, or
  set by hand in Settings.
- **Countdown** — 3 seconds between pressing play and the macro starting, so you can click
  back into the game.

<p align="center">
  <img src="docs/compacto.png" width="380" alt="Compact panel">
</p>

Macros are plain JSON. Open one in a text editor and you can read every recorded event.

## How it works

Three implementation details matter more than the rest, and all three exist because of
games specifically:

**Hotkeys use `RegisterHotKey`, not a keyboard hook.** A hook is the first thing
fullscreen games and anti-cheat cut off — the symptom is a hotkey that works when your
window has focus and silently dies when you are in the game. `RegisterHotKey` reserves
the key with Windows itself. Side effect: the reserved key stops reaching the game.

**Clicks go through `SendInput` with absolute coordinates**, not `SetCursorPos` +
`mouse_event`. Games reading raw input tend to ignore the older combination.

**Coordinates are anchored to the target window.** Each event stores its position
relative to the window's top-left corner alongside the absolute one; on playback the
window is located again and the offset (and any resize) is applied. Macros survive the
window moving, and can be shared with someone whose window sits elsewhere. Older
recordings without the relative fields still play back on absolute coordinates.

**A click is held for a minimum of 55ms.** A click shorter than one frame does not exist
from the game's point of view: if the button goes down and up inside the same 16ms frame
at 60fps, nothing happened. There is also a 25ms pause between moving the cursor and
pressing, so the game registers what is under it. Both are adjustable in Settings.

## Limitations

- **Camera movement.** Games lock the cursor and read the mouse through raw input, so
  replaying absolute positions often does not rotate the camera. Clicks and keys work;
  camera is the part that usually fails. Recording relative deltas is on the roadmap.
- **Window anchoring is by title.** If the game window cannot be found by its recorded
  title, playback falls back to the absolute coordinates and says so in the status line.
- **Exclusive fullscreen.** No program can draw over it, including this one — switch the
  game to borderless windowed if you want the floating panel.
- **Windows only** for the native input path and global hotkeys. The rest of the code is
  cross-platform and falls back to pynput elsewhere.

See [ROADMAP.md](ROADMAP.md) for what is planned and what is already done.

## A note on game automation

Automating gameplay violates the terms of service of most online games, Roblox included,
and a perfectly regular loop running for hours is the easiest possible pattern to flag.
The ban risk is real and it is yours to weigh. For repetitive work outside games — forms,
editing, testing — none of that applies.

## License

MIT — see [LICENSE](LICENSE).
