#!/usr/bin/env python3
"""Cross-platform GUI for download_sra.py (tkinter)."""

import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk


def resource_path(relative: str) -> str:
    """Return absolute path to sibling file."""
    base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, relative)


class SraDownloaderGUI:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Universal SRA Downloader")
        self.root.geometry("720x640")
        self.root.minsize(640, 520)

        # Style
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TFrame", padding=4)
        style.configure("TLabel", padding=2)
        style.configure("TButton", padding=4)
        style.configure("TEntry", padding=4)

        self.process: subprocess.Popen | None = None
        self.reader_thread: threading.Thread | None = None
        self.log_queue: queue.Queue[str] = queue.Queue()

        self.create_widgets()
        self.poll_queue()

    # ------------------------------------------------------------------
    # Widgets
    # ------------------------------------------------------------------
    def create_widgets(self):
        # ===== Accession frame =====
        acc_frame = ttk.LabelFrame(self.root, text="Accession")
        acc_frame.pack(fill=tk.X, padx=8, pady=4)

        self.acc_type = tk.StringVar(value="project")
        ttk.Radiobutton(acc_frame, text="Project", variable=self.acc_type, value="project").grid(row=0, column=0, sticky=tk.W)
        ttk.Radiobutton(acc_frame, text="Study", variable=self.acc_type, value="study").grid(row=0, column=1, sticky=tk.W)
        ttk.Radiobutton(acc_frame, text="Sample", variable=self.acc_type, value="sample").grid(row=0, column=2, sticky=tk.W)
        ttk.Radiobutton(acc_frame, text="Run List", variable=self.acc_type, value="runlist").grid(row=0, column=3, sticky=tk.W)

        ttk.Label(acc_frame, text="Value:").grid(row=1, column=0, sticky=tk.W, pady=(6, 0))
        self.acc_entry = ttk.Entry(acc_frame)
        self.acc_entry.grid(row=1, column=1, columnspan=3, sticky=tk.EW, pady=(6, 0))
        acc_frame.columnconfigure(3, weight=1)

        # ===== Options frame =====
        opts_frame = ttk.LabelFrame(self.root, text="Options")
        opts_frame.pack(fill=tk.X, padx=8, pady=4)

        # Row 0
        ttk.Label(opts_frame, text="Database:").grid(row=0, column=0, sticky=tk.W)
        self.database = ttk.Combobox(opts_frame, values=["ena", "ncbi"], width=10, state="readonly")
        self.database.set("ena")
        self.database.grid(row=0, column=1, sticky=tk.W, padx=(0, 12))

        ttk.Label(opts_frame, text="Source:").grid(row=0, column=2, sticky=tk.W)
        self.source = ttk.Combobox(opts_frame, values=["fastq", "submitted"], width=12, state="readonly")
        self.source.set("fastq")
        self.source.grid(row=0, column=3, sticky=tk.W)

        # Row 1
        ttk.Label(opts_frame, text="Out Dir:").grid(row=1, column=0, sticky=tk.W, pady=(6, 0))
        self.outdir = ttk.Entry(opts_frame)
        self.outdir.insert(0, "fastq")
        self.outdir.grid(row=1, column=1, columnspan=2, sticky=tk.EW, pady=(6, 0))
        ttk.Button(opts_frame, text="Browse", command=self.browse_outdir).grid(row=1, column=3, sticky=tk.W, padx=(4, 0), pady=(6, 0))

        ttk.Label(opts_frame, text="Manifest Dir:").grid(row=2, column=0, sticky=tk.W, pady=(4, 0))
        self.manifestdir = ttk.Entry(opts_frame)
        self.manifestdir.insert(0, "sra_manifests")
        self.manifestdir.grid(row=2, column=1, columnspan=2, sticky=tk.EW, pady=(4, 0))

        # Row 3
        ttk.Label(opts_frame, text="Parallel:").grid(row=3, column=0, sticky=tk.W, pady=(4, 0))
        self.parallel = ttk.Spinbox(opts_frame, from_=1, to=64, width=8)
        self.parallel.set(4)
        self.parallel.grid(row=3, column=1, sticky=tk.W, pady=(4, 0))

        ttk.Label(opts_frame, text="Connections:").grid(row=3, column=2, sticky=tk.W, pady=(4, 0))
        self.connections = ttk.Spinbox(opts_frame, from_=1, to=64, width=8)
        self.connections.set(8)
        self.connections.grid(row=3, column=3, sticky=tk.W, pady=(4, 0))

        # Row 4
        ttk.Label(opts_frame, text="Proxy:").grid(row=4, column=0, sticky=tk.W, pady=(4, 0))
        self.proxy = ttk.Entry(opts_frame)
        self.proxy.grid(row=4, column=1, columnspan=3, sticky=tk.EW, pady=(4, 0))

        opts_frame.columnconfigure(1, weight=1)
        opts_frame.columnconfigure(2, weight=1)

        # ===== Checkboxes =====
        chk_frame = ttk.Frame(self.root)
        chk_frame.pack(fill=tk.X, padx=8, pady=2)

        self.meta_only = tk.BooleanVar(value=False)
        self.skip_existing = tk.BooleanVar(value=False)
        self.verify_md5 = tk.BooleanVar(value=False)
        self.use_curl = tk.BooleanVar(value=False)

        ttk.Checkbutton(chk_frame, text="Metadata Only", variable=self.meta_only).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Checkbutton(chk_frame, text="Skip Existing", variable=self.skip_existing).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Checkbutton(chk_frame, text="Verify MD5", variable=self.verify_md5).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Checkbutton(chk_frame, text="Use curl", variable=self.use_curl).pack(side=tk.LEFT, padx=(0, 8))

        # ===== Aria2c path =====
        aria_frame = ttk.Frame(self.root)
        aria_frame.pack(fill=tk.X, padx=8, pady=2)
        ttk.Label(aria_frame, text="aria2c path (optional):").pack(side=tk.LEFT)
        self.aria2c = ttk.Entry(aria_frame)
        self.aria2c.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 0))
        ttk.Button(aria_frame, text="Browse", command=self.browse_aria2c).pack(side=tk.LEFT, padx=(4, 0))

        # ===== Buttons =====
        btn_frame = ttk.Frame(self.root)
        btn_frame.pack(fill=tk.X, padx=8, pady=6)
        self.run_btn = ttk.Button(btn_frame, text="Run", command=self.start_run)
        self.run_btn.pack(side=tk.LEFT, padx=(0, 6))
        self.stop_btn = ttk.Button(btn_frame, text="Stop", command=self.stop_run, state=tk.DISABLED)
        self.stop_btn.pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(btn_frame, text="Clear Log", command=self.clear_log).pack(side=tk.LEFT)

        # ===== Log =====
        log_frame = ttk.LabelFrame(self.root, text="Log")
        log_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

        self.log = scrolledtext.ScrolledText(log_frame, wrap=tk.WORD, height=10, state=tk.DISABLED)
        self.log.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
        self.log.tag_configure("stderr", foreground="red")

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def browse_outdir(self):
        d = filedialog.askdirectory()
        if d:
            self.outdir.delete(0, tk.END)
            self.outdir.insert(0, d)

    def browse_aria2c(self):
        f = filedialog.askopenfilename(title="Select aria2c executable")
        if f:
            self.aria2c.delete(0, tk.END)
            self.aria2c.insert(0, f)

    def clear_log(self):
        self.log.configure(state=tk.NORMAL)
        self.log.delete(1.0, tk.END)
        self.log.configure(state=tk.DISABLED)

    def write_log(self, text: str, tag: str = ""):
        self.log.configure(state=tk.NORMAL)
        self.log.insert(tk.END, text, tag)
        self.log.see(tk.END)
        self.log.configure(state=tk.DISABLED)

    # ------------------------------------------------------------------
    # Run logic
    # ------------------------------------------------------------------
    def start_run(self):
        acc = self.acc_entry.get().strip()
        if not acc:
            messagebox.showwarning("Input Error", "Please enter an accession value.")
            return

        atype = self.acc_type.get()
        args = [sys.executable, resource_path("download_sra.py")]

        if atype == "project":
            args += ["--project", acc]
        elif atype == "study":
            args += ["--study", acc]
        elif atype == "sample":
            args += ["--sample", acc]
        else:
            args += ["--runlist", acc]

        args += ["--database", self.database.get()]
        args += ["--source", self.source.get()]
        args += ["--outdir", self.outdir.get().strip()]
        args += ["--manifestdir", self.manifestdir.get().strip()]
        args += ["--parallel", self.parallel.get()]
        args += ["--connections", self.connections.get()]

        proxy = self.proxy.get().strip()
        if proxy:
            args += ["--proxy", proxy]
        if self.meta_only.get():
            args.append("--metadata-only")
        if self.skip_existing.get():
            args.append("--skip-existing")
        if self.verify_md5.get():
            args.append("--verify-md5")
        if self.use_curl.get():
            args.append("--use-curl")

        aria = self.aria2c.get().strip()
        if aria:
            args += ["--aria2c-path", aria]

        self.write_log(f">>> {' '.join(args)}\n")
        self.run_btn.configure(state=tk.DISABLED)
        self.stop_btn.configure(state=tk.NORMAL)

        self.process = subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            encoding="utf-8",
            errors="replace",
        )

        self.reader_thread = threading.Thread(target=self._reader, daemon=True)
        self.reader_thread.start()

    def _reader(self):
        if self.process is None:
            return
        try:
            for line in self.process.stdout:
                self.log_queue.put(line)
        except Exception as e:
            self.log_queue.put(f"Reader thread error: {e}\n")
        finally:
            self.log_queue.put(None)  # sentinel

    def poll_queue(self):
        alive = False
        try:
            while True:
                line = self.log_queue.get_nowait()
                if line is None:
                    break
                alive = True
                self.write_log(line)
        except queue.Empty:
            pass

        if alive and self.process is not None and self.process.poll() is not None:
            rc = self.process.returncode
            self.write_log(f"\n>>> Process exited with code {rc}\n")
            self.run_btn.configure(state=tk.NORMAL)
            self.stop_btn.configure(state=tk.DISABLED)
            self.process = None

        self.root.after(100, self.poll_queue)

    def stop_run(self):
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            self.write_log("\n>>> Termination requested.\n")
        self.run_btn.configure(state=tk.NORMAL)
        self.stop_btn.configure(state=tk.DISABLED)


def main():
    root = tk.Tk()
    app = SraDownloaderGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
