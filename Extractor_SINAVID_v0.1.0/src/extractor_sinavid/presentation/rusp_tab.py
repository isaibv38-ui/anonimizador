"""Independent RUSP import and analysis panel for the desktop application."""
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from ..rusp.trajectory import EVENT_COLUMNS, GAP_COLUMNS, TRAJECTORY_COLUMNS, export_rusp_csv, load_rusp


class RuspTab:
    def __init__(self, tabs, pool):
        self.frame = ttk.Frame(tabs)
        self.pool = pool
        self.analysis = None
        self.tables = {}
        tabs.add(self.frame, text="RUSP")
        toolbar = ttk.Frame(self.frame, padding=8)
        toolbar.pack(fill="x")
        self.load_button = ttk.Button(toolbar, text="Cargar RUSP (CSV / Excel)", command=self.open)
        self.load_button.pack(side="left")
        self.status = tk.StringVar(master=self.frame, value="Un expediente por archivo. Desfase: -15 días naturales.")
        ttk.Label(toolbar, textvariable=self.status).pack(side="left", padx=8)
        self.notebook = ttk.Notebook(self.frame)
        self.notebook.pack(fill="both", expand=True, padx=8, pady=6)
        for attr, title, columns in (
            ("trajectory", "Trayectoria RUSP", TRAJECTORY_COLUMNS),
            ("events", "Movimientos administrativos", EVENT_COLUMNS),
            ("gaps", "Intervalos sin reporte", GAP_COLUMNS),
        ):
            self._add_table(attr, title, columns)

    def _add_table(self, attr, title, columns):
        frame = ttk.Frame(self.notebook)
        self.notebook.add(frame, text=title)
        button = ttk.Button(frame, text="Exportar CSV", state="disabled", command=lambda: self.save(attr))
        button.grid(row=0, column=0, sticky="w", padx=6, pady=6)
        table = ttk.Treeview(frame, columns=columns, show="headings")
        for key in columns:
            table.heading(key, text=key.replace("_", " ").capitalize())
            table.column(key, width=260 if key in ("institucion", "nombre_puesto", "ur_reportada", "observaciones", "estado") else 140, stretch=False)
        vertical = ttk.Scrollbar(frame, orient="vertical", command=table.yview)
        horizontal = ttk.Scrollbar(frame, orient="horizontal", command=table.xview)
        table.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        table.grid(row=1, column=0, sticky="nsew")
        vertical.grid(row=1, column=1, sticky="ns")
        horizontal.grid(row=2, column=0, sticky="ew")
        frame.rowconfigure(1, weight=1)
        frame.columnconfigure(0, weight=1)
        self.tables[attr] = (table, button)

    def open(self):
        path = filedialog.askopenfilename(title="Cargar historial RUSP", filetypes=[("RUSP tabular", "*.csv *.xlsx *.xls")])
        if path:
            self.load(Path(path))

    def load(self, path):
        self.analysis = None
        self.load_button.configure(state="disabled")
        for table, button in self.tables.values():
            table.delete(*table.get_children())
            button.configure(state="disabled")
        self.status.set(f"Procesando {path.name}...")
        future = self.pool.submit(load_rusp, path)
        self.frame.after(100, lambda: self.poll(future))

    def poll(self, future):
        if not future.done():
            self.frame.after(100, lambda: self.poll(future))
            return
        self.load_button.configure(state="normal")
        try:
            analysis = future.result()
        except Exception as exc:
            self.status.set("No se pudo procesar el RUSP.")
            messagebox.showerror("RUSP", str(exc))
            return
        self.analysis = analysis
        for attr, (table, button) in self.tables.items():
            data = getattr(analysis, attr)
            for values in data.itertuples(index=False, name=None):
                table.insert("", "end", values=tuple("" if v is None else str(v) for v in values))
            button.configure(state="disabled" if data.empty else "normal")
        self.notebook.select(0)
        self.status.set(f"{len(analysis.trajectory)} tramos | {len(analysis.events)} movimientos | {len(analysis.gaps)} huecos sin reporte")

    def save(self, attr):
        if self.analysis is None:
            return
        data = getattr(self.analysis, attr)
        if data.empty:
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv", initialfile=f"rusp_{attr}.csv", filetypes=[("CSV", "*.csv")])
        if path:
            try:
                export_rusp_csv(data, Path(path))
            except (OSError, ValueError) as exc:
                messagebox.showerror("RUSP", str(exc))
