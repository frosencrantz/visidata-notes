# VisiData config used only for screenshot capture.
# Anything here should make screenshots reproducible, not change behavior
# a reader would see when following the tutorial.
import random

# No network fetch on startup (the "message of the day" in the status bar).
options.motd_url = ''

# The help sidebar changes with version and context; keep the sheet uncluttered.
options.disp_sidebar = False

# Commands like select-random should pick the same rows every run.
random.seed(0)

# Don't draw the pop-up box of recent status messages ("selected 49 rows",
# "search wrapped", ...). It covers part of the sheet and disappears on the
# next keystroke; the status bar still shows counts like "•49".
from visidata import VisiData
VisiData.recentStatusMessages = property(lambda vd: '')

# In batch mode VisiData prints a timer ("[0.1s] 50%") to stderr while it
# replays; its value depends on machine speed, so leave it out.
VisiData.outputProgressEvery = lambda vd, sheet, seconds=0.5: None

# Animation support for scripts/termscript.py (ANIMATE blocks). Only active when
# termscript sets TERMSCRIPT_STATE. Each time VisiData is about to wait for a key it
# repaints the whole screen, so the captured screen never depends on curses'
# incremental updates, and writes how many keys it has consumed, whether background
# threads are still running, and the sheet stack. termscript snapshots an animation
# frame only once every key it sent has been consumed and nothing is running, so the
# result doesn't depend on machine speed.
import json as _ts_json
import os as _ts_os
_ts_path = _ts_os.environ.get('TERMSCRIPT_STATE')
if _ts_path:
    _ts_getkeystroke = VisiData.getkeystroke
    _ts = {'keys': 0, 'seq': 0}

    def _termscript_getkeystroke(self, scr, vs=None):
        try:
            scr.clearok(True)
            scr.refresh()
        except Exception:
            pass
        _ts['seq'] += 1
        try:
            sheets = [{'name': s.name, 'rows': s.nRows, 'selected': s.nSelectedRows}
                      for s in reversed(self.activeStack)]
        except Exception:
            sheets = []
        state = {'keys': _ts['keys'], 'busy': bool(self.unfinishedThreads or self.pendingKeys),
                 'seq': _ts['seq'], 'sheets': sheets}
        with open(_ts_path + '.tmp', 'w') as f:
            _ts_json.dump(state, f)
        _ts_os.replace(_ts_path + '.tmp', _ts_path)
        k = _ts_getkeystroke(self, scr, vs)
        if k:
            _ts['keys'] += 1
        return k

    VisiData.getkeystroke = _termscript_getkeystroke
