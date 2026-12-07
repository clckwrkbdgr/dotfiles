import string
import logging
Log = logging.getLogger('rogue')
from collections import namedtuple
from contextlib import contextmanager
from clckwrkbdgr import text
from clckwrkbdgr.math import Point, Direction, Rect, Size
from clckwrkbdgr.math.grid import Matrix
from rich.text import Text
from textual.app import App
from textual.binding import Binding
from textual.screen import ModalScreen, Screen
from textual.widgets import Static
from ._base import Events

ESCAPE = '\x1b'

def game_binding(key, command, description='', key_display=None, *args):
	parameters = (key, command) + args
	return Binding(key, 'game({0})'.format(', '.join(repr(value) for value in parameters)),
			description, key_display=key_display, priority=True)

class GameScreenMixin(object):
	TRANSPARENT = False
	SCREEN_CLASSES = 'game-screen'
	def __init__(self):
		super(GameScreenMixin, self).__init__(classes=self.SCREEN_CLASSES)
		self._ready = False
	def compose(self):
		yield Static('', id='screen-content', markup=False, expand=True)
	def on_mount(self):
		self.ui = _TextualUI(self.app, self.query_one('#screen-content', Static))
		self._prepare_input()
	def on_screen_resume(self, event):
		self._prepare_input()
	def on_resize(self, event):
		if hasattr(self, 'ui'):
			self.ui.resize()
			self._redraw()
	def _redraw(self):
		with self.ui.redraw(clean=not self.TRANSPARENT):
			self.redraw(self.ui)
	def _prepare_input(self):
		if not self._ready and self.app.screen is self:
			self._redraw()
			if self.pre_action():
				self._ready = True
			else:
				self._finish()
	def pre_action(self):
		return True
	def nodelay(self):
		return False
	def accepts_raw_keys(self):
		return False
	def control_for_action(self, key, command, *args):
		if self.accepts_raw_keys():
			return key
		return getattr(self, command)(*args)
	def action_game(self, key, command, *args):
		if self._ready:
			self._dispatch(self.control_for_action(key, command, *args))
	def on_key(self, event):
		event.stop()
		event.prevent_default()
		if event.key == 'escape':
			key = ESCAPE
		elif event.character:
			key = event.character
		else:
			key = '\x00'
		self._dispatch(key if self.accepts_raw_keys() else None)
	def _dispatch(self, control):
		if not self._ready:
			return
		self._ready = False
		new_screen = control if isinstance(control, Screen) else None
		if new_screen:
			control = None
		result = self.action(control)
		if new_screen:
			if not result:
				self.dismiss()
			self.app.push_screen(new_screen)
		elif not result:
			self._finish()
		elif self.is_mounted:
			self._prepare_input()
	def _finish(self):
		if isinstance(self, MainGame):
			self.app.exit()
		else:
			self.dismiss()
	def action(self, control):
		raise NotImplementedError()

class GameScreen(GameScreenMixin, Screen):
	pass

class ModalGameScreen(GameScreenMixin, ModalScreen):
	TRANSPARENT = True
	SCREEN_CLASSES = 'game-screen modal-game-screen'

class _TextualCursor(object):
	def __init__(self, ui):
		self.ui = ui
	def move(self, x, y):
		self.ui._cursor = Point(x, y)

class _TextualUI(object):
	def __init__(self, app, widget):
		self.app = app
		self.widget = widget
		self._cursor = None
		self.resize()
	def resize(self):
		width = max(80, self.widget.size.width)
		height = max(25, self.widget.size.height)
		self.screen = Matrix((width, height), ' ')
		self._colors = {}
	@contextmanager
	def redraw(self, clean=False):
		if clean:
			self.screen.clear(' ')
			self._colors.clear()
		yield self
		self.refresh()
	def print_char(self, x, y, sprite, color=None):
		if self.screen.valid((x, y)):
			self.screen.set_cell((x, y), sprite)
			self._colors[(x, y)] = color
	def print_line(self, y, x, line, color=None):
		for offset, char in enumerate(line):
			self.print_char(x + offset, y, char, color)
	def cursor(self, value=None):
		if value is True:
			self._cursor = Point(0, 0)
		elif value is False:
			self._cursor = None
		elif value is None:
			return _TextualCursor(self)
		return self._cursor
	def refresh(self):
		text = Text(no_wrap=True, overflow='crop')
		for y in range(self.screen.height):
			for x in range(self.screen.width):
				char = self.screen.cell((x, y))
				style = self._colors.get((x, y))
				if self._cursor == Point(x, y):
					style = (style + ' reverse').strip() if style else 'reverse'
				if style:
					style = style.replace('bold_', 'bold ')
				text.append(char, style=style or None)
			if y + 1 < self.screen.height:
				text.append('\n')
		self.widget.update(text)

