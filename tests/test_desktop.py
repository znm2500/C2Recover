"""Desktop behavior checks. They require Tk with a display, but no editor or game."""
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))
from main import parser
from test_c3 import demo

try:
    import tkinter as tk
    from tkinter import ttk
    from desktop import DEFAULTS, Workspace
except ImportError:
    tk = None


@unittest.skipIf(tk is None, 'Tk is not installed')
class DesktopTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        self.errors = []
        self.root.report_callback_exception = lambda kind, error, trace: self.errors.append(error)
        self.root.attributes('-alpha', 0)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def launch(self, *flags):
        args = parser().parse_args(['-o', str(self.base/'output'), *flags])
        self.app = Workspace(self.root, args)
        self.root.deiconify()
        self.root.update()
        return self.app

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def wait(self):
        deadline = time.monotonic()+10
        while self.app.busy and time.monotonic() < deadline and not self.errors:
            self.root.update()
            time.sleep(.01)
        self.root.update()
        self.assertFalse(self.app.busy)

    def test_minimum_layout_and_defaults(self):
        app = self.launch('--zip', '--no-capx', '--no-addon-pack', '--local-preview', '--no-guards')
        self.assertEqual({k: v.get() for k, v in app.flags.items()}, {k: not v for k, v in DEFAULTS.items()})
        app.reset_flags()
        self.assertEqual({k: v.get() for k, v in app.flags.items()}, DEFAULTS)
        self.root.geometry('%dx%d' % self.root.minsize())
        self.root.update()
        for control in app.controls:
            if isinstance(control, ttk.Button) and not control['text']:
                continue  # clear icons are hidden when their field is empty
            self.assertTrue(control.winfo_ismapped(), str(control))
            self.assertGreaterEqual(control.winfo_height(), control.winfo_reqheight()-1, str(control))
        self.assertGreater(app.empty.master.winfo_height(), app.empty.winfo_reqheight())
        app.start.invoke()
        self.assertFalse(app.busy)
        self.assertEqual(app.status['text'], '请先选择项目')

    def test_advanced_apply_cancel_and_focus(self):
        app = self.launch('--sdk', 'builtin')
        app.input.focus_force()
        self.root.update()

        def change(save):
            window = self.root.grab_current()
            try:
                field = window.focus_get()
                self.assertIsInstance(field, tk.Entry)
                field.insert(0, 'example.c3p')
                if save:
                    field.event_generate('<Return>')
                else:
                    field.event_generate('<Escape>')
            finally:
                if window.winfo_exists():
                    window.destroy()

        for save in [False, True]:
            def ready(attempt=0):
                win = self.root.grab_current()
                if attempt < 20 and (not win or not isinstance(win.focus_get(), tk.Entry)):
                    self.root.after(40, ready, attempt+1)
                else:
                    change(save)

            self.root.after(60, ready)
            app.advanced_button.invoke()
            self.root.update()
            self.assertEqual(app.extra['reference'], 'example.c3p' if save else '')
            self.assertEqual(app.extra['sdk'], 'builtin')
            self.assertEqual(self.root.focus_get(), app.input)
            self.assertFalse(app.busy)

    def test_error_retry_inspect_recover(self):
        app = self.launch('--local-preview')
        app.source.set(str(self.base/'缺少文件'/'a-very-long-project-name'/'archive.zip'))
        app.start.invoke()
        self.wait()
        self.assertEqual(app.jobs, ['failed'])
        self.assertFalse(app.open_button.winfo_ismapped())
        self.assertIn('缺少文件', app.log.get('1.0', 'end'))
        app.source.set(str(demo(self.base/'项目')))
        app.inspect.focus_force()
        self.root.update()
        app.inspect.event_generate('<Return>')
        self.assertTrue(app.busy)
        app.run()  # A repeated action must never issue a second write.
        self.wait()
        self.assertEqual(app.jobs, ['inspect'])
        self.assertEqual(self.root.focus_get(), app.inspect)
        self.assertFalse(list(app.outputs[0].glob('*.c3p')))
        app.start.invoke()
        self.wait()
        self.assertEqual(app.jobs, ['ok'])
        self.assertTrue(app.open_button.winfo_ismapped())
        self.assertTrue(list(app.outputs[0].glob('*-本地预览.c3p')))
        self.assertEqual(len(list((self.base/'output').iterdir())), 2)
        with patch.object(self.root, 'clipboard_clear'), patch.object(self.root, 'clipboard_append') as copy:
            app.copy_button.invoke()
            self.assertIn('本地预览副本', copy.call_args.args[0])
        with patch('desktop.os.startfile', create=True) as show:
            app.open_button.invoke()
            show.assert_called_once_with(str(app.outputs[0]))
