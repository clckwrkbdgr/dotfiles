"""Deprecated aliases for the former MVC and mode-loop framework."""

import vintage
from textual.app import App as TextualApp
from textual.screen import ModalScreen, Screen

__all__ = ['MVC', 'BaseOverlayMVC', 'OverlayMVC', 'ModalMVC', 'App']

_REPLACEMENTS = {
		'MVC': (Screen, 'Use textual.screen.Screen.'),
		'BaseOverlayMVC': (Screen, 'Use Textual screens and compose widgets.'),
		'OverlayMVC': (Screen, 'Use Textual screens and compose widgets.'),
		'ModalMVC': (ModalScreen, 'Use textual.screen.ModalScreen.'),
		'App': (TextualApp, 'Use textual.app.App.'),
		}

def __getattr__(name): # pragma: no cover -- deprecated compatibility facade
	try:
		replacement, message = _REPLACEMENTS[name]
	except KeyError:
		raise AttributeError("module {0!r} has no attribute {1!r}".format(__name__, name))
	vintage.warn_deprecation(message, frame_correction=1)
	return replacement