class TextualApp(App):
	CSS = 'Screen { overflow: hidden; } #app-root { width: 100%; height: 100%; } .game-screen > Static { width: 100%; height: 100%; } .modal-game-screen { align: left top; background: transparent; } .modal-game-screen > Static { background: transparent; }'
	def __init__(self, main_screen):
		super(TextualApp, self).__init__()
		self.main_screen = main_screen
	def compose(self):
		yield Static('', id='app-root', markup=False, expand=True)
	def check_action(self, action, parameters):
		if action == 'quit':
			return False
		return super(TextualApp, self).check_action(action, parameters)
	def on_mount(self):
		self.push_screen(self.main_screen)
		self.set_interval(0.1, self._tick)
	def _tick(self):
		screen = self.screen
		if isinstance(screen, GameScreenMixin) and screen._ready and screen.nodelay():
			screen._dispatch(None)

DIRECTION = {
		'h' : Direction.LEFT,
		'j' : Direction.DOWN,
		'k' : Direction.UP,
		'l' : Direction.RIGHT,
		'y' : Direction.UP_LEFT,
		'u' : Direction.UP_RIGHT,
		'b' : Direction.DOWN_LEFT,
		'n' : Direction.DOWN_RIGHT,
		}

Sprite = namedtuple('Sprite', 'sprite color')

class Indicator(object):
	""" Status indicator.
	Displays updatable value with optional label at specified location
	and takes fixed width.
	"""
	def __init__(self, width, value_getter):
		""" Value getter should take a screen as parameter
		and return string value of specified width or less.
		Result string will be padded automatically.
		"""
		self.width = width
		self.value_getter = value_getter
	def draw(self, ui, pos, mode):
		value = self.value_getter(mode)
		if value is not None:
			ui.print_line(pos.y, pos.x, value.ljust(self.width))

class CaptionedIndicator(Indicator):
	""" Displays static caption with dynamic value
	if form "caption: value"
	"""
	def __init__(self, caption, value_width, value_getter, sep=": "):
		""" Full width is calculated from caption length and given value width.
		Value getter should return only value.
		If returned value is None, hides indicator completely.
		"""
		super(CaptionedIndicator, self).__init__(len(caption) + len(sep) + value_width, self.get_value)
		self.caption = caption
		self.sep = sep
		self.actual_value_getter = value_getter
	def get_value(self, mode):
		value = self.actual_value_getter(mode)
		return '{0}{1}{2}'.format(self.caption, self.sep, str(value)) if value is not None else ''

