import queue
import tkinter as tk
from types import MethodType, SimpleNamespace
from unittest.mock import Mock, patch

import gui
from tests.support import TempCase, URL


def variable(value):
    return Mock(get=Mock(return_value=value))


def view():
    widget = SimpleNamespace(
        events=queue.Queue(), status_var=variable("Ready"), rate_var=variable("—"),
        remaining_var=variable("—"), tile_remaining_var=variable("—"), progress=Mock(), after=Mock(),
        log=Mock(), analyze_button=Mock(), run_button=Mock(), stop_button=Mock(),
        zoom_var=variable("auto"), url_var=variable(URL), all_maps_var=variable(False),
        transport_var=variable("auto"), insecure_var=variable(False), ca_var=variable(""),
        out_var=variable("output"), concurrency_var=variable(2), retries_var=variable(3),
        request_delay_var=variable(0.1), stitch_var=variable(True), open_output_var=variable(True),
        completion_buttons=Mock(), assets_button=Mock(), logs_button=Mock(), asset_dirs=[], run_log_dir=None,
        extraction_active=False,
        run_started=None, elapsed_var=variable("00:00:00"), reset_button=Mock(),
    )
    for name in ["_common", "_make_client", "_urls", "_tls_log", "append", "set_busy", "_fail", "_launch", "analyze", "run_extraction", "poll_events", "choose_output", "choose_ca", "_open_folders", "open_assets", "open_run_logs", "_hide_completion_buttons", "_update_elapsed", "_finish_elapsed", "reset_run"]:
        setattr(widget, name, MethodType(getattr(gui.ExtractorGUI, name), widget))
    return widget


