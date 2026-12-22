from __future__ import annotations

import queue
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from map_extractor import APP_VERSION, MapGenieClient, MapGenieError, RunETA, RunLog, _map_metadata, _tileset_metadata, describe_map_with_availability, format_elapsed, open_folder, process_map

DEFAULT_URL = "https://mapgenie.io/grand-theft-auto-3/maps/liberty-city"


def format_run_clock(seconds: float) -> str:
    hours, rest = divmod(max(0, int(seconds)), 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


class SegmentedProgress(tk.Canvas):
    """Equal-width download segments, redrawn when the window changes size."""

    def __init__(self, parent):
        super().__init__(parent, height=16, highlightthickness=0, background="#e1e5eb")
        self.count = 1
        self.index = 0
        self.fraction = 0.0
        self.complete = False
        self.bind("<Configure>", lambda event: self._draw())

    def update_progress(self, index: int, count: int, fraction: float, complete: bool = False):
        self.count = max(1, count)
        self.index = min(self.count - 1, max(0, index))
        self.fraction = min(1.0, max(0.0, fraction))
        self.complete = complete
        self._draw()

    def _draw(self):
        self.delete("all")
        width, height = self.winfo_width(), self.winfo_height()
        if width <= 1 or height <= 1:
            return
        gap = min(3.0, width / (self.count * 3))
        segment = (width - gap * (self.count - 1)) / self.count
        for i in range(self.count):
            left = i * (segment + gap)
            right = left + segment
            self.create_rectangle(left, 0, right, height, fill="#c4ccd6", outline="")
            amount = 1.0 if i < self.index else self.fraction if i == self.index else 0.0
            if amount:
                color = "#26835b" if i < self.index or self.complete else "#2878c8"
                self.create_rectangle(left, 0, left + segment * amount, height, fill=color, outline="")


class ExtractorGUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"MapGenie / Branded Highest-Detail Map Extractor v{APP_VERSION}")
        self.geometry("940x720")
        self.minsize(800, 600)
        self.events: queue.Queue[tuple] = queue.Queue()
        self.stop_event: threading.Event | None = None
        self.extraction_active = False
        self.run_started: float | None = None
        self.asset_dirs: list[Path] = []
        self.run_log_dir: Path | None = None

        frame = ttk.Frame(self, padding=14)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(13, weight=1)

        self.url_var = self._var(tk.StringVar, DEFAULT_URL)
        self.out_var = self._var(tk.StringVar, str((Path.cwd() / "output").resolve()))
        self.all_maps_var = self._var(tk.BooleanVar, False)
        self.stitch_var = self._var(tk.BooleanVar, True)
        self.open_output_var = self._var(tk.BooleanVar, True)
        self.concurrency_var = self._var(tk.IntVar, 4)
        self.request_delay_var = self._var(tk.DoubleVar, 0.12)
        self.retries_var = self._var(tk.IntVar, 5)
        self.transport_var = self._var(tk.StringVar, "auto")
        self.zoom_var = self._var(tk.StringVar, "auto")
        self.ca_var = self._var(tk.StringVar, "")
        self.insecure_var = self._var(tk.BooleanVar, False)
        self.tls_var = self._var(tk.StringVar, MapGenieClient.tls_status())
        self.status_var = self._var(tk.StringVar, "Ready")
        self.elapsed_var = self._var(tk.StringVar, "00:00:00")
        self.rate_var = self._var(tk.StringVar, "—")
        self.remaining_var = self._var(tk.StringVar, "—")
        self.tile_remaining_var = self._var(tk.StringVar, "—")

        ttk.Label(frame, text="Map page URL").grid(row=0, column=0, sticky="w", pady=(0, 6))
        ttk.Entry(frame, textvariable=self.url_var).grid(row=0, column=1, columnspan=2, sticky="ew", pady=(0, 6))

        ttk.Label(frame, text="Output folder").grid(row=1, column=0, sticky="w", pady=6)
        ttk.Entry(frame, textvariable=self.out_var).grid(row=1, column=1, sticky="ew", pady=6)
        ttk.Button(frame, text="Browse…", command=self.choose_output).grid(row=1, column=2, padx=(8, 0), pady=6)

        ttk.Checkbutton(
            frame,
            text="Also discover sibling map pages (canonical mapgenie.io URLs only; tile sets are always all processed)",
            variable=self.all_maps_var,
        ).grid(row=2, column=1, sticky="w", pady=3)
        ttk.Checkbutton(
            frame,
            text="Stitch each tile set's highest downloadable zoom into one PNG",
            variable=self.stitch_var,
        ).grid(row=3, column=1, sticky="w", pady=3)

        ttk.Label(frame, text="Download pacing").grid(row=4, column=0, sticky="w", pady=6)
        pacing = ttk.Frame(frame)
        pacing.grid(row=4, column=1, columnspan=2, sticky="w", pady=6)
        for label, variable, start, end, step, width in (
            ("Workers", self.concurrency_var, 1, 24, 1, 5),
            ("Delay (s)", self.request_delay_var, 0.0, 5.0, 0.05, 7),
            ("Attempts", self.retries_var, 1, 12, 1, 5),
        ):
            ttk.Label(pacing, text=label).pack(side="left")
            ttk.Spinbox(pacing, from_=start, to=end, increment=step, textvariable=variable, width=width).pack(
                side="left", padx=(5, 14)
            )
        ttk.Label(pacing, text="Transport").pack(side="left")
        ttk.Combobox(
            pacing, textvariable=self.transport_var, values=("auto", "chrome", "requests"), state="readonly",
            width=10
        ).pack(side="left", padx=(5, 14))
        ttk.Label(pacing, text="Max zoom").pack(side="left")
        ttk.Entry(pacing, textvariable=self.zoom_var, width=6).pack(side="left", padx=(5, 0))

        ttk.Label(frame, text="Custom CA bundle").grid(row=5, column=0, sticky="w", pady=6)
        ttk.Entry(frame, textvariable=self.ca_var).grid(row=5, column=1, sticky="ew", pady=6)
        ttk.Button(frame, text="Browse…", command=self.choose_ca).grid(row=5, column=2, padx=(8, 0), pady=6)
        ttk.Checkbutton(
            frame,
            text="Disable HTTPS certificate verification (unsafe; last resort only)",
            variable=self.insecure_var,
        ).grid(row=6, column=1, sticky="w", pady=3)
        ttk.Label(frame, textvariable=self.tls_var).grid(row=7, column=0, columnspan=3, sticky="w", pady=(3, 6))

        buttons = ttk.Frame(frame)
        buttons.grid(row=8, column=1, sticky="w", pady=(8, 10))
        self.analyze_button = ttk.Button(buttons, text="Analyze", command=self.analyze)
        self.run_button = ttk.Button(buttons, text="Download + Stitch", command=self.run_extraction)
        self.stop_button = ttk.Button(buttons, text="Stop", command=self.stop_extraction, state="disabled")
        self.reset_button = ttk.Button(buttons, text="Clear / Reset", command=self.reset_run)
        self.analyze_button.pack(side="left")
        self.run_button.pack(side="left", padx=(8, 0))
        self.stop_button.pack(side="left", padx=(8, 0))
        self.reset_button.pack(side="left", padx=(8, 0))
        ttk.Checkbutton(buttons, text="Open folder when done", variable=self.open_output_var).pack(side="left", padx=12)

        self.progress = SegmentedProgress(frame)
        self.progress.grid(row=9, column=0, columnspan=3, sticky="ew", pady=(0, 6))
        status_row = ttk.Frame(frame)
        status_row.grid(row=10, column=0, columnspan=3, sticky="ew", pady=(0, 6))
        status_row.columnconfigure(0, weight=1)
        status_label = ttk.Label(status_row, textvariable=self.status_var, width=1)
        status_label.grid(row=0, column=0, sticky="ew")
        status_label.bind("<Configure>", lambda event: status_label.configure(wraplength=max(100, event.width)))
        ttk.Label(status_row, text="Elapsed Time").grid(row=0, column=1, sticky="e", padx=(12, 6))
        ttk.Label(status_row, textvariable=self.elapsed_var, font=("TkDefaultFont", 10, "bold")).grid(row=0, column=2, sticky="e")
        metrics = ttk.Frame(frame)
        metrics.grid(row=11, column=0, columnspan=3, sticky="ew", pady=(0, 10))
        metrics.columnconfigure(0, weight=1)
        metrics.columnconfigure(1, weight=2)
        metrics.columnconfigure(2, weight=2)
        for column, title, variable in ((0, "Processing speed", self.rate_var),
                                        (1, "Tile set remaining", self.tile_remaining_var),
                                        (2, "Estimated run time remaining", self.remaining_var)):
            card = ttk.Frame(metrics, padding=(12, 8), relief="groove", borderwidth=1)
            card.grid(row=0, column=column, sticky="nsew", padx=(0, 8) if column < 2 else 0)
            ttk.Label(card, text=title).pack(anchor="w")
            ttk.Label(card, textvariable=variable, font=("TkDefaultFont", 11, "bold")).pack(anchor="w", pady=(3, 0))
        self.log = tk.Text(frame, wrap="word")
        self.log.grid(row=13, column=0, columnspan=3, sticky="nsew")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.log.yview)
        scroll.grid(row=13, column=3, sticky="ns")
        self.log.configure(yscrollcommand=scroll.set)
        self.completion_buttons = ttk.Frame(frame)
        self.completion_buttons.grid(row=12, column=0, columnspan=3, sticky="w", pady=(0, 8))
        ttk.Label(self.completion_buttons, text="Run results").pack(side="left", padx=(0, 10))
        self.assets_button = ttk.Button(self.completion_buttons, text="Open assets folder", command=self.open_assets)
        self.assets_button.pack(side="left")
        self.logs_button = ttk.Button(self.completion_buttons, text="Open run logs", command=self.open_run_logs)
        self.logs_button.pack(side="left", padx=8)
        self.completion_buttons.grid_remove()
        self.after(100, self.poll_events)

    def _var(self, kind, value):
        return kind(master=self, value=value)

    def choose_output(self):
        if path := filedialog.askdirectory(initialdir=self.out_var.get()):
            self.out_var.set(path)

    def choose_ca(self):
        if path := filedialog.askopenfilename(
            title="Select PEM CA bundle",
            filetypes=[("PEM certificates", "*.pem *.crt *.cer"), ("All files", "*.*")],
        ):
            self.ca_var.set(path)

    def _make_client(self) -> MapGenieClient:
        transport = self.transport_var.get().strip() or "auto"
        if self.insecure_var.get():
            return MapGenieClient(verify=False, transport=transport)
        if ca := self.ca_var.get().strip():
            path = Path(ca).expanduser().resolve()
            if not path.is_file():
                raise MapGenieError(f"CA bundle not found: {path}")
            return MapGenieClient(verify=str(path), transport=transport)
        return MapGenieClient(transport=transport)

    def _common(self):
        zoom = self.zoom_var.get().strip().lower()
        return (
            self._make_client(), self.url_var.get().strip(), self.all_maps_var.get(),
            self.transport_var.get().strip() or "auto", None if zoom in ("", "auto") else int(zoom),
        )

    def _urls(self, client: MapGenieClient, url: str, all_maps: bool) -> list[str]:
        return client.map_urls_for_game(url) if all_maps else [url]

    def _tls_log(self, client: MapGenieClient):
        verify = "DISABLED (unsafe)" if client.verify is False else client.verify
        self.events.put(("log", f"{client.tls_status()} | effective verify={verify}"))

    def append(self, text: str):
        self.log.insert("end", text + "\n")
        self.log.see("end")

    def _open_folders(self, folders):
        for folder in folders:
            try:
                open_folder(folder)
            except OSError as exc:
                self.append(f"Could not open {folder}: {exc}")

    def open_assets(self):
        self._open_folders(self.asset_dirs)

    def open_run_logs(self):
        if self.run_log_dir:
            self._open_folders([self.run_log_dir])

    def _hide_completion_buttons(self):
        self.asset_dirs = []
        self.run_log_dir = None
        self.completion_buttons.grid_remove()

    def set_busy(self, busy: bool):
        state = "disabled" if busy else "normal"
        self.analyze_button.configure(state=state)
        self.run_button.configure(state=state)
        self.reset_button.configure(state=state)
        if stop_button := getattr(self, "stop_button", None):
            stop_button.configure(state="normal" if busy and self.extraction_active else "disabled")

    def _update_elapsed(self):
        if self.run_started is not None:
            self.elapsed_var.set(format_run_clock(time.monotonic() - self.run_started))

    def _finish_elapsed(self):
        self._update_elapsed()
        self.run_started = None

    def reset_run(self):
        if self.run_started is not None:
            return
        self._hide_completion_buttons()
        self.log.delete("1.0", "end")
        self.status_var.set("Ready")
        self.elapsed_var.set("00:00:00")
        self.rate_var.set("—")
        self.remaining_var.set("—")
        self.tile_remaining_var.set("—")
        self.progress.update_progress(0, 1, 0)

    def stop_extraction(self):
        if self.stop_event and self.extraction_active:
            self.stop_event.set()
            self.stop_button.configure(state="disabled")
            self.status_var.set("Stopping after active requests finish…")
            self.append("Stop requested. Completed tiles will be kept for the next run.")

    def _fail(self, exc: Exception):
        self._finish_elapsed()
        self.extraction_active = False
        self.stop_event = None
        self.set_busy(False)
        self.status_var.set("Error")
        self.rate_var.set("—")
        self.remaining_var.set("—")
        self.tile_remaining_var.set("—")
        self.append("ERROR: " + str(exc))
        messagebox.showerror("Map extractor", str(exc))

    def _launch(self, status: str, factory, stoppable: bool = False):
        self._hide_completion_buttons()
        self.extraction_active = stoppable
        self.stop_event = threading.Event() if stoppable else None
        self.run_started = time.monotonic()
        self.elapsed_var.set("00:00:00")
        self.set_busy(True)
        self.log.delete("1.0", "end")
        self.status_var.set(status)
        self.rate_var.set("—")
        self.remaining_var.set("—")
        self.tile_remaining_var.set("—")
        self.progress.update_progress(0, 1, 0)
        try:
            worker = factory()
        except Exception as exc:
            self._fail(exc)
            return

        def wrapped():
            try:
                worker()
            except Exception as exc:
                self.events.put(("error", str(exc)))

        threading.Thread(target=wrapped, daemon=True).start()

    def analyze(self):
        def factory():
            client, url, all_maps, transport, zoom = self._common()
            output = Path(self.out_var.get()).expanduser().resolve()

            def work():
                with RunLog(output, "analysis", dict(url=url, all_maps=all_maps, transport=transport, zoom=zoom)) as run_log:
                    self.events.put(("log", f"Run log: {run_log.path}"))
                    self._tls_log(client)
                    run_log.record("tls", verify=client.verify)
                    urls = self._urls(client, url, all_maps)
                    for i, item in enumerate(urls, 1):
                        run_log.record("analysis_started", url=item)
                        info = client.inspect_map(item)
                        description = describe_map_with_availability(info, client.verify, transport, zoom)
                        run_log.record("analysis", metadata=_map_metadata(info), tile_sets=[_tileset_metadata(ts) for ts in info.tile_sets], description=description)
                        self.events.put(("log", description + "\n"))
                        self.events.put(("progress", f"Analyzed {i}/{len(urls)}", i, len(urls)))
                self.events.put(("locations", [], run_log.path))
                self.events.put(("done", "Analysis complete"))

            return work

        self._launch("Analyzing…", factory)

    def run_extraction(self):
        def factory():
            client, url, all_maps, transport, zoom = self._common()
            output = Path(self.out_var.get()).expanduser().resolve()
            concurrency = max(1, int(self.concurrency_var.get()))
            delay = max(0.0, float(self.request_delay_var.get()))
            retries = max(1, int(self.retries_var.get()))
            stitch = self.stitch_var.get()
            open_output = self.open_output_var.get()
            stop_event = getattr(self, "stop_event", None)

            def progress(message: str, current: int, total: int):
                self.events.put(("progress", message, current, total))

            def work():
                started = time.perf_counter()
                settings = dict(url=url, all_maps=all_maps, transport=transport, zoom=zoom,
                                concurrency=concurrency, request_delay=delay, retries=retries, stitch=stitch)
                with RunLog(output, "extraction", settings) as run_log:
                    self.events.put(("log", f"Run log: {run_log.path}"))
                    self._tls_log(client)
                    run_log.record("tls", verify=client.verify)
                    urls = self._urls(client, url, all_maps)
                    outputs = []
                    run_eta = RunETA(len(urls))
                    for i, item in enumerate(urls, 1):
                        self.events.put(("log", f"Processing {item}"))
                        outputs += process_map(
                            client, item, output, concurrency, stitch, None, progress,
                            retries, delay, transport, zoom, stop_event=stop_event, run_log=run_log, run_eta=run_eta,
                        )
                        if stop_event and stop_event.is_set():
                            run_log.status = "stopped"
                            break
                        self.events.put(("log", f"Finished map {i}/{len(urls)}\n"))
                if outputs:
                    self.events.put(("log", "Stitched PNG files:"))
                    for path in outputs:
                        self.events.put(("log", f"  {path}"))
                elapsed = format_elapsed(time.perf_counter() - started)
                self.events.put(("locations", run_log.asset_dirs, run_log.path))
                if stop_event and stop_event.is_set():
                    self.events.put(("stopped", f"Download stopped — {elapsed}. Completed tiles were saved; run again with the same settings to resume."))
                else:
                    self.events.put(("done", f"Extraction complete — {elapsed}", run_log.asset_dirs if open_output else None))

            return work

        self._launch("Starting…", factory, stoppable=True)

    def poll_events(self):
        try:
            while True:
                event = self.events.get_nowait()
                kind = event[0]
                if kind == "log":
                    self.append(event[1])
                elif kind == "progress":
                    _, message, current, total = event
                    pct = current * 100 / total if total else 0
                    if hasattr(message, "tile_set_count"):
                        self.progress.update_progress(message.tile_set_index, message.tile_set_count,
                                                      message.tile_set_fraction, message.tile_set_complete)
                    else:
                        self.progress.update_progress(0, 1, pct / 100)
                    description = getattr(message, "description", message)
                    self.rate_var.set(getattr(message, "rate", "—"))
                    self.remaining_var.set(getattr(message, "run_remaining", "—"))
                    self.tile_remaining_var.set(getattr(message, "tile_set_remaining", "—"))
                    status = f"{description} — {current}/{total} ({pct:.1f}%)" if total else description
                    if hasattr(message, "tile_set_count"):
                        status = f"Tile set {message.tile_set_index + 1}/{message.tile_set_count} · {status}"
                    self.status_var.set(status)
                elif kind == "locations":
                    self.asset_dirs, self.run_log_dir = event[1:]
                    if self.asset_dirs:
                        self.assets_button.pack(side="left", before=self.logs_button)
                        self.assets_button.configure(text="Open assets folders" if len(self.asset_dirs) > 1 else "Open assets folder")
                    else:
                        self.assets_button.pack_forget()
                    self.completion_buttons.grid()
                elif kind in ("done", "stopped"):
                    self._finish_elapsed()
                    self.rate_var.set("—")
                    self.remaining_var.set("—")
                    self.tile_remaining_var.set("—")
                    if kind == "done" and not self.extraction_active:
                        self.progress.update_progress(0, 1, 1)
                    self.status_var.set(event[1])
                    self.set_busy(False)
                    self.extraction_active = False
                    self.stop_event = None
                    if len(event) > 2 and event[2]:
                        self._open_folders(event[2] if isinstance(event[2], list) else [event[2]])
                    messagebox.showinfo("Map extractor", event[1])
                elif kind == "error":
                    self._fail(RuntimeError(event[1]))
        except queue.Empty:
            pass
        self._update_elapsed()
        self.after(100, self.poll_events)


if __name__ == "__main__":
    try:
        ExtractorGUI().mainloop()
    except MapGenieError as exc:
        messagebox.showerror("Map extractor", str(exc))