class MainGame(GameScreen):
	""" Main game mode: map, status line/panel, messages.
	"""
	BINDINGS = [
		game_binding('S', 'exit_game', 'Save and quit.'),
		game_binding('o', 'start_autoexplore', 'Autoexplore.'),
	] + [game_binding(key, 'move_in_direction', 'Move around.' if key == 'h' else '', 'hjklyubn' if key == 'h' else None, key) for key in DIRECTION] + [
		game_binding('.', 'wait', 'Wait in-place / go to selected aim.'),
		game_binding('g', 'grab_item', 'Grab item.'),
		game_binding('?', 'help', 'Show this help.'),
		game_binding('Q', 'suicide', 'Suicide (quit without saving).'),
		game_binding('x', 'examine', 'Examine surroundings (cursor mode).'),
		game_binding('>', 'descend', 'Descend/go down.'),
		game_binding('<', 'ascend', 'Ascend/go up.'),
		game_binding('~', 'god_mode', 'God mode options.'),
		game_binding('i', 'show_inventory', 'Show inventory.'),
		game_binding('d', 'drop_item', 'Drop item.'),
		game_binding('e', 'consume', 'Consume item.'),
		game_binding('w', 'wield', 'Wield item.'),
		game_binding('U', 'unwield', 'Unwield item.'),
		game_binding('W', 'wear', 'Wear item.'),
		game_binding('T', 'take_off', 'Take item off.'),
		game_binding('E', 'show_equipment', 'Show equipment.'),
		game_binding('q', 'show_questlog', 'List current quests.'),
		game_binding('C', 'chat', 'Chat with NPC.'),
		game_binding('M', 'show_map', 'Show map.'),
		game_binding('O', 'open_close_doors', 'Open/close nearby doors.'),
	]
	INDICATORS = [] # See .draw_status()

	def __init__(self, game):
		super(MainGame, self).__init__()
		self.game = game
		self.messages = []
		self.aim = None

	# Overridden behavior.

	def nodelay(self):
		return self.game.in_automovement()
	def accepts_raw_keys(self):
		player = self.game.scene.get_player()
		return bool(self.messages or not (player and player.is_alive()) or self.nodelay())
	def pre_action(self):
		if not self.game.scene.get_player():
			return False
		self.game.perform_automovement()
		return True
	def action(self, control):
		if isinstance(control, str):
			if self.messages:
				return True
			player = self.game.scene.get_player()
			if not (player and player.is_alive()):
				return False
			self.game.stop_automovement()
			return True
		self.game.process_others()
		return not control

	# Options for customizations.

	def get_map_shift(self): # pragma: no cover
		""" Shift of the topleft point of the map viewport
		from the topleft point of the screen.
		By default map display starts at the (0;0).
		Map viewport size will always be taken from get_viewrect().size
		"""
		return Point(0, 0)
	def get_message_line_rect(self): # pragma: no cover
		""" Rect: shift of the topleft point of the message line
		from the topleft point of the screen,
		and width of the line (height is ignored).
		By default starts at the (0;0) and width is 80.
		"""
		return Rect(Point(0, 0), Size(80, 1))
	def get_viewport(self): # pragma: no cover
		""" Should return Size of a map view port. """
		raise NotImplementedError()
	def get_viewrect(self): # pragma: no cover
		""" Should return Rect (in world coordinates)
		that defines what part of the current map is to be displayed
		in the main viewport.
		See Scene.iter_cells()
		"""
		raise NotImplementedError()
	def get_sprite(self, pos, cell_info=None):
		""" Returns topmost Sprite object to display at the specified world pos.
		Additional cell info may be passed (see Scene.get_cell_info()).
		"""
		return self.game.get_sprite(pos, cell_info=cell_info)
	
	# Displaying.

	def redraw(self, ui):
		""" Redraws all parts of UI: map, message line, status line/panel.
		Also displays cursor if aim mode is enabled.
		"""
		ui.cursor(bool(self.aim))
		self.draw_map(ui)
		self.print_messages(ui, self.get_message_line_rect().topleft, line_width=self.get_message_line_rect().width)
		self.draw_status(ui)
		if self.aim:
			cursor = self.aim + self.get_map_shift() - self.get_viewrect().topleft
			ui.cursor().move(cursor.x, cursor.y)
	def draw_map(self, ui):
		""" Redraws map according to get_viewrect() and get_sprite().
		"""
		view_rect = self.get_viewrect()
		Log.debug('View rect: {0}'.format(view_rect))
		for world_pos, cell_info in self.game.scene.iter_cells(view_rect):
			sprite = self.get_sprite(world_pos, cell_info)
			if sprite is None:
				continue
			viewport_pos = world_pos - view_rect.topleft
			screen_pos = viewport_pos + self.get_map_shift()
			#Log.debug('World: {0}, view: {1}, screen: {2}'.format(world_pos, viewport_pos, screen_pos))
			try:
				ui.print_char(screen_pos.x, screen_pos.y, sprite.sprite, sprite.color)
			except: # pragma: no cover
				raise RuntimeError('Failed to draw sprite @{0} (screen {1}): {2} ({3})'.format(world_pos, screen_pos, sprite, cell_info))
	def print_messages(self, ui, pos, line_width=80):
		""" Processes unprocessed events and prints
		currently collected messages on line at specified pos
		with specified max. width.
		Clears line if there are no current messages.
		"""
		for result in self.game.process_events(bind_self=self): # pragma: no cover -- TODO
			if not result:
				continue
			self.messages.append(result)

		if not self.messages:
			ui.print_line(pos.y, pos.x, " " * line_width)
			return
		to_remove, message_line = text.wrap_lines(self.messages, width=line_width, ellipsis="[...]", rjust_ellipsis=True)
		if not to_remove:
			del self.messages[:]
		elif to_remove > 0:
			self.messages = self.messages[to_remove:]
		else:
			self.messages[0] = self.messages[0][-to_remove:]
		ui.print_line(pos.y, pos.x, message_line.ljust(line_width))
	def draw_status(self, ui):
		""" Draws status line/panel with indicators defined in .INDICATORS,
		which should be a list of tuples (pos, Indicator).
		Pos should be either a point or an integer (line number) - in the
		latter case it will draw on the same line as previous indicator,
		but fit right next to it, considering its width.
		See Indicator for details.
		"""
		prev_pos, prev_width = Point(0, -1), 0
		for pos, indicator in self.INDICATORS:
			if isinstance(pos, int):
				if pos == prev_pos.y:
					pos = Point(prev_pos.x + prev_width + 1, prev_pos.y)
				else:
					pos = Point(0, pos)
			else:
				pos = Point(pos)
			indicator.draw(ui, pos, self)
			prev_pos, prev_width = pos, indicator.width

	# Actual controls.

	def exit_game(self):
		""" Save and quit. """
		Log.debug('Exiting the game.')
		return True
	def start_autoexplore(self):
		""" Autoexplore. """
		self.game.automove()
	def move_in_direction(self, key):
		return self.move_player(DIRECTION[key])
	def move_player(self, direction):
		""" Move around. """
		Log.debug('Moving.')
		if self.aim:
			new_pos = self.aim + direction
			if self.game.scene.valid(new_pos) and self.get_viewrect().contains(new_pos, with_border=True):
				self.aim = new_pos
		else:
			self.game.move_actor(self.game.scene.get_player(), direction)
	def wait(self):
		""" Wait in-place / go to selected aim. """
		if self.aim:
			self.game.automove(self.aim)
			self.aim = None
		else:
			self.game.wait(self.game.scene.get_player())
	def grab_item(self):
		""" Grab item. """
		self.game.grab_item_here(self.game.scene.get_player())
	def help(self):
		""" Show this help. """
		return HelpScreen()
	def suicide(self):
		""" Suicide (quit without saving). """
		Log.debug('Suicide.')
		self.game.suicide(self.game.scene.get_player())
	def examine(self):
		""" Examine surroundings (cursor mode). """
		if self.aim:
			self.aim = None
		else:
			self.aim = self.game.scene.get_global_pos(self.game.scene.get_player())
	def descend(self):
		""" Descend/go down. """
		if not self.aim:
			self.game.descend(self.game.scene.get_player())
	def ascend(self):
		""" Ascend/go up. """
		if not self.aim:
			self.game.ascend(self.game.scene.get_player())
	def god_mode(self):
		""" God mode options. """
		return GodModeMenu(self.game)
	def show_inventory(self):
		""" Show inventory. """
		return Inventory(self.game.scene.get_player())
	def drop_item(self):
		""" Drop item. """
		if not self.game.scene.get_player().inventory:
			self.game.fire_event(Events.InventoryIsEmpty())
			return
		return Inventory(
				self.game.scene.get_player(),
				caption = "Select item to drop:",
				on_select = self.game.drop_item
			)
	def consume(self):
		""" Consume item. """
		if not self.game.scene.get_player().inventory:
			self.game.fire_event(Events.InventoryIsEmpty())
			return
		return Inventory(
				self.game.scene.get_player(),
				caption = "Select item to consume:",
				on_select = self.game.consume_item,
				)
	def wield(self):
		""" Wield item. """
		if not self.game.scene.get_player().inventory:
			self.game.fire_event(Events.InventoryIsEmpty())
			return
		return Inventory(
				self.game.scene.get_player(),
				caption = "Select item to wield:",
				on_select = self.game.wield_item,
				)
	def unwield(self):
		""" Unwield item. """
		self.game.unwield_item(self.game.scene.get_player())
	def wear(self):
		""" Wear item. """
		if not self.game.scene.get_player().inventory:
			self.game.fire_event(Events.InventoryIsEmpty())
			return
		return Inventory(
				self.game.scene.get_player(),
				caption = "Select item to wear:",
				on_select = self.game.wear_item,
				)
	def take_off(self):
		""" Take item off. """
		self.game.take_off_item(self.game.scene.get_player())
	def show_equipment(self):
		""" Show equipment. """
		return Equipment(self.game, self.game.scene.get_player())
	def show_questlog(self):
		""" List current quests. """
		return QuestLog(self.game.scene, list(self.game.scene.iter_active_quests()))
	def chat(self):
		""" Chat with NPC. """
		npcs = self.game.get_respondents(self.game.scene.get_player())
		if not npcs:
			return None
		def _chat_with_npc(npc):
			prompt, on_yes, on_no = self.game.chat(self.game.scene.get_player(), npc)
			if prompt:
				return TradeDialogScreen('"{0}" (y/n)'.format(prompt),
							on_yes=on_yes, on_no=on_no)
		if len(npcs) > 1:
			return DirectionDialogScreen(on_direction=_chat_with_npc)
		return _chat_with_npc(npcs[0])
	def show_map(self):
		""" Show map. """
		return MapScreen(self.game.scene, self.get_viewport())
	def open_close_doors(self):
		""" Open/close nearby doors. """
		self.game.toggle_nearby_doors(self.game.scene.get_player())

