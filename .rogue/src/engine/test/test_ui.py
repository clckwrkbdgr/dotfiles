from clckwrkbdgr import unittest
import asyncio
import contextlib
from types import SimpleNamespace
from unittest.mock import Mock
from clckwrkbdgr.math.grid import Matrix
from clckwrkbdgr.math import Point, Size, Rect, Direction
from .. import ui
from .. import Game, Events
from textual.actions import parse
from textual.binding import Binding
from textual.screen import Screen
from clckwrkbdgr.pcg import RNG
from ..mock import *

class MockUI:
	def __init__(self):
		self.screen = Matrix((30, 7), ' ')
		self._cursor = None
		self._keys = []
		self.nodelay_calls = []
	@contextlib.contextmanager
	def redraw(self, clean=False):
		if clean:
			self.screen.clear(' ')
		yield self
	def print_char(self, x, y, sprite, color):
		self.screen.set_cell((x, y), sprite)
	def print_line(self, y, x, line, color=None):
		for i, c in enumerate(line):
			p = Point(x + i, y)
			if self.screen.valid(p):
				self.screen.set_cell(p, c)
	def cursor(self, value=None):
		if value is True:
			self._cursor = Point(0, 0)
		elif value is False:
			self._cursor = None
		else:
			return self
	def move(self, x, y):
		self._cursor = Point(x, y)
	def get_keypress(self, nodelay=False, timeout=None):
		self.nodelay_calls.append(nodelay)
		value = self._keys.pop(0)
		return value
	# Internal.
	def key(self, key_chars):
		for key_char in key_chars:
			self._keys.append(key_char)

class MockMainGame(ui.MainGame):
	INDICATORS = [
			(0, ui.CaptionedIndicator('pos', 6, lambda _:_.game.scene.get_player().pos)),
			(0, ui.CaptionedIndicator('aim', 6, lambda _:_.aim)),
			((9, 1), ui.Indicator(10, lambda _:'monsters: {0}'.format(len(_.game.scene.monsters)))),
			]
	def get_map_shift(self):
		return Point(0, 1)
	def get_message_line_rect(self):
		return Rect(Point(0, 6), Size(27, 1))
	def get_viewrect(self):
		return Rect(
				self.game.scene.get_player().pos - Point(2, 2),
				Size(5, 5),
				)
	def get_viewport(self):
		return Size(3, 3)

class ScreenStackTestHelper:
	def __init__(self, ui):
		self.ui = ui
		self.screens = []
	def redraw(self):
		visible = []
		for screen in reversed(self.screens):
			visible.append(screen)
			if not screen.TRANSPARENT:
				break
		for screen in reversed(visible):
			with self.ui.redraw(clean=not screen.TRANSPARENT):
				screen.redraw(self.ui)
	def action(self):
		screen = self.screens[-1]
		if not screen.pre_action():
			self.screens.pop()
			return False
		key = self.ui.get_keypress(nodelay=screen.nodelay())
		if key is None:
			control = None
		else:
			if key == ui.ESCAPE:
				binding_key = 'escape'
			elif key == ' ':
				binding_key = 'space'
			elif key == ',':
				binding_key = 'comma'
			else:
				binding_key = next(Binding.make_bindings([Binding(key, 'unused')])).key
			bindings = screen._bindings.key_to_bindings.get(binding_key, ())
			binding = next((binding for binding in bindings if binding.priority), None)
			if binding:
				_, action, params = parse(binding.action)
				assert action == 'game'
				control = screen.control_for_action(*params)
			else:
				control = key if screen.accepts_raw_keys() else None
		new_screen = control if isinstance(control, Screen) else None
		if new_screen:
			control = None
		result = screen.action(control)
		if not result:
			self.screens.pop()
		if new_screen:
			self.screens.append(new_screen)
		return result

class MainGameTestCase(unittest.TestCase):
	def setUp(self):
		self.maxDiff = None
		self.game = NanoDungeon(RNG(0))
		self.game.generate(None)
		self.mode = MockMainGame(self.game)
		self.mock_ui = MockUI()
		self.loop = ScreenStackTestHelper(self.mock_ui)
		self.loop.screens.append(self.mode)
	def tearDown(self):
		self.assertFalse(self.mock_ui._keys, msg="Not all keys were used up.")

class TestScreenStackHelper(MainGameTestCase):
	def should_remove_screen_without_consuming_input_when_pre_action_fails(self):
		self.game.scene.monsters.remove(self.game.scene.get_player())
		self.assertFalse(self.loop.action())
		self.assertEqual(self.loop.screens, [])
	def should_dispatch_a_tick_and_ignore_unbound_comma(self):
		self.game.process_others = Mock(wraps=self.game.process_others)
		self.mock_ui._keys.append(None)
		self.mock_ui.key(',')
		self.assertTrue(self.loop.action())
		self.assertTrue(self.loop.action())
		self.assertEqual(self.game.process_others.call_count, 2)
		self.assertEqual(self.loop.screens, [self.mode])

