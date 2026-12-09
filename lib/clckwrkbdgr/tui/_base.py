"""Deprecated aliases for the former curses-based TUI helpers."""

import vintage
from textual.app import App as TextualApp
from textual.binding import Binding
from textual.screen import Screen

__all__ = ['Key', 'Keymapping', 'Curses', 'Mode', 'ModeLoop']

_REPLACEMENTS = {
		'Key': (str, 'Use Textual key strings from key events.'),
		'Keymapping': (Binding, 'Use textual.binding.Binding.'),
		'Curses': (TextualApp, 'Use textual.app.App and run it with Textual.'),
		'Mode': (Screen, 'Use textual.screen.Screen.'),
		'ModeLoop': (TextualApp, 'Use textual.app.App to manage screens and input.'),
		}

def __getattr__(name): # pragma: no cover -- deprecated compatibility facade
	try:
		replacement, message = _REPLACEMENTS[name]
	except KeyError:
		raise AttributeError("module {0!r} has no attribute {1!r}".format(__name__, name))
	vintage.warn_deprecation(message, frame_correction=1)
	return replacement
