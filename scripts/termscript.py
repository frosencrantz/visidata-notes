#!/usr/bin/env python3
"""Drive a terminal program from a keystroke script and capture screenshots.

Reads the same script format as the termrunner tool used by
https://github.com/jsvine/intro-to-visidata, so the scripts there work as
examples. One command per line; blank lines and lines starting with # are
ignored. Arguments are shell-quoted, and backslash escapes (\\n, \\t, \\x13,
\\x1b) in quoted strings are decoded, so Ctrl+S can be sent as "\\x13".

    INIT [--shell CMD] [--width N] [--height N]
        Start CMD (default: bash with terminal/misc/clean-bash.bashrc)
        in a WIDTHxHEIGHT terminal. Must come first.
    SEND TEXT [--enter]
        Type TEXT, optionally followed by Enter.
    ENTER
        Press Enter.
    AWAIT REGEX [--start-line N] [--end-line N] [--timeout SECS]
        Wait until REGEX matches the screen text (or the given slice of
        lines, Python-style, so --start-line -1 is the status bar).
        Fails with a dump of the screen if it never matches.
    PAUSE SECS
        Keep reading output for SECS seconds.
    CAPTURE NAME [--start-line N] [--end-line N] [--trim]
        Wait for the screen to settle, then write screenshots/NAME.svg and
        terminal/output/NAME.txt (optionally only a slice of lines).
        --trim drops the empty rows between a short sheet and the status bar.

Animations (an animated SVG, sized like the screenshots):

    ANIMATE NAME --alt TEXT
        Start recording screenshots/NAME.svg (and terminal/output/NAME.txt).
        Until END, every key sent is a frame: SEND of keys outside a prompt is a
        command (shown in the command list with its longname from the status
        bar); SEND while a prompt is open is typed into it. AWAIT, PAUSE and
        CAPTURE work as usual and add no time to the animation.
    CAPTION TEXT
        Caption shown from here until the next CAPTION ("\n" for a new line).
    HOLD SECS
        Keep the current frame on screen SECS seconds longer.
    POSTER
        Make the current frame the one shown without animation (reduced
        motion, PDF export). Default: the last frame.
    END
        Finish the animation and write it.

Usage: scripts/termscript.py terminal/scripts/nested-data.ts [...]
"""

import argparse
import html
import json
import os
import re
import shlex
import sys
import tempfile
import time
from pathlib import Path

import pexpect
import pyte

import termanim

REPO = Path(__file__).resolve().parent.parent
SVG_DIR = REPO / "screenshots"
TEXT_DIR = REPO / "terminal" / "output"
DEFAULT_SHELL = "bash --noprofile --rcfile terminal/misc/clean-bash.bashrc"

# How long the screen must be unchanged before CAPTURE takes the picture.
SETTLE_SECS = 0.4
DEFAULT_TIMEOUT = 15


class ScriptError(Exception):
    pass


def decode_escapes(s):
    return s.encode("latin-1", "backslashreplace").decode("unicode_escape")


# --- Terminal session ---------------------------------------------------------