class TestTextualScreens(unittest.TestCase):
	def should_push_and_dismiss_screens_with_textual_stack(self):
		game = NanoDungeon(RNG(0))
		game.generate(None)
		main_screen = MockMainGame(game)
		app = ui.TextualApp(main_screen)
		async def exercise():
			async with app.run_test(size=(80, 25)) as pilot:
				await pilot.pause()
				self.assertIs(app.screen, main_screen)
				await pilot.press('i')
				await pilot.pause()
				self.assertIsInstance(app.screen, ui.Inventory)
				await pilot.press('escape')
				await pilot.pause()
				self.assertIs(app.screen, main_screen)
				modal = ui.TradeDialogScreen('question')
				await app.push_screen(modal)
				await pilot.pause()
				self.assertIs(app.screen, modal)
				self.assertEqual(app.screen.styles.background.a, 0)
				await pilot.press('n')
				await pilot.pause()
				self.assertIs(app.screen, main_screen)
		asyncio.run(exercise())
	def should_dismiss_a_screen_when_its_pre_action_fails(self):
		class FinishedScreen(ui.GameScreen):
			def redraw(self, screen):
				pass
			def pre_action(self):
				return False
		game = NanoDungeon(RNG(0))
		game.generate(None)
		main = MockMainGame(game)
		app = ui.TextualApp(main)
		async def exercise():
			async with app.run_test(size=(80, 25)) as pilot:
				await pilot.pause()
				await app.push_screen(FinishedScreen())
				await pilot.pause()
				self.assertIs(app.screen, main)
		asyncio.run(exercise())
	def should_handle_escape_as_raw_input_and_exit_on_save(self):
		game = NanoDungeon(RNG(0))
		game.generate(None)
		main = MockMainGame(game)
		app = ui.TextualApp(main)
		async def exercise():
			async with app.run_test(size=(80, 25)) as pilot:
				await pilot.pause()
				await pilot.press('question_mark')
				self.assertIsInstance(app.screen, ui.HelpScreen)
				await pilot.press('escape')
				self.assertIs(app.screen, main)
				await pilot.press('S')
				self.assertTrue(app._exit)
		asyncio.run(exercise())
	def should_ignore_dispatch_when_not_ready_and_require_an_action(self):
		screen = ui.GameScreen()
		screen._dispatch('ignored')
		self.assertFalse(screen._ready)
		with self.assertRaises(NotImplementedError):
			screen.action(None)
	def should_disable_textual_quit_but_allow_other_app_actions(self):
		app = ui.TextualApp(ui.GameScreen())
		self.assertFalse(app.check_action('quit', ()))
		self.assertTrue(app.check_action('focus_next', ()))
	def should_render_examine_cursor_and_resize(self):
		game = NanoDungeon(RNG(0))
		game.generate(None)
		main = MockMainGame(game)
		app = ui.TextualApp(main)
		async def exercise():
			async with app.run_test(size=(80, 25)) as pilot:
				await pilot.pause()
				self.assertEqual(main.ui.screen.size, Size(80, 25))
				await pilot.press('x')
				self.assertEqual(main.ui._cursor, Point(2, 3))
				await pilot.press('l')
				self.assertEqual(main.ui._cursor, Point(3, 3))
				await pilot.resize_terminal(130, 100)
				self.assertEqual(main.ui.screen.size, Size(130, 100))
				self.assertEqual(main.ui._cursor, Point(3, 3))
				await pilot.resize_terminal(80, 25)
				self.assertEqual(main.ui.screen.size, Size(80, 25))
				await pilot.press('x')
				self.assertIsNone(main.ui._cursor)
		asyncio.run(exercise())
	def should_run_nodelay_actions_from_textual_timer(self):
		class AutoTickScreen(ui.GameScreen):
			def __init__(self):
				super(AutoTickScreen, self).__init__()
				self.controls = []
			def redraw(self, screen):
				pass
			def nodelay(self):
				return True
			def action(self, control):
				self.controls.append(control)
				return False
		screen = AutoTickScreen()
		app = ui.TextualApp(screen)
		async def exercise():
			async with app.run_test(size=(80, 25)) as pilot:
				await pilot.pause(0.2)
		asyncio.run(exercise())
		self.assertEqual(screen.controls, [None])
	def should_dispatch_native_bindings_and_preserve_turn_order(self):
		class RecordingMain(MockMainGame):
			def __init__(self, game):
				super(RecordingMain, self).__init__(game)
				self.calls = []
			def pre_action(self):
				self.calls.append('pre')
				return True
			def action(self, control):
				self.calls.append(('action', control))
				return True
			def move_player(self, direction):
				self.calls.append(('move', direction))
			def wait(self):
				self.calls.append('wait')
			def ascend(self):
				self.calls.append('ascend')
			def descend(self):
				self.calls.append('descend')
			def suicide(self):
				self.calls.append('suicide')
		async def exercise(size):
			game = NanoDungeon(RNG(0))
			game.generate(None)
			screen = RecordingMain(game)
			app = ui.TextualApp(screen)
			app._tick = lambda: None
			async with app.run_test(size=size) as pilot:
				await pilot.pause()
				self.assertEqual(screen.calls, ['pre'])
				screen.calls.clear()
				await pilot.press('l', 'full_stop', 'less_than_sign', 'greater_than_sign', 'Q', 'z')
				self.assertEqual(screen.calls, [
					('move', Direction.RIGHT), ('action', None), 'pre',
					'wait', ('action', None), 'pre',
					'ascend', ('action', None), 'pre',
					'descend', ('action', None), 'pre',
					'suicide', ('action', None), 'pre',
					('action', None), 'pre',
				])
				screen.calls.clear()
				screen.messages.append('pending message')
				await pilot.press('Q')
				self.assertEqual(screen.calls, [('action', 'Q'), 'pre'])
				screen.calls.clear()
				game.automovement = True
				await pilot.press('full_stop')
				self.assertEqual(screen.calls, [('action', '.'), 'pre'])
				game.automovement = None
				await pilot.press('question_mark')
				self.assertIsInstance(app.screen, ui.HelpScreen, msg=repr((screen.calls, screen.messages)))
				await pilot.press('ctrl+q')
				self.assertIs(app.screen, screen)
		for size in [(80, 25), (130, 100)]:
			asyncio.run(exercise(size))
	def should_handle_native_modal_bindings_and_screen_replacements(self):
		game = NanoDungeon(RNG(0))
		game.generate(None)
		main = MockMainGame(game)
		app = ui.TextualApp(main)
		calls = []
		async def exercise():
			async with app.run_test(size=(80, 25)) as pilot:
				await pilot.pause()
				await pilot.press('i', 'A')
				self.assertIsInstance(app.screen, ui.Inventory)
				await pilot.press('a')
				self.assertIs(app.screen, main)
				await pilot.press('E', 'a')
				self.assertIsInstance(app.screen, ui.Inventory)
				await pilot.press('escape')
				self.assertIs(app.screen, main)
				for key in ('y', 'Y', 'n'):
					modal = ui.TradeDialogScreen('question', on_yes=lambda: calls.append('yes'), on_no=lambda: calls.append('no'))
					await app.push_screen(modal)
					await pilot.press(key)
					self.assertIs(app.screen, main)
				dialog = ui.DirectionDialogScreen(on_direction=lambda direction: ui.TradeDialogScreen('question', on_yes=lambda: calls.append(direction)))
				await app.push_screen(dialog)
				await pilot.press('n')
				self.assertIsInstance(app.screen, ui.TradeDialogScreen)
				await pilot.press('Y')
				self.assertIs(app.screen, main)
				await pilot.press('q', 'a')
				self.assertIsInstance(app.screen, ui.QuestLog)
				await pilot.press('escape')
				self.assertIs(app.screen, main)
		asyncio.run(exercise())
		self.assertEqual(calls, ['yes', 'yes', 'no', Direction.DOWN_RIGHT])
	def should_interrupt_real_automovement_with_a_bound_key(self):
		game = NanoDungeon(RNG(0))
		game.generate(None)
		main = MockMainGame(game)
		app = ui.TextualApp(main)
		app._tick = lambda: None
		async def exercise():
			async with app.run_test(size=(80, 25)) as pilot:
				await pilot.pause()
				game.automove()
				self.assertTrue(game.in_automovement())
				await pilot.press('i')
				self.assertIs(app.screen, main)
				self.assertFalse(game.in_automovement())
		asyncio.run(exercise())

