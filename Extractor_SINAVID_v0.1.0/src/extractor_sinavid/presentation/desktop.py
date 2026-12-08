import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from .. import __version__
from .rusp_tab import RuspTab
from .reconciliation_tab import ReconciliationTab
from ..bootstrap import build_extractor
from ..infrastructure.export import export_json
from ..sinavid.table import TABLE_COLUMNS, display_rows, export_table_csv, periods_to_frame
from ..sinavid.movements import (
    DISPLAY_MOVEMENT_COLUMNS, display_movement_rows,
    export_movements_csv, movements_to_frame,
)
from ..sinavid.positions import (
    GAP_COLUMNS, POSITION_COLUMNS, analyze_positions,
    display_analysis_rows, export_analysis_csv,
)


class Desktop:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.result = None
        self.frame = None
        self.movements_frame = None
        self.positions_frame = None
        self.gaps_frame = None
        self.source_path = None
        self.pool = ThreadPoolExecutor(max_workers=1)
        root.title(f"Extractor SINAVID | {__version__}")
        root.geometry("980x660")
        root.minsize(700, 450)
        toolbar = ttk.Frame(root, padding=12)
        toolbar.pack(fill="x")
        self.open_btn = ttk.Button(toolbar, text="Cargar PDF SINAVID", command=self.open)
        self.open_btn.pack(side="left")
        self.json_btn = ttk.Button(toolbar, text="Importar JSON", command=self.open_json)
        self.json_btn.pack(side="left", padx=8)
        self.save_btn = ttk.Button(toolbar, text="Exportar JSON", command=self.save, state="disabled")
        self.save_btn.pack(side="left", padx=8)
        self.csv_btn = ttk.Button(toolbar, text="Exportar tabla CSV", command=self.save_table, state="disabled")
        self.csv_btn.pack(side="left")
        self.moves_csv_btn = ttk.Button(
            toolbar, text="Exportar movimientos CSV", command=self.save_movements, state="disabled"
        )
        self.moves_csv_btn.pack(side="left", padx=8)
        self.status = tk.StringVar(value="Carga un PDF SINAVID para generar automáticamente la tabla del historial.")
        ttk.Label(root, textvariable=self.status, padding=10).pack(fill="x")
        self.tabs = ttk.Notebook(root)
        self.tabs.pack(fill="both", expand=True, padx=12, pady=8)
        self.table_tab = ttk.Frame(self.tabs)
        self.tabs.add(self.table_tab, text="Historial de cotización")
        columns = TABLE_COLUMNS
        self.table = ttk.Treeview(self.table_tab, columns=columns, show="headings")
        for key, label, width in zip(
            columns,
            ("Institución", "Pagaduría", "Fecha de inicio", "Fecha de término", "Sueldo básico"),
            (300, 240, 130, 130, 130),
        ):
            self.table.heading(key, text=label)
            self.table.column(key, width=width, minwidth=100,
                              anchor="e" if key == "sueldo_basico" else "w")
        vertical = ttk.Scrollbar(self.table_tab, orient="vertical", command=self.table.yview)
        horizontal = ttk.Scrollbar(self.table_tab, orient="horizontal", command=self.table.xview)
        self.table.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.table.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        self.table_tab.rowconfigure(0, weight=1)
        self.table_tab.columnconfigure(0, weight=1)
        self.moves_tab = ttk.Frame(self.tabs)
        self.tabs.add(self.moves_tab, text="Movimientos detectados")
        self.moves_table = ttk.Treeview(
            self.moves_tab, columns=DISPLAY_MOVEMENT_COLUMNS, show="headings"
        )
        movement_labels = (
            "Fecha", "Evento(s)", "Variación sueldo", "Días sin cotización",
            "¿Revisar puesto?", "Institución", "Pagaduría", "Motivos / evidencia",
        )
        movement_widths = (110, 280, 120, 125, 120, 250, 220, 530)
        for key, label, width in zip(DISPLAY_MOVEMENT_COLUMNS, movement_labels, movement_widths):
            self.moves_table.heading(key, text=label)
            self.moves_table.column(key, width=width, minwidth=85, anchor="w")
        moves_y = ttk.Scrollbar(self.moves_tab, orient="vertical", command=self.moves_table.yview)
        moves_x = ttk.Scrollbar(self.moves_tab, orient="horizontal", command=self.moves_table.xview)
        self.moves_table.configure(yscrollcommand=moves_y.set, xscrollcommand=moves_x.set)
        self.moves_table.grid(row=0, column=0, sticky="nsew")
        moves_y.grid(row=0, column=1, sticky="ns")
        moves_x.grid(row=1, column=0, sticky="ew")
        self.moves_tab.rowconfigure(0, weight=1)
        self.moves_tab.columnconfigure(0, weight=1)
        self.positions_table, self.positions_csv_btn = self.analysis_tab(
            "Posibles puestos", POSITION_COLUMNS,
            ("ID", "Institución", "Pagaduría", "Inicio", "Término", "Motivo del inicio",
             "Sueldo inicial", "Sueldo final", "Variación inicial", "Días sin cotización en pagaduría",
             "Registros", "Páginas", "Observaciones"),
            (50, 230, 240, 110, 110, 340, 120, 120, 125, 190, 90, 100, 450),
            "Exportar posibles puestos CSV", self.save_positions,
        )
        self.gaps_table, self.gaps_csv_btn = self.analysis_tab(
            "Intervalos sin cotización", GAP_COLUMNS,
            ("Alcance", "Institución", "Pagaduría", "Inicio", "Término",
             "Días del intervalo", "Días sin cotización global"),
            (110, 230, 240, 110, 110, 130, 185),
            "Exportar intervalos CSV", self.save_gaps,
        )
        self.rusp = RuspTab(self.tabs, self.pool)
        self.reconciliation = ReconciliationTab(
            self.tabs, self.pool, lambda: (self.result, self.rusp.result, self.positions_frame)
        )
        self.rusp.on_source_change = self.reconciliation.source_changed
        self.raw = self.text_tab(self.tabs, "Texto original")
        self.warnings = self.text_tab(self.tabs, "Advertencias")
        root.protocol("WM_DELETE_WINDOW", self.close)

    def analysis_tab(self, title, columns, labels, widths, button_text, command):
        frame = ttk.Frame(self.tabs)
        self.tabs.add(frame, text=title)
        button = ttk.Button(frame, text=button_text, command=command, state="disabled")
        button.grid(row=0, column=0, sticky="w", padx=6, pady=6)
        table = ttk.Treeview(frame, columns=columns, show="headings")
        for key, label, width in zip(columns, labels, widths):
            table.heading(key, text=label)
            table.column(key, width=width, minwidth=50, anchor="w", stretch=False)
        vertical = ttk.Scrollbar(frame, orient="vertical", command=table.yview)
        horizontal = ttk.Scrollbar(frame, orient="horizontal", command=table.xview)
        table.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        table.grid(row=1, column=0, sticky="nsew")
        vertical.grid(row=1, column=1, sticky="ns")
        horizontal.grid(row=2, column=0, sticky="ew")
        frame.rowconfigure(1, weight=1)
        frame.columnconfigure(0, weight=1)
        return table, button

    def _clear_position_analysis(self):
        self.positions_frame = None
        self.gaps_frame = None
        for table_name, button_name in (
            ("positions_table", "positions_csv_btn"), ("gaps_table", "gaps_csv_btn")
        ):
            table = getattr(self, table_name, None)
            button = getattr(self, button_name, None)
            if table is not None:
                table.delete(*table.get_children())
            if button is not None:
                button.configure(state="disabled")

    def _populate_position_analysis(self, periods):
        self._clear_position_analysis()
        try:
            positions, gaps = analyze_positions(periods)
            position_rows = display_analysis_rows(positions)
            gap_rows = display_analysis_rows(gaps)
        except Exception as exc:
            # A new analysis must not prevent reviewing/exporting the original history.
            return f"No se pudo generar el análisis de posibles puestos: {exc}"
        self.positions_frame, self.gaps_frame = positions, gaps
        for name, frame, rows in (("positions", positions, position_rows), ("gaps", gaps, gap_rows)):
            table = getattr(self, f"{name}_table", None)
            button = getattr(self, f"{name}_csv_btn", None)
            if table is not None:
                for values in rows:
                    table.insert("", "end", values=values)
            if button is not None:
                button.configure(state="disabled" if frame.empty else "normal")
        return None

    def text_tab(self, tabs, title):
        frame = ttk.Frame(tabs)
        tabs.add(frame, text=title)
        text = tk.Text(frame, wrap="word", state="disabled")
        scroll = ttk.Scrollbar(frame, command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        text.pack(fill="both", expand=True)
        return text

    @staticmethod
    def replace(widget, text):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        widget.configure(state="disabled")

    def open(self):
        path = filedialog.askopenfilename(
            title="Cargar PDF SINAVID", filetypes=[("PDF SINAVID", "*.pdf")]
        )
        if path:
            self.load_document(Path(path))

    def open_json(self):
        path = filedialog.askopenfilename(
            title="Importar JSON de extracción", filetypes=[("JSON de extracción", "*.json")]
        )
        if path:
            self.load_document(Path(path))

    def load_document(self, path: Path):
        """Read the selected source and prepare the table without intermediate dialogs."""
        path = Path(path)
        self.source_path = path
        self.result = None
        if hasattr(self, "reconciliation"):
            self.reconciliation.source_changed(sinavid=True)
        self.frame = None
        self.movements_frame = None
        self._clear_position_analysis()
        self.table.delete(*self.table.get_children())
        if hasattr(self, "moves_table"):
            self.moves_table.delete(*self.moves_table.get_children())
        self.replace(self.raw, "")
        self.replace(self.warnings, "")
        self.open_btn.configure(state="disabled")
        self.json_btn.configure(state="disabled")
        self.save_btn.configure(state="disabled")
        self.csv_btn.configure(state="disabled")
        if hasattr(self, "moves_csv_btn"):
            self.moves_csv_btn.configure(state="disabled")
        self.status.set(f"Procesando {path.name} para generar la tabla...")
        future = self.pool.submit(lambda: build_extractor().run(path))
        self.root.after(100, lambda: self.poll(future))

    def poll(self, future):
        if not future.done():
            self.root.after(100, lambda: self.poll(future))
            return
        self.open_btn.configure(state="normal")
        self.json_btn.configure(state="normal")
        try:
            result = future.result()
            frame = periods_to_frame(result.periods, result.warnings)
            rows = display_rows(frame)
            movements_frame = movements_to_frame(result.periods)
            movement_rows = display_movement_rows(movements_frame)
        except Exception as exc:
            self.result = None
            self.frame = None
            self.movements_frame = None
            self._clear_position_analysis()
            if hasattr(self, "moves_csv_btn"):
                self.moves_csv_btn.configure(state="disabled")
            self.save_btn.configure(state="disabled")
            self.csv_btn.configure(state="disabled")
            self.status.set("No se pudo procesar el documento.")
            messagebox.showerror("Error", str(exc))
            return
        self.result = result
        self.frame = frame
        self.movements_frame = movements_frame
        if hasattr(self, "moves_table"):
            self.moves_table.delete(*self.moves_table.get_children())
            for values in movement_rows:
                self.moves_table.insert("", "end", values=values)
        for values in rows:
            self.table.insert("", "end", values=values)
        self.replace(self.raw, "\n\n".join(f"--- Pagina {p.number} | OCR: {p.used_ocr} ---\n{p.text}" for p in self.result.pages))
        analysis_warning = self._populate_position_analysis(result.periods)
        warnings = list(self.result.warnings)
        if analysis_warning:
            warnings.append(analysis_warning)
        self.replace(self.warnings, "\n".join(warnings))
        self.tabs.select(self.table_tab)
        filename = self.source_path.name if self.source_path else (result.source_filename or "Documento")
        self.status.set(f"{filename} | {len(self.result.pages)} páginas | {len(frame)} filas de cotización | {len(warnings)} advertencias")
        self.save_btn.configure(state="normal")
        self.csv_btn.configure(state="normal" if not frame.empty else "disabled")
        if hasattr(self, "moves_csv_btn"):
            self.moves_csv_btn.configure(state="normal" if not movements_frame.empty else "disabled")

    def save(self):
        path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON", "*.json")])
        if path and self.result is not None:
            try:
                export_json(self.result, Path(path))
            except (OSError, ValueError) as exc:
                messagebox.showerror("Error de exportación", str(exc))

    def save_table(self):
        if self.frame is None or self.frame.empty:
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".csv", initialfile="historial_sinavid.csv",
            filetypes=[("Tabla CSV", "*.csv")],
        )
        if path:
            try:
                export_table_csv(self.frame, Path(path))
            except (OSError, ValueError) as exc:
                messagebox.showerror("Error de exportación", str(exc))
                return
            self.status.set(f"Tabla CSV exportada: {Path(path).name}")

    def save_movements(self):
        """Export movement candidates separately from the unchanged history CSV."""
        frame = getattr(self, "movements_frame", None)
        if frame is None or frame.empty:
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".csv", initialfile="movimientos_sinavid.csv",
            filetypes=[("Tabla CSV", "*.csv")],
        )
        if path:
            try:
                export_movements_csv(frame, Path(path))
            except (OSError, ValueError) as exc:
                messagebox.showerror("Error de exportación", str(exc))
                return
            self.status.set(f"Movimientos CSV exportados: {Path(path).name}")

    def _save_analysis(self, frame, filename, label):
        if frame is None or frame.empty:
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".csv", initialfile=filename,
            filetypes=[("Tabla CSV", "*.csv")],
        )
        if path:
            try:
                export_analysis_csv(frame, Path(path))
            except (OSError, ValueError) as exc:
                messagebox.showerror("Error de exportación", str(exc))
                return
            self.status.set(f"{label}: {Path(path).name}")

    def save_positions(self):
        self._save_analysis(getattr(self, "positions_frame", None),
                            "posibles_puestos_sinavid.csv", "Posibles puestos exportados")

    def save_gaps(self):
        self._save_analysis(getattr(self, "gaps_frame", None),
                            "intervalos_sin_cotizacion.csv", "Intervalos exportados")

    def close(self):
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()


def main():
    root = tk.Tk()
    Desktop(root)
    root.mainloop()
