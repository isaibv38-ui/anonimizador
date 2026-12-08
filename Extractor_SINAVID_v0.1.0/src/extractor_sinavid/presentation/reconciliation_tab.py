"""Desktop review and export; input snapshots are invalidated on source changes."""
import tkinter as tk
from datetime import date
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from ..reconciliation import reconcile_documents
from ..reconciliation.export import TABLES, display, export_table
from ..reconciliation.normalization import read_equivalences, read_pef


class ReconciliationTab:
    def __init__(self, tabs, pool, get_sources):
        self.frame = ttk.Frame(tabs)
        tabs.add(self.frame, text="Trayectoria consolidada")
        self.pool, self.get_sources = pool, get_sources
        self.result, self.generation = None, 0
        self.equivalences, self.pef, self.reviews = (), (), {}
        options = ttk.Frame(self.frame, padding=8)
        options.pack(fill="x")
        self.cutoff = tk.StringVar(master=self.frame)
        self.manual = tk.BooleanVar(master=self.frame, value=False)
        ttk.Label(options, text="Corte SINAVID (AAAA-MM-DD, requerido si abierto):").grid(row=0, column=0, sticky="w")
        ttk.Entry(options, textvariable=self.cutoff, width=13).grid(row=0, column=1, sticky="w", padx=5)
        ttk.Checkbutton(options, text="Verifiqué que ambos documentos son de la misma persona", variable=self.manual).grid(row=1, column=0, columnspan=3, sticky="w")
        ttk.Button(options, text="Cargar equivalencias aprobadas", command=self.load_equivalences).grid(row=2, column=0, sticky="w")
        ttk.Button(options, text="Cargar catálogo PEF (opcional)", command=self.load_pef).grid(row=2, column=1, columnspan=2, sticky="w")
        self.generate_button = ttk.Button(options, text="Generar trayectoria", command=self.generate)
        self.generate_button.grid(row=3, column=0, sticky="w", pady=5)
        self.catalog_status = tk.StringVar(master=self.frame, value="Equivalencias aprobadas: 0 | PEF: no cargado")
        ttk.Label(options, textvariable=self.catalog_status).grid(row=3, column=1, columnspan=2, sticky="w")
        self.status = tk.StringVar(master=self.frame, value="Cargue SINAVID y RUSP en sus pestañas.")
        ttk.Label(self.frame, textvariable=self.status, padding=6, wraplength=900).pack(fill="x")
        self.notebook = ttk.Notebook(self.frame)
        self.notebook.pack(fill="both", expand=True, padx=8, pady=6)
        self.tables = {}
        for key, title in (("rows", "Trayectoria"), ("issues", "Discrepancias y revisión"), ("evidence", "Evidencia de origen")):
            self.add_table(key, title)
        self.cutoff.trace_add("write", lambda *_: self.invalidate())
        self.manual.trace_add("write", lambda *_: self.invalidate())

    def add_table(self, key, title):
        frame = ttk.Frame(self.notebook)
        self.notebook.add(frame, text=title)
        bar = ttk.Frame(frame)
        bar.grid(row=0, column=0, sticky="w", pady=4)
        button = ttk.Button(bar, text="Exportar CSV", state="disabled", command=lambda: self.save(key))
        button.pack(side="left")
        if key == "issues":
            ttk.Button(bar, text="Anotar revisión", command=self.review).pack(side="left", padx=5)
        headers = TABLES[key] + (("revision_manual",) if key == "issues" else ())
        columns = tuple(f"c{i}" for i in range(len(headers)))
        table = ttk.Treeview(frame, columns=columns, show="headings", selectmode="browse")
        for col, label in zip(columns, headers):
            table.heading(col, text=label)
            width = 440 if label in ("Observaciones", "detalle", "revision_manual", "notas_fuente") else 240 if label in ("Emp-Inst", "Puesto", "institucion", "puesto", "ur_reportada", "pagaduria_o_ur") else 130
            table.column(col, width=width, stretch=False)
        y = ttk.Scrollbar(frame, orient="vertical", command=table.yview)
        x = ttk.Scrollbar(frame, orient="horizontal", command=table.xview)
        table.configure(yscrollcommand=y.set, xscrollcommand=x.set)
        table.grid(row=1, column=0, sticky="nsew")
        y.grid(row=1, column=1, sticky="ns")
        x.grid(row=2, column=0, sticky="ew")
        frame.rowconfigure(1, weight=1)
        frame.columnconfigure(0, weight=1)
        self.tables[key] = table, button

    def invalidate(self):
        self.generation += 1
        self.result, self.reviews = None, {}
        for table, button in self.tables.values():
            table.delete(*table.get_children())
            button.configure(state="disabled")
        self.generate_button.configure(state="normal")
        self.status.set("Fuentes u opciones modificadas; genere nuevamente la trayectoria.")

    def source_changed(self, *, sinavid=False):
        self.manual.set(False)
        if sinavid:
            self.cutoff.set("")
        self.invalidate()

    def _load_catalog(self, reader, attr):
        path = filedialog.askopenfilename(filetypes=[("Catálogo JSON", "*.json")])
        if not path:
            return
        try:
            value = reader(Path(path))
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            messagebox.showerror("Conciliación", f"Catálogo inválido: {exc}")
            return
        setattr(self, attr, value)
        self.catalog_status.set(f"Equivalencias aprobadas: {len(self.equivalences)} | PEF: {len(self.pef)} tramos")
        self.invalidate()

    def load_equivalences(self):
        self._load_catalog(read_equivalences, "equivalences")

    def load_pef(self):
        self._load_catalog(read_pef, "pef")

    def generate(self):
        s, r, positions = self.get_sources()
        if s is None or r is None or not r.source_rows:
            messagebox.showerror("Conciliación", "Cargue primero los dos documentos originales.")
            return
        try:
            cutoff = date.fromisoformat(self.cutoff.get().strip()) if self.cutoff.get().strip() else None
        except ValueError:
            messagebox.showerror("Conciliación", "Use AAAA-MM-DD para el corte SINAVID.")
            return
        self.invalidate()
        token = self.generation
        self.generate_button.configure(state="disabled")
        self.status.set("Conciliando evidencia de ambas fuentes...")
        future = self.pool.submit(reconcile_documents, s, r.source_rows, cutoff=cutoff, manual=self.manual.get(),
                                  equivalences=self.equivalences, pef=self.pef, positions_frame=positions)
        self.frame.after(100, lambda: self.poll(future, token))

    def poll(self, future, token):
        if token != self.generation:
            return
        if not future.done():
            self.frame.after(100, lambda: self.poll(future, token))
            return
        self.generate_button.configure(state="normal")
        try:
            result = future.result()
        except Exception as exc:
            self.status.set("No se pudo conciliar. Revise la identidad, fechas y fuentes.")
            messagebox.showerror("Conciliación", str(exc))
            return
        self.result = result
        for key, (table, button) in self.tables.items():
            data = getattr(result, key)
            for i, row in enumerate(data):
                table.insert("", "end", iid=str(i), values=display((*row, "") if key == "issues" else row))
            button.configure(state="normal" if data else "disabled")
        self.notebook.select(0)
        self.status.set(f"{len(result.rows)} tramos | {len(result.issues)} observaciones | {len(result.evidence)} vínculos | {result.identity}. A/B no confirman nombramiento.")

    def review(self):
        table, _ = self.tables["issues"]
        if self.result is None or not table.selection():
            return
        index = int(table.selection()[0])
        note = simpledialog.askstring("Revisión manual", "Anote la evidencia revisada y la decisión. No cambia la clasificación automática.", initialvalue=self.reviews.get(index, ""), parent=self.frame)
        if note is not None:
            self.reviews[index] = note
            table.item(str(index), values=display((*self.result.issues[index], note)))

    def save(self, key):
        if self.result is None:
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv", initialfile=f"conciliacion_{key}.csv", filetypes=[("CSV", "*.csv")])
        if path:
            try:
                export_table(self.result, key, Path(path), self.reviews)
            except (OSError, ValueError) as exc:
                messagebox.showerror("Conciliación", str(exc))