class TestTextualUI(unittest.TestCase):
	def should_render_cursor_with_and_without_color_and_clear_it(self):
		widget = Mock(size=SimpleNamespace(width=80, height=25))
		display = ui._TextualUI(None, widget)
		with display.redraw(clean=True):
			display.print_char(0, 0, '@', 'bold_white')
			display.print_char(1, 0, '.')
			display.cursor(True)
		rendered = widget.update.call_args.args[0]
		self.assertEqual(rendered.plain.splitlines()[0][:2], '@.')
		self.assertEqual([(span.start, span.end, span.style) for span in rendered.spans], [(0, 1, 'bold white reverse')])
		display.cursor().move(1, 0)
		display.refresh()
		rendered = widget.update.call_args.args[0]
		self.assertEqual([(span.start, span.end, span.style) for span in rendered.spans], [(0, 1, 'bold white'), (1, 2, 'reverse')])
		display.cursor(False)
		display.refresh()
		rendered = widget.update.call_args.args[0]
		self.assertEqual([(span.start, span.end, span.style) for span in rendered.spans], [(0, 1, 'bold white')])

class TestMainGameDisplay(MainGameTestCase):
	def should_get_visible_sprites(self):
		mode, mock_ui = self.mode, self.mock_ui
		mode.game.update_vision()
		self.assertEqual(mode.get_sprite(Point(0, 5)), ui.Sprite('#', None))
		self.assertEqual(mode.get_sprite(Point(1, 5)), ui.Sprite('@', 'bold_white'))
		mode.game.scene.get_player().pos = Point(1, 1)
		mode.game.update_vision()
		self.assertEqual(mode.get_sprite(Point(3, 2)), ui.Sprite('&', None))
		self.assertEqual(mode.get_sprite(Point(1, 2)), ui.Sprite('?', None))
	def should_get_remembered_sprites(self):
		mode, mock_ui = self.mode, self.mock_ui
		mode.game.scene.get_player().pos = Point(1, 1)
		mode.game.update_vision()
		mode.game.scene.get_player().pos = Point(7, 7)
		mode.game.update_vision()
		self.assertEqual(mode.get_sprite(Point(3, 2)), ui.Sprite('&', None))
		self.assertEqual(mode.get_sprite(Point(1, 2)), ui.Sprite(' ', None))
		self.assertEqual(mode.get_sprite(Point(0, 0)), ui.Sprite('#', None))
		self.assertEqual(mode.get_sprite(Point(3, 0)), ui.Sprite('#', None))
	def should_draw_map(self):
		mode, mock_ui = self.mode, self.mock_ui

		# To display some void south of the wall:
		mode.game.scene.get_player().pos = Point(4, 8)
		mode.game.update_vision()

		mode.draw_map(mock_ui)
		self.maxDiff = None
		self.assertEqual(mock_ui.screen.tostring(), unittest.dedent("""\
		_                              _
		_.~>..                         _
		_.....                         _
		_.b@..                         _
		_#####                         _
		_                              _
		_                              _
		""").replace('_', ''))
	def should_print_messages(self):
		mode, mock_ui = self.mode, self.mock_ui
		mode.messages = [
		'Hello, this is the first message and it is long.'
		'Second, also long.',
		'Third.',
		'Last.',
		]

		mode.print_messages(mock_ui, Point(0, 6), line_width=27)
		self.assertEqual(mock_ui.screen.tostring(), '\n'.join([' '*30]*6+[
			"Hello, this is the fir[...]   \n"
			]))
		mode.print_messages(mock_ui, Point(0, 6), line_width=27)
		self.assertEqual(mock_ui.screen.tostring(), '\n'.join([' '*30]*6+[
			"st message and it is l[...]   \n"
			]))
		mode.print_messages(mock_ui, Point(0, 6), line_width=27)
		self.assertEqual(mock_ui.screen.tostring(), '\n'.join([' '*30]*6+[
			"ong.Second, also long.[...]   \n"
			]))
		mode.print_messages(mock_ui, Point(0, 6), line_width=27)
		self.assertEqual(mock_ui.screen.tostring(), '\n'.join([' '*30]*6+[
			"Third. Last.                  \n"
			]))
		mode.print_messages(mock_ui, Point(0, 6), line_width=27)
		self.assertEqual(mock_ui.screen.tostring(), '\n'.join([' '*30]*6+[
			"                              \n"
			]))
	def should_draw_status(self):
		mode, mock_ui = self.mode, self.mock_ui
		mode.draw_status(mock_ui)
		self.maxDiff = None
		self.assertEqual(mock_ui.screen.tostring(), unittest.dedent("""\
		_pos: [1, 5]                   _
		_         monsters: 2          _
		_                              _
		_                              _
		_                              _
		_                              _
		_                              _
		""").replace('_', ''))
	def should_show_cursor(self):
		mode, mock_ui = self.mode, self.mock_ui
		mode.aim = Point(3, 3)
		mode.redraw(mock_ui)
		self.assertEqual(mock_ui._cursor, Point(4, 1))
	def should_draw_everything(self):
		mode, mock_ui = self.mode, self.mock_ui
		mode.messages = [
		'Hello, this is the first message and it is long.'
		'Second, also long...',
		'Third.',
		'Last.',
		]
		mode.game.scene.get_player().pos = Point(4, 7)
		mode.game.update_vision()
		mode.redraw(mock_ui)
		self.maxDiff = None
		self.assertEqual(mock_ui.screen.tostring(), unittest.dedent("""\
		_pos: [4, 7]                   _
		_.....    monsters: 2          _
		_.~>..                         _
		_..@..                         _
		_.b...                         _
		_#####                         _
		_Hello, this is the fir[...]   _
		""").replace('_', ''))