class Session:
    def __init__(self, shell, width, height):
        self.width, self.height = width, height
        self.screen = pyte.Screen(width, height)
        self.stream = pyte.ByteStream(self.screen)
        self.state_dir = tempfile.TemporaryDirectory(prefix="vd-state-")
        env = {
            "PATH": os.environ["PATH"],
            "HOME": self.state_dir.name,
            "TERM": "xterm-256color",
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
            "TZ": "UTC",
            # terminal/misc/visidatarc.py reports idle state here (ANIMATE blocks)
            "TERMSCRIPT_STATE": os.path.join(self.state_dir.name, "termscript-state.json"),
        }
        self.state_path = env["TERMSCRIPT_STATE"]
        argv = shlex.split(shell)
        self.child = pexpect.spawn(argv[0], argv[1:], cwd=str(REPO), env=env,
                                   dimensions=(height, width))

    def pump(self, secs):
        """Feed any output produced within `secs` into the virtual screen.
        Returns True if anything arrived."""
        got = False
        deadline = time.monotonic() + secs
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return got
            try:
                data = self.child.read_nonblocking(65536, timeout=remaining)
            except pexpect.TIMEOUT:
                return got
            except pexpect.EOF:
                raise ScriptError("the terminal program exited")
            self.stream.feed(data)
            got = True

    def settle(self, quiet=SETTLE_SECS, timeout=DEFAULT_TIMEOUT):
        deadline = time.monotonic() + timeout
        while self.pump(quiet):
            if time.monotonic() > deadline:
                raise ScriptError("screen never stopped changing")

    def send(self, text):
        self.child.send(text.encode("utf-8"))
        self.pump(0.05)

    def lines(self, start=None, end=None):
        return self.screen.display[start:end]

    def await_(self, pattern, start, end, timeout):
        rx = re.compile(pattern)
        deadline = time.monotonic() + timeout
        while True:
            if rx.search("\n".join(self.lines(start, end))):
                return
            if time.monotonic() > deadline:
                raise ScriptError(f"timed out after {timeout}s waiting for "
                                  f"{pattern!r}; screen was:\n" + self.dump())
            self.pump(0.1)

    def vd_state(self):
        """VisiData's last idle report (keys consumed, busy, sheet stack), or None."""
        try:
            with open(self.state_path) as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def cells(self):
        """The screen as rows of (char, fg, bg, bold, underline, italic), with colors
        resolved to what's drawn, so equal-looking screens compare equal."""
        rows = []
        for y in range(self.height):
            line = self.screen.buffer[y]
            row = []
            for x in range(self.width):
                fg, bg, bold, underline, italic = cell_style(line[x])
                ch = line[x].data
                if not ch.strip() and not underline:
                    row.append((ch, "", bg, False, False, False))
                else:
                    row.append((ch, fg, bg, bool(bold), bool(underline), bool(italic)))
            rows.append(tuple(row))
        return tuple(rows)

    def settle_idle(self, keys, confirm=0.5, timeout=DEFAULT_TIMEOUT):
        """Wait until VisiData has consumed `keys` keystrokes in total, has no threads
        running, and the screen stays the same for `confirm` seconds while idle."""
        deadline = time.monotonic() + timeout
        while True:
            self.pump(0.05)
            st = self.vd_state()
            if st and st["keys"] == keys and not st["busy"]:
                before = self.cells()
                self.pump(confirm)
                st2 = self.vd_state()
                if st2 and st2["keys"] == keys and not st2["busy"] and self.cells() == before:
                    return before, st2["sheets"]
            if time.monotonic() > deadline:
                raise ScriptError(f"VisiData never went idle (expected {keys} keys, state {st}); "
                                  "screen was:\n" + self.dump())

    def dump(self):
        return "\n".join(f"{i:3}| {l}" for i, l in enumerate(self.lines()))

    def close(self):
        self.child.terminate(force=True)
        self.state_dir.cleanup()


# --- Rendering ------------------------------------------------------------------

# Colors for the 16 named ANSI colors (a dark, GitHub-friendly theme).
PALETTE = {
    "black": "#1e1e1e", "red": "#e06c75", "green": "#98c379", "brown": "#e5c07b",
    "blue": "#61afef", "magenta": "#c678dd", "cyan": "#56b6c2", "white": "#d0d0d0",
    "brightblack": "#5c6370", "brightred": "#ff7b86", "brightgreen": "#b5e890",
    "brightbrown": "#ffd68a", "brightblue": "#7cc5ff", "brightmagenta": "#de9bf2",
    "bfightmagenta": "#de9bf2",  # sic: pyte's typo for bright magenta
    "brightcyan": "#7fd6e0", "brightwhite": "#ffffff",
}
DEFAULT_FG, DEFAULT_BG = "#d0d0d0", "#1e1e1e"
# Because "black" is drawn as dark gray, xterm-256 color 232 (VisiData's
# current-column background, a hair lighter than black) must be lifted to
# stay a hair lighter than the background.
HEX_OVERRIDES = {"080808": "#282828"}
CELL_W, CELL_H, FONT_SIZE, PAD = 8.4, 17, 14, 12
FONT = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'DejaVu Sans Mono', monospace"


def color(value, default):
    if value == "default":
        return default
    if value in PALETTE:
        return PALETTE[value]
    if re.fullmatch(r"[0-9a-fA-F]{6}", value):
        return HEX_OVERRIDES.get(value.lower(), "#" + value.lower())
    return default


def cell_style(ch):
    fg, bg = color(ch.fg, DEFAULT_FG), color(ch.bg, DEFAULT_BG)
    if ch.reverse:
        fg, bg = bg, fg
    return fg, bg, ch.bold, ch.underscore, ch.italics


