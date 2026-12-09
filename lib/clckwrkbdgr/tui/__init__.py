"""Deprecated compatibility facade; new interfaces are provided by Textual."""

from . import _base, app, widgets

__all__ = ['app', 'widgets'] + _base.__all__ + app.__all__ + widgets.__all__


def __getattr__(name): # pragma: no cover -- deprecated compatibility facade
	for module in (_base, app, widgets):
		if name in module.__all__:
			return getattr(module, name)
	raise AttributeError("module {0!r} has no attribute {1!r}".format(__name__, name))