class TestMainGameCustomizations(MainGameTestCase):
	def should_accept_raw_keys_when_player_does_not_control(self):
		mode, mock_ui = self.mode, self.mock_ui
		self.assertFalse(mode.accepts_raw_keys())

		mode.messages.append('mock message')
		self.assertTrue(mode.accepts_raw_keys())
		mode.messages = []

		mode.game.automovement = True
		self.assertTrue(mode.accepts_raw_keys())
		mode.game.automovement = False

		mode.game.scene.get_player().hp = 0
		self.assertTrue(mode.accepts_raw_keys())
	def should_perform_pre_action_checks(self):
		mode, mock_ui = self.mode, self.mock_ui
		self.assertTrue(mode.pre_action())
		mode.game.scene.monsters.remove(mode.game.scene.get_player())
		self.assertFalse(mode.pre_action())
	def should_perform_post_actions(self):
		mode, mock_ui = self.mode, self.mock_ui
		self.assertTrue(mode.action(False))
		self.assertFalse(mode.action(True))

		mode.messages.append('mock message')
		self.assertTrue(mode.action(' '))
		mode.messages = []

		mode.game.scene.monsters.remove(mode.game.scene.get_player())
		self.assertFalse(mode.action(' '))

class TestMainGameControls(MainGameTestCase):
	def should_quit_game_and_save(self):
		self.mock_ui.key('S')
		self.assertFalse(self.loop.action())
		self.assertTrue(self.game.scene.get_player())
	def should_abandon_game(self):
		self.mock_ui.key('Q')
		self.assertTrue(self.loop.action())
		self.assertFalse(self.game.scene.get_player())
	def should_start_and_stopautoexplore(self):
		self.mock_ui.key('o.')
		self.assertFalse(self.game.automovement)
		self.assertTrue(self.loop.action())
		self.assertTrue(self.game.automovement)
		self.assertTrue(self.loop.action())
		self.assertFalse(self.game.automovement)
		self.assertEqual(self.mock_ui.nodelay_calls, [False, True])
	def should_wait_in_place(self):
		self.mock_ui.key('.')
		self.assertTrue(self.loop.action())
		self.assertEqual(self.game.playing_time, 1)
	def should_move(self):
		self.mock_ui.key('lb')
		self.assertTrue(self.loop.action())
		self.assertTrue(self.loop.action())
		self.game.update_vision()
		self.mode.draw_map(self.mock_ui)
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_                              _
		_#....                         _
		_#....                         _
		_#<@..                         _
		_##.~>                         _
		_#....                         _
		_                              _
		""").replace('_', ''))
	def should_grab_item(self):
		self.mock_ui.key('kkkg')
		self.assertTrue(self.loop.action())
		self.assertTrue(self.loop.action())
		self.assertTrue(self.loop.action())
		self.assertTrue(self.loop.action())
		self.assertTrue(self.game.scene.get_player().find_item(ScribbledNote))
	def should_descend_and_ascend(self):
		self.mock_ui.key('><')
		self.game.jump_to(self.game.scene.get_player(), Point(4, 6))
		self.game.scene.get_player().grab(Gold())

		self.assertTrue(self.loop.action())
		self.mode.draw_map(self.mock_ui)
		self.assertEqual(self.game.current_scene_id, 'tomb')
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_                              _
		_                              _
		_ ###                          _
		_ #@##                         _
		_ #...                         _
		_ ####                         _
		_                              _
		""").replace('_', ''))

		self.assertTrue(self.loop.action())
		self.mode.draw_map(self.mock_ui)
		self.assertEqual(self.game.current_scene_id, 'floor')
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_                              _
		_...#                          _
		_...#                          _
		_..@##                         _
		_...#.                         _
		_...##                         _
		_                              _
		""").replace('_', ''))
	def should_open_doors(self):
		self.game.travel(self.game.scene.get_player(), 'tomb')
		self.mock_ui.key('OnlO')

		self.assertTrue(self.loop.action())
		self.mode.draw_map(self.mock_ui)
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_                              _
		_                              _
		_ ###                          _
		_ #@##                         _
		_ #...                         _
		_ ####                         _
		_                              _
		""").replace('_', ''))
		self.assertEqual(self.game.events, [
			Events.Welcome(),
			Events.NothingToOpen(),
			])
		list(self.game.process_events(raw=True))

		self.assertTrue(self.loop.action())
		list(self.game.process_events(raw=True))
		self.assertTrue(self.loop.action())
		list(self.game.process_events(raw=True))

		self.assertTrue(self.loop.action())
		self.game.update_vision()
		self.mode.draw_map(self.mock_ui)
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_                              _
		_##                            _
		_<####                         _
		_..@.#                         _
		_###-#                         _
		_  #.#                         _
		_                              _
		""").replace('_', ''))
		self.assertEqual(self.game.events, [
			Events.ToggledDoor(next(self.game.scene.iter_appliances_at(Point(4, 3))), False),
			])

class TestAim(MainGameTestCase):
	def should_start_aim_mode(self):
		self.mock_ui.key('x')
		self.assertTrue(self.loop.action())
		self.loop.redraw()
		self.assertEqual(self.mock_ui._cursor, Point(2, 3))
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_pos: [1, 5] aim: [1, 5]       _
		_ #...    monsters: 2          _
		_ #...                         _
		_ #@..                         _
		_ ##.~                         _
		_ #...                         _
		_                              _
		""").replace('_', ''))
	def should_cancel_aim_mode(self):
		self.mock_ui.key('xlx')
		self.assertTrue(self.loop.action())
		self.assertTrue(self.loop.action())
		self.assertTrue(self.loop.action())
		self.loop.redraw()
		self.assertIsNone(self.mock_ui._cursor)
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_pos: [1, 5]                   _
		_ #...    monsters: 2          _
		_ #...                         _
		_ #@..                         _
		_ ##.~                         _
		_ #...                         _
		_                              _
		""").replace('_', ''))
	def should_move_aim(self):
		self.mock_ui.key('xnlj')
		self.assertTrue(self.loop.action())
		self.assertTrue(self.loop.action())
		self.assertTrue(self.loop.action())
		self.assertTrue(self.loop.action())
		self.loop.redraw()
		self.assertEqual(self.mock_ui._cursor, Point(4, 5))
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_pos: [1, 5] aim: [3, 7]       _
		_ #...    monsters: 2          _
		_ #...                         _
		_ #@..                         _
		_ ##.~                         _
		_ #...                         _
		_                              _
		""").replace('_', ''))
	def should_select_aim(self):
		self.mock_ui.key('xnlj.')
		self.assertTrue(self.loop.action())
		self.assertTrue(self.loop.action())
		self.assertTrue(self.loop.action())
		self.assertTrue(self.loop.action())
		self.assertTrue(self.loop.action())
		self.loop.redraw()
		self.assertIsNone(self.mock_ui._cursor)
		self.assertTrue(self.game.automovement)
		self.assertEqual(self.game.automovement.dest, Point(3, 7))
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_pos: [1, 5]                   _
		_ #...    monsters: 2          _
		_ #...                         _
		_ #@..                         _
		_ ##.~                         _
		_ #...                         _
		_                              _
		""").replace('_', ''))

class TestHelpScreen(MainGameTestCase):
	def should_show_help_info(self):
		self.mock_ui.key('? ')
		self.assertTrue(self.loop.action())
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		hjklyubn - Move around.       _
		. - Wait in-place / go to sele_
		< - Ascend/go up.             _
		> - Descend/go down.          _
		? - Show this help.           _
		C - Chat with NPC.            _
		E - Show equipment.           _
		""").replace('_', ''))
		self.assertFalse(self.loop.action())

