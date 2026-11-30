import unittest
from unittest.mock import Mock

from hyproc.UI_geometry import bind_hold_repeat


class ScrollRepeatTest(unittest.TestCase):
    def test_press_repeat_and_release(self):
        button = Mock()
        button.instate.return_value = False
        button.after.side_effect = ['first', 'second']
        command = Mock()
        bind_hold_repeat(button, command)
        bindings = {call.args[0]: call.args[1] for call in button.bind.call_args_list}

        bindings['<ButtonPress-1>'](None)
        command.assert_called_once()
        self.assertEqual(button.after.call_args.args[0], 400)
        button.after.call_args.args[1]()
        self.assertEqual(command.call_count, 2)
        self.assertEqual(button.after.call_args.args[0], 100)
        bindings['<ButtonRelease-1>'](None)
        button.after_cancel.assert_called_once_with('second')
        self.assertEqual(command.call_count, 2)

    def test_disabled_button_does_not_scroll(self):
        button = Mock()
        button.instate.return_value = True
        command = Mock()
        bind_hold_repeat(button, command)
        button.bind.call_args_list[0].args[1](None)
        command.assert_not_called()
        button.after.assert_not_called()