def render_svg(screen, rows):
    width = screen.columns * CELL_W + 2 * PAD
    height = len(rows) * CELL_H + 2 * PAD
    bgs, texts = [], []
    for y, row in enumerate(rows):
        line = screen.buffer[row]
        ty = PAD + y * CELL_H
        x = 0
        while x < screen.columns:
            # Group consecutive cells with identical styling into one run.
            style = cell_style(line[x])
            run_start, chars = x, []
            while x < screen.columns and cell_style(line[x]) == style:
                chars.append(line[x].data)
                x += 1
            fg, bg, bold, underline, italic = style
            n = x - run_start
            px = PAD + run_start * CELL_W
            if bg != DEFAULT_BG:
                bgs.append(f'<rect x="{px:.1f}" y="{ty}" width="{n * CELL_W:.1f}" '
                           f'height="{CELL_H}" fill="{bg}"/>')
            text = "".join(chars)  # wide chars are followed by an empty cell
            if not text.strip():
                continue
            # SVG collapses ordinary spaces even with xml:space, which would
            # squeeze the run's glyphs out of their cells.
            text = text.replace(" ", "\u00a0")
            attrs = [f'x="{px:.1f}"', f'y="{ty + CELL_H - 4}"',
                     f'textLength="{n * CELL_W:.1f}"']
            if fg != DEFAULT_FG:
                attrs.append(f'fill="{fg}"')
            if bold:
                attrs.append('font-weight="bold"')
            if italic:
                attrs.append('font-style="italic"')
            if underline:
                attrs.append('text-decoration="underline"')
            texts.append(f'<text {" ".join(attrs)}>{html.escape(text, quote=False)}</text>')
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" '
        f'viewBox="0 0 {width:.1f} {height}" role="img">',
        f'<rect width="100%" height="100%" rx="6" fill="{DEFAULT_BG}"/>',
        *bgs,
        f'<g font-family="{FONT}" font-size="{FONT_SIZE}" fill="{DEFAULT_FG}" '
        f'lengthAdjust="spacingAndGlyphs" xml:space="preserve">',
        *texts,
        "</g>",
        "</svg>",
        "",
    ])


def capture(session, name, start, end, trim):
    session.settle()
    display = session.lines()
    rows = list(range(len(display)))[start:end]
    if trim:
        # Keep one empty row of breathing room above the last (status) row.
        while len(rows) > 2 and not display[rows[-2]].strip() and not display[rows[-3]].strip():
            del rows[-2]
    SVG_DIR.mkdir(parents=True, exist_ok=True)
    TEXT_DIR.mkdir(parents=True, exist_ok=True)
    (SVG_DIR / f"{name}.svg").write_text(render_svg(session.screen, rows))
    text = "\n".join(display[r].rstrip() for r in rows).rstrip("\n") + "\n"
    (TEXT_DIR / f"{name}.txt").write_text(text)
    print(f"  captured {name}")


STYLE = {"CELL_W": CELL_W, "CELL_H": CELL_H, "FONT_SIZE": FONT_SIZE, "PAD": PAD, "FONT": FONT,
         "DEFAULT_FG": DEFAULT_FG, "DEFAULT_BG": DEFAULT_BG}


# --- Animations ---------------------------------------------------------------------

KEY_GAP, CMD_GAP, TYPE_LEAD, TYPE_GAP, SUBMIT_GAP = 0.25, 0.9, 0.4, 0.08, 0.6
SHEETLIST_RE = re.compile(r"^\s*(?:…\s*)?\d+\S")
LONGNAME_RE = re.compile(r"(\S+)\s{3}([a-z][\w-]*)")


class Animation:
    def __init__(self, session, name, alt):
        if not alt:
            raise ScriptError("ANIMATE needs --alt TEXT describing the animation")
        session.settle()
        st = session.vd_state()
        if st is None:
            raise ScriptError("ANIMATE needs VisiData running with terminal/misc/visidatarc.py")
        self.session, self.name, self.alt = session, name, alt
        self.keys = st["keys"]
        self.t, self.frames, self.commands, self.captions = 0.0, [], [], []
        self.poster = None
        self.frame()

    def frame(self):
        screen, sheets = self.session.settle_idle(self.keys)
        self.frames.append({"t": round(self.t, 3), "screen": screen, "sheets": sheets})

    def prompt_open(self):
        return not SHEETLIST_RE.match(self.session.lines()[-1])

    def longname(self):
        # The status bar shows "KEYS   longname": take the last such field (keys like
        # "z|" contain the sheet-list separator, so don't split on it).
        found = LONGNAME_RE.findall(self.session.lines()[-1])
        return found[-1][1] if found else None

    def key(self, ch):
        self.session.send(ch)
        self.keys += 1
        self.frame()

    def send(self, text, enter):
        if self.prompt_open() and self.commands:
            # typing into a prompt the previous command opened
            self.t += TYPE_LEAD
            for i, ch in enumerate(text):
                if i:
                    self.t += TYPE_GAP
                self.key(ch)
            self.commands[-1]["arg"] += text
        else:
            if len(self.frames) > 1 or self.t > 0:
                self.t += CMD_GAP
            cmd = {"t": round(self.t, 3), "keys": text, "longname": None, "arg": ""}
            self.commands.append(cmd)
            for i, ch in enumerate(text):
                if i:
                    self.t += KEY_GAP
                self.key(ch)
            if not self.prompt_open():
                cmd["longname"] = self.longname()
        if enter:
            self.enter()

    def enter(self):
        self.t += SUBMIT_GAP
        self.key("\r")
        if self.commands and not self.commands[-1]["longname"] and not self.prompt_open():
            self.commands[-1]["longname"] = self.longname()

    def caption(self, text):
        self.captions.append((round(self.t, 3), decode_escapes(text)))

    def hold(self, secs):
        self.t += secs

    def finish(self):
        total = round(self.t + 2.0, 3)
        anim = {"name": self.name, "alt": self.alt, "frames": self.frames, "commands": self.commands,
                "captions": self.captions, "total": total,
                "poster": self.poster if self.poster is not None else len(self.frames) - 1}
        SVG_DIR.mkdir(parents=True, exist_ok=True)
        TEXT_DIR.mkdir(parents=True, exist_ok=True)
        (SVG_DIR / f"{self.name}.svg").write_text(termanim.render(anim, STYLE))
        (TEXT_DIR / f"{self.name}.txt").write_text(termanim.frames_text(anim))
        print(f"  animated {self.name} ({len(self.frames)} frames, {total:.1f}s)")