class TestGodModes(MainGameTestCase):
	def should_show_god_mode_state(self):
		self.mock_ui.key('~~')
		self.assertTrue(self.loop.action())
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_Select God option:            _
		_c - [ ] - Walk through walls. _
		_v - [ ] - See all.            _
		_                              _
		_                              _
		_                              _
		_                              _
		""").replace('_', ''))
		self.assertFalse(self.loop.action())
	def should_display_enabled_god_mode(self):
		self.mock_ui.key('~')
		self.game.god.toggle_vision()
		self.assertTrue(self.loop.action())
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_Select God option:            _
		_c - [ ] - Walk through walls. _
		_v - [X] - See all.            _
		_                              _
		_                              _
		_                              _
		_                              _
		""").replace('_', ''))
	def should_toggle_god_vision(self):
		self.mock_ui.key('~v')
		self.assertTrue(self.loop.action())
		self.assertFalse(self.loop.action())
		self.assertTrue(self.game.god.vision)
	def should_toggle_god_noclip(self):
		self.mock_ui.key('~c')
		self.assertTrue(self.loop.action())
		self.assertFalse(self.loop.action())
		self.assertTrue(self.game.god.noclip)

class TestQuests(MainGameTestCase):
	def should_show_empty_quest_list(self):
		self.mock_ui.key('q' + ui.ESCAPE)
		self.assertTrue(self.loop.action())
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_No current quests.            _
		_                              _
		_                              _
		_                              _
		_                              _
		_                              _
		_                              _
		""").replace('_', ''))
		self.assertFalse(self.loop.action())
	def should_show_quest_list(self):
		game = self.game
		smith = Smith(game.scene.get_player().pos + Point(1, 0))
		game.scene.enter_actor(smith, None)
		smith.prepare_chat(game)
		smith.quest.activate()

		self.mock_ui.key('q' + ui.ESCAPE)
		self.assertTrue(self.loop.action())
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_Current quests:               _
		_smith @ [1, 5]: Bring Smith a _
		_                              _
		_                              _
		_                              _
		_                              _
		_                              _
		""").replace('_', ''))
		self.assertFalse(self.loop.action())
	def should_not_chat_with_no_one(self):
		self.mock_ui.key('C')
		self.assertTrue(self.loop.action())
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_pos: [1, 5]                   _
		_ #...    monsters: 2          _
		_ #...                         _
		_ #@..                         _
		_ ##.~                         _
		_ #...                         _
		_No one to chat.               _
		""").replace('_', ''))
	def should_chat_with_npc(self):
		game = self.game
		smith = Smith(game.scene.get_player().pos + Point(1, 0))
		game.scene.enter_actor(smith, None)
		smith.pos = game.scene.get_player().pos + Point(1, 0)

		self.mock_ui.key('CnCy')

		self.assertTrue(self.loop.action())
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_pos: [1, 5]                   _
		_ #...    monsters: 3          _
		_ #...                         _
		_ #@@.                         _
		_ ##.~                         _
		_ #...                         _
		_                              _
		""").replace('_', ''))

		self.assertFalse(self.loop.action())
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_pos: [1, 5]                   _
		_ #...    monsters: 3          _
		_ #...                         _
		_ #@@.                         _
		_ ##.~                         _
		_ #...                         _
		_Come later.                   _
		""").replace('_', ''))

		self.assertTrue(self.loop.action())
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_pos: [1, 5]                   _
		_ #...    monsters: 3          _
		_ #...                         _
		_ #@@.                         _
		_ ##.~                         _
		_ #...                         _
		_                              _
		""").replace('_', ''))

		self.assertFalse(self.loop.action())
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_pos: [1, 5]                   _
		_ #...    monsters: 3          _
		_ #...                         _
		_ #@@.                         _
		_ ##.~                         _
		_ #...                         _
		_                              _
		""").replace('_', ''))
	def should_chat_with_multiple_npc(self):
		game = self.game
		smith = Smith(game.scene.get_player().pos + Point(1, 0))
		game.scene.enter_actor(smith, None)
		smith.pos = game.scene.get_player().pos + Point(1, 0)
		other_smith = Smith(game.scene.get_player().pos + Point(1, 1))
		game.scene.enter_actor(other_smith, None)
		other_smith.pos = game.scene.get_player().pos + Point(1, 1)

		self.mock_ui.key('Cny')

		self.assertTrue(self.loop.action())
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_pos: [1, 5]                   _
		_ #...    monsters: 4          _
		_ #...                         _
		_ #@@.                         _
		_ ##@~                         _
		_ #...                         _
		_                              _
		""").replace('_', ''))

		self.assertFalse(self.loop.action())
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_pos: [1, 5]                   _
		_ #...    monsters: 4          _
		_ #...                         _
		_ #@@.                         _
		_ ##@~                         _
		_ #...                         _
		_                              _
		""").replace('_', ''))

		self.assertFalse(self.loop.action())
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_pos: [1, 5]                   _
		_ #...    monsters: 4          _
		_ #...                         _
		_ #@@.                         _
		_ ##@~                         _
		_ #...                         _
		_                              _
		""").replace('_', ''))