class MapScreen(GameScreen):
	""" Map of the surrounding area (if Scene allows). """
	def accepts_raw_keys(self):
		return True
	def __init__(self, scene, size):
		super(MapScreen, self).__init__()
		self.scene = scene
		self.viewport_size = size
	def redraw(self, ui):
		area_map = self.scene.make_map(self.viewport_size)
		if not area_map:
			ui.print_line(0, 0, 'No map for current location.')
			ui.print_line(1, 0, '[Press Any Key...]')
			return
		for pos in area_map:
			sprite = area_map.cell(pos)
			if not sprite:
				continue
			ui.print_char(pos.x, pos.y, sprite.sprite, sprite.color)
		ui.print_line(area_map.height, 0, '[Press Any Key...]')
	def action(self, control):
		return False

class HelpScreen(GameScreen):
	""" Main help screen with controls cheatsheet. """
	def accepts_raw_keys(self):
		return True
	def redraw(self, ui):
		bindings = [binding for binding in MainGame.BINDINGS if binding.description]
		bindings.sort(key=lambda binding: (0 if binding.key_display else 1, binding.key))
		for row, binding in enumerate(bindings):
			ui.print_line(row, 0, '{0} - {1}'.format(binding.key_display or binding.key, binding.description))
		ui.print_line(len(bindings), 0, '[Press Any Key...]')
	def action(self, control):
		return False

