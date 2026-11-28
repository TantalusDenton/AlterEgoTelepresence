from dataclasses import asdict
import json
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .android import AndroidConnectionManager
from .config import CaptureConfig, ROOT
from .launcher import UnrealLauncher
from .service import SessionManager
from .transport import CONNECTED, SIMULATED, VideoFrameTransport, qpc


class ControlPanel:
    def __init__(self, config):
        self.config, self.session, self.reader = config, None, None
        self.launcher, self.events = UnrealLauncher(), queue.Queue()
        self.preview_sequence, self.preview_count = None, 0
        self.root = tk.Tk()
        self.root.title("AlterEgoDrone | Local telepresence")
        self.root.geometry("1120x850")
        self.root.minsize(940, 720)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.variables = {}
        self.busy, self.closing = False, False
        self.device_serials = []
        self.photo = None
        self._build()

    def _build(self):
        parent = ttk.Frame(self.root, padding=12)
        parent.pack(fill="both", expand=True)
        ttk.Label(parent, text="ALTER EGO DRONE", font=("Segoe UI", 20, "bold")).pack(anchor="w")
        ttk.Label(parent, text="View only. Fly with the physical DJI controller. Loss of video does not stop flight.",
                  foreground="#a22").pack(anchor="w", pady=(2, 8))
        form = ttk.Frame(parent)
        form.pack(fill="x")
        self.edit_controls = []
        def field(row, label, name, values=None, width=24):
            ttk.Label(form, text=label).grid(row=row, column=0, sticky="w", padx=(0, 8), pady=3)
            value = getattr(self.config, name)
            var = tk.StringVar(value=str(value))
            self.variables[name] = var
            control = ttk.Combobox(form, textvariable=var, values=values,
                state="normal" if name == "serial" else "readonly", width=width) if values is not None else ttk.Entry(form, textvariable=var, width=width)
            control.grid(row=row, column=1, sticky="ew", pady=3)
            self.edit_controls.append(control)
            return control
        field(0, "Video source", "source", ("synthetic", "mp4", "android"))
        self.device = field(1, "Android serial / endpoint", "serial", values=(), width=38)
        ttk.Button(form, text="Detect Android", command=self.discover).grid(row=1, column=2, padx=6)
        ttk.Button(form, text="Connect ADB", command=self.connect).grid(row=1, column=3)
        ttk.Button(form, text="Pair wireless ADB", command=self.pair).grid(row=1, column=4, padx=6)
        field(2, "Local MP4", "mp4", width=38)
        ttk.Button(form, text="Browse", command=self.browse).grid(row=2, column=2)
        field(3, "Width", "width")
        field(4, "Height", "height")
        field(5, "FPS", "fps")
        field(6, "Injected latency (ms)", "latency_ms")
        field(7, "Injected frame drop (0-1)", "drop_rate")
        ttk.Label(form, text="Display mode").grid(row=3, column=2, padx=6)
        self.mode = tk.StringVar(value="fpv")
        modes = ttk.Combobox(form, values=("fpv", "cockpit"), textvariable=self.mode, state="readonly", width=12)
        modes.grid(row=3, column=3)
        modes.bind("<<ComboboxSelected>>", lambda _: self.write_display())
        self.mock = tk.BooleanVar(value=self.config.mock_telemetry)
        ttk.Checkbutton(form, text="Mock telemetry (simulation only)", variable=self.mock).grid(row=4, column=2, columnspan=3, sticky="w")
        ttk.Label(form, text="A restart applies capture settings. Display mode updates live.").grid(row=5, column=2, columnspan=3, sticky="w", padx=6)
        buttons = ttk.Frame(parent)
        buttons.pack(fill="x", pady=10)
        for text, cmd in (("Launch scrcpy", self.launch_scrcpy), ("Start capture", self.start),
                          ("Stop capture", self.stop), ("Start VR", lambda: self.start_unreal(True)),
                          ("Start desktop Unreal", lambda: self.start_unreal(False)), ("Stop VR", self.stop_unreal)):
            ttk.Button(buttons, text=text, command=cmd).pack(side="left", padx=(0, 6))
        self.status = tk.StringVar(value="Ready - select a source, then start capture")
        ttk.Label(parent, textvariable=self.status, wraplength=1050).pack(anchor="w")
        self.preview = tk.Label(parent, text="No video", bg="#0b1019", fg="white", font=("Segoe UI", 17))
        self.preview.pack(fill="both", expand=True, pady=(8, 4))
        ttk.Label(parent, text="Preview is 10 FPS. Unreal receives the configured rate. Latency is local CPU capture age; camera-to-eye is unknown.").pack(anchor="w")
        self.diagnostics = tk.Text(parent, height=4, state="disabled", wrap="word")
        self.diagnostics.pack(fill="x", pady=4)

    def log(self, message):
        self.diagnostics.configure(state="normal")
        self.diagnostics.insert("end", str(message) + "\n")
        self.diagnostics.see("end")
        self.diagnostics.configure(state="disabled")

    def async_action(self, action, done=None):
        if self.busy:
            self.log("A connection action is running. Wait for its result.")
            return
        self.busy = True
        def worker():
            try:
                self.events.put((done or self.log, action(), None))
            except Exception as exc:
                self.events.put((None, None, str(exc)))
        threading.Thread(target=worker, daemon=True).start()

    def read_config(self):
        data = asdict(self.config)
        for name, var in self.variables.items():
            value = var.get()
            data[name] = int(value) if name in {"width", "height", "fps", "latency_ms"} else float(value) if name == "drop_rate" else value
        data["mock_telemetry"] = self.mock.get()
        return CaptureConfig(**data).validate()

    def discover(self):
        def done(devices):
            self.device_serials = [d.serial for d in devices]
            self.device.configure(values=self.device_serials)
            if len(devices) == 1:
                self.variables["serial"].set(devices[0].serial)
            self.log("; ".join(f"{d.serial}: {d.state} ({d.model})" for d in devices) or "No devices. Enable debugging and authorize this PC; see Docs/SETUP.md.")
        self.async_action(lambda: AndroidConnectionManager(self.config.adb).discover(), done)

    def connect(self):
        endpoint = self.variables["serial"].get()
        self.async_action(lambda: AndroidConnectionManager(self.config.adb).connect(endpoint))

    def pair(self):
        dialog = tk.Toplevel(self.root)
        dialog.title("Pair Android wireless debugging")
        ttk.Label(dialog, text="Phone: Developer options > Wireless debugging > Pair with code.\nPairing port and connection port are different.", padding=10).pack()
        endpoint, code = tk.StringVar(), tk.StringVar()
        ttk.Label(dialog, text="Pairing host:port").pack()
        ttk.Entry(dialog, textvariable=endpoint, width=34).pack()
        ttk.Label(dialog, text="Six digit pairing code").pack()
        ttk.Entry(dialog, textvariable=code, show="*", width=12).pack()
        def submit():
            addr, secret = endpoint.get(), code.get()
            dialog.destroy()
            self.async_action(lambda: AndroidConnectionManager(self.config.adb).pair(addr, secret))
        ttk.Button(dialog, text="Pair", command=submit).pack(pady=10)

    def browse(self):
        path = filedialog.askopenfilename(filetypes=[("MP4 video", "*.mp4"), ("All files", "*.*")])
        if path:
            self.variables["mp4"].set(path)
            self.variables["source"].set("mp4")

    def launch_scrcpy(self):
        self.variables["source"].set("android")
        self.start()  # Supervision/capture share one owned process; no orphan preview process.

    def start(self):
        if self.session:
            self.log("Stop capture before changing its settings.")
            return
        try:
            self.config = self.read_config()
            self.config.save(ROOT / "Saved/last-config.json")
            self.session = SessionManager(self.config)
            self.session.start()
            self.reader = VideoFrameTransport(self.config.mapping, self.config.width, self.config.height)
            self.preview_sequence = None
            self.log("Capture started; reconnects automatically. " + ("SIMULATED source." if self.config.source != "android" else "Android screen; keep DJI Fly visible."))
        except Exception as exc:
            if self.session:
                self.session.stop()
                self.session = None
            messagebox.showerror("Cannot start capture", str(exc), parent=self.root)

    def stop(self):
        if self.reader:
            self.reader.close()
            self.reader = None
        if self.session:
            session = self.session
            def done(_):
                self.session = None
                self.preview.configure(image="", text="Capture stopped - aircraft may still be flying")
                self.photo = None
                self.log("Capture stopped.")
            self.async_action(lambda: session.stop(), done)

    def write_display(self):
        path = ROOT / "Saved/display.json"
        path.parent.mkdir(exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps({"mode": self.mode.get()}), encoding="utf-8")
        temp.replace(path)

    def start_unreal(self, vr):
        try:
            self.write_display()
            self.launcher.start(self.config, vr)
        except Exception as exc:
            messagebox.showerror("Cannot launch Unreal", str(exc), parent=self.root)

    def stop_unreal(self):
        self.async_action(self.launcher.stop)

    def tick(self):
        try:
            while True:
                done, value, error = self.events.get_nowait()
                self.busy = False
                if error:
                    self.log(error)
                elif done:
                    done(value)
        except queue.Empty:
            pass
        if self.session:
            info = self.session.capture.snapshot()
            age = info["frame_age_ms"]
            self.status.set(f"{info['state'].upper()}: {info['message']} | {info['fps']:.1f} FPS | "
                            f"age: {age:.0f} ms | session {info['session_s']:.0f}s" if age is not None else f"{info['state'].upper()}: {info['message']}")
            fresh = info["state"] == "streaming"
            if not fresh:
                self.preview.configure(image="", text=info["message"])
                self.photo = None
            if fresh and self.reader:
                snapshot = self.reader.snapshot(self.preview_sequence)
                if snapshot:
                    h, pixels = snapshot
                    self.preview_sequence = h[8]
                    w, height = h[3:5]
                    # Tk preview deliberately downsamples; this never changes transport FPS.
                    step = max(1, (w+799)//800, (height+399)//400)
                    rgb = bytearray()
                    for y in range(0, height, step):
                        row = pixels[y*w*4:(y+1)*w*4]
                        for x in range(0, w, step):
                            offset = x*4
                            rgb.extend((row[offset+2], row[offset+1], row[offset]))
                    pw, ph = len(range(0, w, step)), len(range(0, height, step))
                    self.photo = tk.PhotoImage(data=f"P6\n{pw} {ph}\n255\n".encode()+rgb, format="PPM")
                    self.preview.configure(image=self.photo, text="")
                    self.preview_count += 1
        if not self.closing:
            self.root.after(100, self.tick)

    def close(self):
        self.closing = True
        if self.reader:
            self.reader.close()
        if self.session:
            self.session.stop()
        self.launcher.stop()
        self.root.destroy()

    def run(self, smoke=False):
        self.tick()
        if smoke:
            self.root.after(100, self.start)
            self.root.after(3500, self.close)
        self.root.mainloop()
        if smoke and self.preview_count < 1:
            raise RuntimeError("UI smoke test did not render any video frames")
        return 0