class TestInventory(MainGameTestCase):
	def should_show_inventory(self):
		self.mock_ui.key('ii')
		self.assertTrue(self.loop.action())
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_Inventory:                    _
		_[a] ( - dagger                _
		_                              _
		_                              _
		_                              _
		_                              _
		_                              _
		""").replace('_', ''))
		self.assertFalse(self.loop.action())
	def should_show_empty_inventory(self):
		self.mock_ui.key('i' + ui.ESCAPE)
		self.game.scene.get_player().drop(
				self.game.scene.get_player().inventory[0]
				)
		self.assertTrue(self.loop.action())
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_Inventory:                    _
		_(Empty)                       _
		_                              _
		_                              _
		_                              _
		_                              _
		_                              _
		""").replace('_', ''))
		self.assertFalse(self.loop.action())
	def should_accumulate_items_with_same_name(self):
		self.mock_ui.key('i' + ui.ESCAPE)
		self.game.scene.get_player().grab(Dagger())
		self.game.scene.get_player().grab(Gold())
		self.assertTrue(self.loop.action())
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_Inventory:                    _
		_[a] ( - dagger (x2)           _
		_[c] * - gold                  _
		_                              _
		_                              _
		_                              _
		_                              _
		""").replace('_', ''))
		self.assertFalse(self.loop.action())
	def should_warn_about_invalid_item_selection(self):
		self.mock_ui.key('dz')
		self.assertTrue(self.loop.action())
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_Select item to drop:          _
		_[a] ( - dagger                _
		_                              _
		_                              _
		_                              _
		_                              _
		_                              _
		""").replace('_', ''))

		self.assertTrue(self.loop.action())
		self.assertTrue(self.game.scene.get_player().inventory)
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_No such item (z)              _
		_[a] ( - dagger                _
		_                              _
		_                              _
		_                              _
		_                              _
		_                              _
		""").replace('_', ''))
	def should_drop_from_inventory(self):
		self.mock_ui.key('da')
		self.assertTrue(self.loop.action())
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_Select item to drop:          _
		_[a] ( - dagger                _
		_                              _
		_                              _
		_                              _
		_                              _
		_                              _
		""").replace('_', ''))

		self.assertFalse(self.loop.action())
		self.assertFalse(self.game.scene.get_player().inventory)
	def should_cancel_action_from_inventory(self):
		self.mock_ui.key('d' + ui.ESCAPE)
		self.assertTrue(self.loop.action())
		self.assertFalse(self.loop.action())
		self.assertTrue(self.game.scene.get_player().inventory)
	def should_not_drop_when_inventory_is_empty(self):
		self.mock_ui.key('d')
		self.game.scene.get_player().drop(
				self.game.scene.get_player().inventory[0]
				)
		self.assertTrue(self.loop.action())
		self.assertEqual(self.game.events, [
			Events.Welcome(),
			Events.InventoryIsEmpty(),
			])
	def should_consume_items(self):
		self.mock_ui.key('eab')
		self.game.scene.get_player().grab(Potion())
		self.assertTrue(self.loop.action())
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_Select item to consume:       _
		_[a] ( - dagger                _
		_[b] ! - potion                _
		_                              _
		_                              _
		_                              _
		_                              _
		""").replace('_', ''))

		self.assertTrue(self.loop.action())
		self.assertEqual(self.game.events, [
			Events.Welcome(),
			Events.NotConsumable(self.game.scene.get_player().inventory[0]),
			])
		self.assertEqual(len(self.game.scene.get_player().inventory), 2)

		list(self.game.process_events(raw=True))
		self.assertFalse(self.loop.action())
		self.assertEqual(len(self.game.scene.get_player().inventory), 1)
	def should_not_consume_when_inventory_is_empty(self):
		self.mock_ui.key('e')
		self.game.scene.get_player().drop(
				self.game.scene.get_player().inventory[0]
				)
		self.assertTrue(self.loop.action())
		self.assertEqual(self.game.events, [
			Events.Welcome(),
			Events.InventoryIsEmpty(),
			])
	def should_wield_and_unwield_items(self):
		self.mock_ui.key('waU')
		list(self.game.process_events(raw=True))
		dagger = self.game.scene.get_player().inventory[0]
		self.assertTrue(self.loop.action())
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_Select item to wield:         _
		_[a] ( - dagger                _
		_                              _
		_                              _
		_                              _
		_                              _
		_                              _
		""").replace('_', ''))

		self.assertFalse(self.loop.action())
		self.assertFalse(self.game.scene.get_player().inventory)
		self.assertEqual(self.game.scene.get_player().wielding, dagger)

		self.assertTrue(self.loop.action())
		self.assertEqual(self.game.scene.get_player().inventory, [dagger])
		self.assertIsNone(self.game.scene.get_player().wielding)
	def should_not_wield_when_inventory_is_empty(self):
		self.mock_ui.key('w')
		self.game.scene.get_player().drop(
				self.game.scene.get_player().inventory[0]
				)
		self.assertTrue(self.loop.action())
		self.assertEqual(self.game.events, [
			Events.Welcome(),
			Events.InventoryIsEmpty(),
			])
	def should_wear_and_take_off_items(self):
		self.mock_ui.key('WabT')
		self.game.scene.get_player().grab(Rags())
		list(self.game.process_events(raw=True))
		dagger = self.game.scene.get_player().inventory[0]
		rags = self.game.scene.get_player().inventory[1]
		self.assertTrue(self.loop.action())
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_Select item to wear:          _
		_[a] ( - dagger                _
		_[b] [ - rags                  _
		_                              _
		_                              _
		_                              _
		_                              _
		""").replace('_', ''))

		self.assertTrue(self.loop.action())
		self.assertEqual(self.game.events, [
			Events.NotWearable(dagger),
			])
		self.assertEqual(len(self.game.scene.get_player().inventory), 2)

		list(self.game.process_events(raw=True))
		self.assertFalse(self.loop.action())
		self.assertEqual(self.game.scene.get_player().inventory, [dagger])
		self.assertEqual(self.game.scene.get_player().wearing, rags)

		self.assertTrue(self.loop.action())
		self.assertEqual(self.game.scene.get_player().inventory, [dagger, rags])
		self.assertIsNone(self.game.scene.get_player().wearing)
	def should_not_wear_when_inventory_is_empty(self):
		self.mock_ui.key('W')
		self.game.scene.get_player().drop(
				self.game.scene.get_player().inventory[0]
				)
		self.assertTrue(self.loop.action())
		self.assertEqual(self.game.events, [
			Events.Welcome(),
			Events.InventoryIsEmpty(),
			])
	def should_equip_items_via_equipment_screen(self):
		self.mock_ui.key('E' + ui.ESCAPE + 'EaaEaEbaEb')
		dagger = self.game.scene.get_player().inventory[0]
		rags = Rags()
		self.game.scene.get_player().grab(rags)
		list(self.game.process_events(raw=True))

		self.assertTrue(self.loop.action()) # E
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_wielding [a] - None           _
		_wearing  [b] - None           _
		_                              _
		_                              _
		_                              _
		_                              _
		_                              _
		""").replace('_', ''))
		self.assertFalse(self.loop.action()) # ESC

		self.assertTrue(self.loop.action()) # E
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_wielding [a] - None           _
		_wearing  [b] - None           _
		_                              _
		_                              _
		_                              _
		_                              _
		_                              _
		""").replace('_', ''))
		self.assertFalse(self.loop.action()) # a
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_Select item to wield:         _
		_[a] ( - dagger                _
		_[b] [ - rags                  _
		_                              _
		_                              _
		_                              _
		_                              _
		""").replace('_', ''))
		self.assertFalse(self.loop.action()) # a
		self.assertEqual(self.game.scene.get_player().inventory, [rags])
		self.assertEqual(self.game.scene.get_player().wielding, dagger)

		self.assertTrue(self.loop.action()) # E
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_wielding [a] - dagger         _
		_wearing  [b] - None           _
		_                              _
		_                              _
		_                              _
		_                              _
		_                              _
		""").replace('_', ''))
		self.assertFalse(self.loop.action()) # a
		self.assertEqual(self.game.scene.get_player().inventory, [rags, dagger])
		self.assertIsNone(self.game.scene.get_player().wielding)

		self.assertTrue(self.loop.action()) # E
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_wielding [a] - None           _
		_wearing  [b] - None           _
		_                              _
		_                              _
		_                              _
		_                              _
		_                              _
		""").replace('_', ''))
		self.assertFalse(self.loop.action()) # b
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_Select item to wear:          _
		_[a] [ - rags                  _
		_[b] ( - dagger                _
		_                              _
		_                              _
		_                              _
		_                              _
		""").replace('_', ''))
		self.assertFalse(self.loop.action()) # a
		self.assertEqual(self.game.scene.get_player().inventory, [dagger])
		self.assertEqual(self.game.scene.get_player().wearing, rags)

		self.assertTrue(self.loop.action()) # E
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_wielding [a] - None           _
		_wearing  [b] - rags           _
		_                              _
		_                              _
		_                              _
		_                              _
		_                              _
		""").replace('_', ''))
		self.assertFalse(self.loop.action()) # b
		self.assertEqual(self.game.scene.get_player().inventory, [dagger, rags])
		self.assertIsNone(self.game.scene.get_player().wearing)

class TestMap(MainGameTestCase):
	def should_show_map(self):
		self.mock_ui.key('M ')
		self.game.scene._map = Matrix((3, 3))
		self.game.scene._map.set_cell((0, 0), Floor._sprite)
		self.game.scene._map.set_cell((1, 0), ToxicWaste._sprite)
		self.game.scene._map.set_cell((0, 1), StairsDown._sprite)
		self.game.scene._map.set_cell((1, 1), Rogue._sprite)
		self.assertTrue(self.loop.action())
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_.~                            _
		_>@                            _
		_                              _
		_[Press Any Key...]            _
		_                              _
		_                              _
		_                              _
		""").replace('_', ''))
		self.assertFalse(self.loop.action())
	def should_show_no_map_if_does_not_support(self):
		self.mock_ui.key('M ')
		self.assertTrue(self.loop.action())
		self.loop.redraw()
		self.assertEqual(self.mock_ui.screen.tostring(), unittest.dedent("""\
		_No map for current location.  _
		_[Press Any Key...]            _
		_                              _
		_                              _
		_                              _
		_                              _
		_                              _
		""").replace('_', ''))
		self.assertFalse(self.loop.action())