class GodModeMenu(GameScreen):
	""" God mode options. """
	BINDINGS = [game_binding('v', 'vision', 'See all.'), game_binding('c', 'noclip', 'Walk through walls.')]
	def __init__(self, game):
		super(GodModeMenu, self).__init__()
		self.game = game
		self.getters = {
			'v': lambda: self.game.god.vision,
			'c': lambda: self.game.god.noclip,
			}
	def redraw(self, ui):
		ui.print_line(0, 0, 'Select God option:')
		for row, binding in enumerate(sorted(self.BINDINGS, key=lambda binding: binding.key)):
			ui.print_line(1 + row, 0, '{0} - [{1}] - {2}'.format(
				binding.key, 'X' if self.getters[binding.key]() else ' ',
				binding.description
				))
	def action(self, control):
		return False
	def vision(self):
		""" See all. """
		self.game.god.toggle_vision()
		self.game.fire_event(Events.GodModeSwitched('vision', self.game.god.vision))
	def noclip(self):
		""" Walk through walls. """
		self.game.god.toggle_noclip()
		self.game.fire_event(Events.GodModeSwitched('noclip', self.game.god.noclip))

class Inventory(GameScreen):
	""" Inventory menu.
	Supports prompting message.
	"""
	TRANSPARENT = False
	BINDINGS = [game_binding(key, 'select', '', None, key) for key in string.ascii_lowercase] + [game_binding('escape', 'close')]
	def __init__(self, actor, caption=None, on_select=None):
		""" Shows actor's inventory with optional prompt
		and callable action upon selecting an item.
		By default pressing any key will close the inventory view.
		Selector should accept params: (actor, item).
		"""
		super(Inventory, self).__init__()
		self.actor = actor
		self.inventory = actor.inventory
		self.prompt = caption or "Inventory:"
		self.on_select = on_select
	def redraw(self, ui):
		if self.prompt:
			ui.print_line(0, 0, self.prompt)
		if not self.inventory:
			ui.print_line(1, 0, '(Empty)')
			return
		accumulated = []
		for shortcut, item in zip(string.ascii_lowercase, self.inventory):
			for other in accumulated:
				if other[1].name == item.name:
					other[2] += 1
					break
			else:
				accumulated.append([shortcut, item, 1])
		for index, (shortcut, item, amount) in enumerate(accumulated):
			column = index // 20
			index = index % 20
			ui.print_line(index + 1, column * 40 + 0, '[{0}] '.format(shortcut))
			ui.print_line(index + 1, column * 40 + 4, item.sprite.sprite, item.sprite.color)
			if amount > 1:
				ui.print_line(index + 1, column * 40 + 6, '- {0} (x{1})'.format(item.name, amount))
			else:
				ui.print_line(index + 1, column * 40 + 6, '- {0}'.format(item.name))
	def action(self, done):
		return not done
	def select(self, param):
		""" Select item and close inventory. """
		if not self.on_select:
			return True
		index = ord(param) - ord('a')
		if index >= len(self.inventory):
			self.prompt = "No such item ({0})".format(param)
			return None
		if not self.on_select(self.actor, self.inventory[index]):
			return False
		return True
	def close(self):
		""" Close by Escape. """
		return True

