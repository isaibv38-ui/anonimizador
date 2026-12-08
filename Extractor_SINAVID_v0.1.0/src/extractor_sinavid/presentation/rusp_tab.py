"""Desktop display of the original RUSP output and closing metadata."""
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from ..rusp.formatting import cells
from ..rusp.trajectory import OUTPUT_HEADERS, export_rusp_csv, load_rusp


class RuspTab:
    def __init__(self, tabs, pool):
        self.frame = ttk.Frame(tabs)
        self.pool = pool
        self.result = None
        tabs.add(self.frame, text="RUSP")
        toolbar = ttk.Frame(self.frame, padding=8)
        toolbar.pack(fill="x")
        self.load_button = ttk.Button(toolbar, text="Cargar RUSP (CSV / Excel)", command=self.open)
        self.load_button.pack(side="left")
        self.save_button = ttk.Button(toolbar, text="Exportar CSV", state="disabled", command=self.save)
        self.save_button.pack(side="left", padx=8)
        self.status = tk.StringVar(master=self.frame, value="Cargue el historial RUSP.")
        ttk.Label(self.frame, textvariable=self.status, padding=8).pack(fill="x")
        body = ttk.Frame(self.frame)
        body.pack(fill="both", expand=True, padx=8, pady=6)
        columns = tuple(f"c{i}" for i in range(len(OUTPUT_HEADERS)))
        self.table = ttk.Treeview(body, columns=columns, show="headings")
        for key, label, width in zip(columns, OUTPUT_HEADERS, (90, 240, 280, 110, 110, 120, 90, 440, 240, 130, 160, 200, 200)):
            self.table.heading(key, text=label)
            self.table.column(key, width=width, stretch=False, anchor="e" if label == "Sueldo" else "w")
        vertical = ttk.Scrollbar(body, orient="vertical", command=self.table.yview)
        horizontal = ttk.Scrollbar(body, orient="horizontal", command=self.table.xview)
        self.table.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.table.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)

    def open(self):
        path = filedialog.askopenfilename(title="Cargar historial RUSP", filetypes=[("RUSP tabular", "*.csv *.xlsx *.xls")])
        if path:
            self.load(Path(path))

    def load(self, path):
        self.result = None
        callback = getattr(self, "on_source_change", None)
        if callback is not None:
            callback()
        self.load_button.configure(state="disabled")
        self.save_button.configure(state="disabled")
        self.table.delete(*self.table.get_children())
        self.status.set(f"Procesando {path.name}...")
        future = self.pool.submit(load_rusp, path)
        self.frame.after(100, lambda: self.poll(future))

    def poll(self, future):
        if not future.done():
            self.frame.after(100, lambda: self.poll(future))
            return
        self.load_button.configure(state="normal")
        try:
            result = future.result()
        except Exception as exc:
            self.status.set("No se pudo procesar el RUSP.")
            messagebox.showerror("RUSP", str(exc))
            return
        self.result = result
        for row in result.rows:
            self.table.insert("", "end", values=cells(row))
        self.save_button.configure(state="normal" if result.rows else "disabled")
        self.status.set(f"{len(result.rows)} registros consolidados | {result.invalid_rows} filas omitidas")

    def save(self):
        if self.result is None or not self.result.rows:
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv", initialfile="rusp_trajectory.csv", filetypes=[("CSV", "*.csv")])
        if path:
            try:
                export_rusp_csv(self.result.rows, Path(path))
            except (OSError, ValueError) as exc:
                messagebox.showerror("RUSP", str(exc))