# --- Script interpreter -----------------------------------------------------------

# Per command: (number of positional args, {option: type}). A bool option is a flag.
COMMANDS = {
    "INIT": (0, {"--shell": str, "--width": int, "--height": int}),
    "SEND": (1, {"--enter": bool}),
    "ENTER": (0, {}),
    "AWAIT": (1, {"--start-line": int, "--end-line": int, "--timeout": float}),
    "PAUSE": (1, {}),
    "CAPTURE": (1, {"--start-line": int, "--end-line": int, "--trim": bool}),
    "ANIMATE": (1, {"--alt": str}),
    "CAPTION": (1, {}),
    "HOLD": (1, {}),
    "POSTER": (0, {}),
    "END": (0, {}),
}


def parse_line(line):
    """Split a script line into (command, positional args, options)."""
    cmd, *words = shlex.split(line)
    if cmd not in COMMANDS:
        raise ScriptError(f"unknown command {cmd}")
    npos, opts = COMMANDS[cmd]
    # Positional args come first, so keystrokes like "--" are never options.
    args, words, kw = words[:npos], words[npos:], {}
    if len(args) < npos:
        raise ScriptError(f"{cmd} needs {npos} argument(s)")
    while words:
        opt = words.pop(0)
        if opt not in opts:
            raise ScriptError(f"unknown option {opt} for {cmd}")
        kind = opts[opt]
        key = opt[2:].replace("-", "_")
        if kind is bool:
            kw[key] = True
        elif not words:
            raise ScriptError(f"{opt} needs a value")
        else:
            kw[key] = kind(words.pop(0))
    return cmd, args, kw


def run_script(path):
    print(path)
    session = anim = None
    try:
        for lineno, raw in enumerate(Path(path).read_text().splitlines(), 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            try:
                cmd, args, kw = parse_line(line)
                if cmd == "INIT":
                    session = Session(kw.get("shell", DEFAULT_SHELL),
                                      kw.get("width", 100), kw.get("height", 30))
                elif session is None:
                    raise ScriptError("the script must start with INIT")
                elif cmd == "SEND" and anim:
                    anim.send(decode_escapes(args[0]), kw.get("enter", False))
                elif cmd == "SEND":
                    session.send(decode_escapes(args[0]) + ("\r" if kw.get("enter") else ""))
                elif cmd == "ENTER" and anim:
                    anim.enter()
                elif cmd == "ENTER":
                    session.send("\r")
                elif cmd == "ANIMATE":
                    if anim:
                        raise ScriptError("ANIMATE inside another ANIMATE")
                    anim = Animation(session, args[0], kw.get("alt"))
                elif cmd in ("CAPTION", "HOLD", "POSTER", "END") and not anim:
                    raise ScriptError(f"{cmd} outside ANIMATE")
                elif cmd == "CAPTION":
                    anim.caption(args[0])
                elif cmd == "HOLD":
                    anim.hold(float(args[0]))
                elif cmd == "POSTER":
                    anim.poster = len(anim.frames) - 1
                elif cmd == "END":
                    anim.finish()
                    anim = None
                elif cmd == "AWAIT":
                    session.await_(args[0], kw.get("start_line"), kw.get("end_line"),
                                   kw.get("timeout", DEFAULT_TIMEOUT))
                elif cmd == "PAUSE":
                    session.pump(float(args[0]))
                elif cmd == "CAPTURE":
                    capture(session, args[0], kw.get("start_line"), kw.get("end_line"),
                            kw.get("trim", False))
            except (ScriptError, ValueError) as e:
                raise ScriptError(f"{path}:{lineno}: {line}\n{e}") from None
        if anim:
            raise ScriptError(f"{path}: ANIMATE {anim.name} has no END")
    finally:
        if session:
            session.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("scripts", nargs="+")
    args = ap.parse_args()
    try:
        for path in args.scripts:
            run_script(path)
    except ScriptError as e:
        sys.exit(f"error: {e}")


if __name__ == "__main__":
    main()
