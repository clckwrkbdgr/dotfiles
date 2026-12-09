"""Deprecated aliases for the former curses TUI widgets."""

import vintage
from textual.widgets import Input, OptionList, Static

__all__ = [
		'TextScreen', 'Prompt', 'Confirmation', 'Menu',
		'MessageLineOverlay', 'StatusLine',
		]

_REPLACEMENTS = {
		'TextScreen': (Static, 'Use textual.widgets.Static.'),
		'Prompt': (Input, 'Use textual.widgets.Input.'),
		'Confirmation': (Input, 'Use textual.widgets.Input.'),
		'Menu': (OptionList, 'Use textual.widgets.OptionList.'),
		'MessageLineOverlay': (Static, 'Compose a textual.widgets.Static into a Textual screen.'),
		'StatusLine': (Static, 'Compose a textual.widgets.Static into a Textual screen.'),
		}

def __getattr__(name): # pragma: no cover -- deprecated compatibility facade
	try:
		replacement, message = _REPLACEMENTS[name]
	except KeyError:
		raise AttributeError("module {0!r} has no attribute {1!r}".format(__name__, name))
	vintage.warn_deprecation(message, frame_correction=1)
	return replacement
