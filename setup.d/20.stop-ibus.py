#!/usr/bin/env python
import os, sys
try:
	from pathlib2 import Path
except ImportError:
	from pathlib import Path
from clckwrkbdgr import xdg
import clckwrkbdgr.fs
import clckwrkbdgr.jobsequence.context
context = clckwrkbdgr.jobsequence.context.init(
		verbose_var='DOTFILES_SETUP_VERBOSE',
		skip_platforms='Windows',
		script_rootdir=Path.home(),
		)
import subprocess
from clckwrkbdgr import pyshell
if not pyshell.which('ibus'):
	context.done()
if 0 != subprocess.call(['pgrep', 'ibus'], stdout=subprocess.DEVNULL):
	context.done()
context | subprocess.call(['ibus', 'exit'])
context.done()