class GUITests(TempCase):
    def setUp(self):
        super().setUp()
        self.view = view()
        self.view.out_var = variable(str(self.root))

    def test_tk_variables_bind_master_without_a_display(self):
        interpreter = tk.Tcl()
        for kind, value in [(tk.BooleanVar, True), (tk.BooleanVar, False), (tk.StringVar, "auto"), (tk.IntVar, 4), (tk.DoubleVar, 0.12)]:
            result = gui.ExtractorGUI._var(interpreter, kind, value)
            self.assertEqual(result.get(), value)

    def test_window_construction_wires_controls_without_opening_a_window(self):
        fake = SimpleNamespace(title=Mock(), geometry=Mock(), minsize=Mock(), after=Mock(), _var=Mock(side_effect=lambda kind, value: variable(value)))
        for name in ["choose_output", "choose_ca", "analyze", "run_extraction", "poll_events"]:
            setattr(fake, name, Mock())
        # __init__ uses zero-argument super, so construct an instance without initializing Tk.
        window = object.__new__(gui.ExtractorGUI)
        window.__dict__.update(fake.__dict__)
        widget_names = ["Frame", "Label", "Entry", "Button", "Checkbutton", "Spinbox", "Combobox", "Progressbar", "Scrollbar"]
        from contextlib import ExitStack
        with ExitStack() as stack:
            stack.enter_context(patch.object(tk.Tk, "__init__", return_value=None))
            stack.enter_context(patch.object(gui.tk, "Text"))
            stack.enter_context(patch.object(gui, "SegmentedProgress"))
            for name in widget_names:
                stack.enter_context(patch.object(gui.ttk, name))
            gui.ExtractorGUI.__init__(window)
        self.assertEqual(window.transport_var.get(), "auto")
        self.assertTrue(window.stitch_var.get())
        window.after.assert_called_once_with(100, window.poll_events)

    def test_common_options_and_invalid_zoom(self):
        self.view._make_client = Mock(return_value="client")
        self.view.zoom_var = variable(" 2 ")
        self.assertEqual(self.view._common(), ("client", URL, False, "auto", 2))
        self.view.zoom_var = variable("bad")
        with self.assertRaises(ValueError):
            self.view._common()

    def test_missing_ca_and_sibling_urls(self):
        self.view.ca_var = variable(str(self.root / "missing.pem"))
        with self.assertRaises(gui.MapGenieError):
            self.view._make_client()
        client = Mock(map_urls_for_game=Mock(return_value=[URL, "other"]))
        self.assertEqual(self.view._urls(client, URL, False), [URL])
        self.assertEqual(self.view._urls(client, URL, True), [URL, "other"])

    def test_file_pickers_only_update_on_selection(self):
        with patch.object(gui.filedialog, "askdirectory", return_value="chosen"):
            self.view.choose_output()
        self.view.out_var.set.assert_called_once_with("chosen")
        with patch.object(gui.filedialog, "askopenfilename", return_value=""):
            self.view.choose_ca()
        self.view.ca_var.set.assert_not_called()
        with patch.object(gui.filedialog, "askopenfilename", return_value="ca.pem"):
            self.view.choose_ca()
        self.view.ca_var.set.assert_called_once_with("ca.pem")

    def test_launch_validation_and_worker_errors(self):
        with patch.object(gui.messagebox, "showerror") as error:
            self.view._launch("working", Mock(side_effect=ValueError("invalid")))
        error.assert_called_once()
        self.view.analyze_button.configure.assert_called_with(state="normal")
        with patch.object(gui.threading, "Thread", side_effect=lambda target, daemon: SimpleNamespace(start=target)):
            self.view._launch("working", lambda: Mock(side_effect=RuntimeError("worker failed")))
        self.assertEqual(self.view.events.get_nowait(), ("error", "worker failed"))

    def test_analyze_queues_progress_and_completion(self):
        client = Mock(verify=True, inspect_map=Mock(return_value=self.info))
        self.view._common = Mock(return_value=(client, URL, False, "chrome", 1))
        self.view._launch = lambda status, factory, **kwargs: factory()()
        with patch.object(gui, "describe_map_with_availability", return_value="details") as describe:
            self.view.analyze()
        describe.assert_called_once_with(self.info, True, "chrome", 1)
        events = list(self.view.events.queue)
        self.assertIn(("progress", "Analyzed 1/1", 1, 1), events)
        self.assertEqual(events[-1], ("done", "Analysis complete"))

    def test_extraction_passes_options_and_emits_output(self):
        client = Mock(verify=True)
        self.view._common = Mock(return_value=(client, URL, False, "requests", 1))
        self.view._launch = lambda status, factory, **kwargs: factory()()

        def extract(*args, **kwargs):
            args[6]("downloaded", 1, 1)
            self.assertIsNone(kwargs["stop_event"])
            return [self.root / "map.png"]

        with patch.object(gui, "process_map", side_effect=extract) as process:
            self.view.run_extraction()
        self.assertEqual(process.call_args.args[3:6], (2, True, None))
        self.assertEqual(process.call_args.args[7:], (3, 0.1, "requests", 1))
        events = list(self.view.events.queue)
        self.assertEqual(events[-1][0], "done")
        self.assertEqual(events[-1][2], [])
        self.assertEqual(events[-2][0], "locations")
        self.assertIn(("progress", "downloaded", 1, 1), events)

    def test_event_processing_updates_widgets_and_handles_open_failure(self):
        for event in [("log", "hello"), ("progress", "work", 1, 2), ("progress", "waiting", 0, 0), ("done", "finished", self.root), ("error", "failure")]:
            self.view.events.put(event)
        with patch.object(gui.messagebox, "showinfo") as info, patch.object(gui.messagebox, "showerror") as error, patch.object(gui, "open_folder", side_effect=OSError("no opener")):
            self.view.poll_events()
        self.view.progress.update_progress.assert_called_with(0, 1, 1)
        info.assert_not_called()
        error.assert_called_once()
        self.view.after.assert_called_once_with(100, self.view.poll_events)
        self.assertTrue(any("no opener" in call.args[1] for call in self.view.log.insert.call_args_list))

    def test_segmented_progress_and_stopped_state(self):
        from map_extractor import TileSetProgressMessage
        self.view.extraction_active = True
        message = TileSetProgressMessage("downloaded", 1, 3, 0.5, False)
        self.view.events.put(("progress", message, 5, 10))
        self.view.events.put(("stopped", "Stopped"))
        with patch.object(gui.messagebox, "showinfo") as info:
            self.view.poll_events()
        info.assert_not_called()
        self.view.progress.update_progress.assert_called_once_with(1, 3, 0.5, False)
        self.view.status_var.set.assert_any_call("Tile set 2/3 · downloaded — 5/10 (50.0%)")

    def test_elapsed_updates_and_freezes_on_completion(self):
        self.assertEqual(gui.format_run_clock(3661.9), "01:01:01")
        self.view.run_started = 100
        with patch.object(gui.time, "monotonic", return_value=165):
            self.view.poll_events()
        self.view.elapsed_var.set.assert_called_with("00:01:05")
        self.view.events.put(("done", "Complete"))
        with patch.object(gui.time, "monotonic", return_value=170), patch.object(gui.messagebox, "showinfo"):
            self.view.poll_events()
        self.assertIsNone(self.view.run_started)
        self.view.elapsed_var.set.assert_called_with("00:01:10")

    def test_reset_clears_only_run_display_and_results(self):
        self.view.asset_dirs = [self.root]
        self.view.run_log_dir = self.root / "logs"
        self.view.reset_run()
        self.view.log.delete.assert_called_once_with("1.0", "end")
        self.view.status_var.set.assert_called_once_with("Ready")
        self.view.elapsed_var.set.assert_called_once_with("00:00:00")
        self.view.progress.update_progress.assert_called_once_with(0, 1, 0)
        self.assertEqual(self.view.asset_dirs, [])
        self.assertIsNone(self.view.run_log_dir)
        for name in ("url_var", "out_var", "all_maps_var", "stitch_var", "concurrency_var", "request_delay_var",
                     "retries_var", "transport_var", "zoom_var", "ca_var", "insecure_var", "open_output_var"):
            getattr(self.view, name).set.assert_not_called()

    def test_reset_is_unavailable_during_a_run(self):
        self.view.run_started = 100
        self.view.set_busy(True)
        self.view.reset_button.configure.assert_called_with(state="disabled")
        self.view.reset_run()
        self.view.log.delete.assert_not_called()

    def test_segments_draw_equal_width_and_completed_colors(self):
        canvas = SimpleNamespace(count=3, index=1, fraction=0.5, complete=False, delete=Mock(), create_rectangle=Mock(),
                                 winfo_width=Mock(return_value=306), winfo_height=Mock(return_value=16))
        gui.SegmentedProgress._draw(canvas)
        rectangles = canvas.create_rectangle.call_args_list
        self.assertEqual(len(rectangles), 5)
        self.assertEqual(rectangles[0].args, (0.0, 0, 100.0, 16))
        self.assertEqual(rectangles[1].kwargs["fill"], "#26835b")
        self.assertEqual(rectangles[3].kwargs["fill"], "#2878c8")

    def test_tls_log_marks_disabled_verification(self):
        self.view._tls_log(Mock(verify=False, tls_status=Mock(return_value="TLS")))
        self.assertIn("DISABLED", self.view.events.get_nowait()[1])

    def test_completion_locations_open_title_folders_and_run_logs(self):
        titles = [self.root / "game" / "one", self.root / "game" / "two"]
        logs = self.root / "runs" / "20261219-120000"
        self.view.completion_buttons.winfo_children.return_value = [self.view.assets_button, Mock()]
        self.view.events.put(("locations", titles, logs))
        self.view.poll_events()
        self.view.completion_buttons.grid.assert_called_once()
        self.view.assets_button.configure.assert_called_with(text="Open assets folders")
        with patch.object(gui, "open_folder") as opener:
            self.view.open_assets()
            self.view.open_run_logs()
        self.assertEqual([call.args[0] for call in opener.call_args_list], [*titles, logs])
        self.view._hide_completion_buttons()
        self.assertEqual(self.view.asset_dirs, [])
        self.assertIsNone(self.view.run_log_dir)