class Equipment(GameScreen):
	""" Equipment menu.
	"""
	BINDINGS = [game_binding('a', 'wield'), game_binding('b', 'wear'), game_binding('escape', 'close')]
	def __init__(self, game, actor):
		super(Equipment, self).__init__()
		self.game = game
		self.actor = actor
		self.done = False
	def redraw(self, ui):
		wielding = self.actor.wielding
		if wielding:
			wielding = wielding.name
		wearing = self.actor.wearing
		if wearing:
			wearing = wearing.name
		ui.print_line(0, 0, 'wielding [a] - {0}'.format(wielding))
		ui.print_line(1, 0, 'wearing  [b] - {0}'.format(wearing))
	def action(self, done):
		return not (done or self.done)
	def wield(self):
		""" Wield or unwield item. """
		if self.actor.wielding:
			self.game.unwield_item(self.actor)
			return True
		self.done = True
		return Inventory(
				self.actor,
				caption = "Select item to wield:",
				on_select = self.game.wield_item,
				)
	def wear(self):
		""" Wear or take off item. """
		if self.actor.wearing:
			self.game.take_off_item(self.actor)
			return True
		self.done = True
		return Inventory(
				self.actor,
				caption = "Select item to wear:",
				on_select = self.game.wear_item,
				)
	def close(self):
		""" Close by Escape. """
		return True

class DirectionDialogScreen(ModalGameScreen):
	""" User prompt to pick direction in case where there are
	multiple options for some action.
	"""
	TRANSPARENT = True
	BINDINGS = [game_binding(key, 'choose_direction_key', '', None, key) for key in DIRECTION]
	def __init__(self, on_direction=None):
		super(DirectionDialogScreen, self).__init__()
		self.on_direction = on_direction
	def redraw(self, ui):
		ui.print_line(24, 0, " " * 80)
		ui.print_line(24, 0, "Too crowded. Chat in which direction?")
	def choose_direction_key(self, key):
		return self.choose_direction(DIRECTION[key])
	def choose_direction(self, direction):
		return self.on_direction(direction) if self.on_direction else False
	def action(self, control):
		return False

class TradeDialogScreen(ModalGameScreen):
	TRANSPARENT = True
	BINDINGS = [game_binding(key, 'accept') for key in 'yY']
	def __init__(self, question, on_yes=None, on_no=None):
		super(TradeDialogScreen, self).__init__()
		self.question = question
		self.on_yes = on_yes
		self.on_no = on_no
	def redraw(self, ui):
		ui.print_line(24, 0, " " * 80)
		ui.print_line(24, 0, self.question)
	def accept(self):
		return True
	def action(self, control):
		if control:
			if self.on_yes:
				self.on_yes()
		else:
			if self.on_no:
				self.on_no()

class QuestLog(GameScreen):
	TRANSPARENT = False
	BINDINGS = [game_binding('escape', 'close')]
	def __init__(self, scene, quests):
		super(QuestLog, self).__init__()
		self.scene = scene
		self.quests = quests
	def redraw(self, ui):
		if not self.quests:
			ui.print_line(0, 0, "No current quests.")
		else:
			ui.print_line(0, 0, "Current quests:")
		for index, (npc, quest) in enumerate(self.quests):
			ui.print_line(index + 1, 0, npc.name)
			ui.print_line(index + 1, len(npc.name) + 1, npc.sprite.sprite, npc.sprite.color)
			ui.print_line(index + 1, len(npc.name) + 3, "{0}: {1}".format(
				self.scene.get_str_location(npc), quest.summary(),
				))
	def action(self, done):
		return not done
	def close(self):
		""" Close by Escape. """
		return True
