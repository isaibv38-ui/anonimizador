import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from .. import __version__
from ..bootstrap import build_extractor
from ..infrastructure.export import export_json


class Desktop:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.result = None
        self.pool = ThreadPoolExecutor(max_workers=1)
        root.title(f"Extractor SINAVID | {__version__}")
        root.geometry("980x660")
        root.minsize(700, 450)
        toolbar = ttk.Frame(root, padding=12)
        toolbar.pack(fill="x")
        self.open_btn = ttk.Button(toolbar, text="Abrir PDF", command=self.open)
        self.open_btn.pack(side="left")
        self.save_btn = ttk.Button(toolbar, text="Exportar JSON", command=self.save, state="disabled")
        self.save_btn.pack(side="left", padx=8)
        self.status = tk.StringVar(value="Seleccione un documento SINAVID.")
        ttk.Label(root, textvariable=self.status, padding=10).pack(fill="x")
        tabs = ttk.Notebook(root)
        tabs.pack(fill="both", expand=True, padx=12, pady=8)
        table_frame = ttk.Frame(tabs)
        tabs.add(table_frame, text="Periodos preliminares")
        columns = ("institution", "start", "end", "page")
        self.table = ttk.Treeview(table_frame, columns=columns, show="headings")
        for key, label, width in zip(columns, ("Dependencia", "Inicio", "Fin", "Pagina"), (400, 110, 110, 60)):
            self.table.heading(key, text=label)
            self.table.column(key, width=width)
        scroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.table.pack(fill="both", expand=True)
        self.raw = self.text_tab(tabs, "Texto original")
        self.warnings = self.text_tab(tabs, "Advertencias")
        root.protocol("WM_DELETE_WINDOW", self.close)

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
        path = filedialog.askopenfilename(filetypes=[("PDF", "*.pdf")])
        if not path:
            return
        self.result = None
        self.table.delete(*self.table.get_children())
        self.replace(self.raw, "")
        self.replace(self.warnings, "")
        self.open_btn.configure(state="disabled")
        self.save_btn.configure(state="disabled")
        self.status.set("Procesando documento...")
        future = self.pool.submit(lambda: build_extractor().run(Path(path)))
        self.root.after(100, lambda: self.poll(future))

    def poll(self, future):
        if not future.done():
            self.root.after(100, lambda: self.poll(future))
            return
        self.open_btn.configure(state="normal")
        try:
            self.result = future.result()
        except Exception as exc:
            self.status.set("No se pudo procesar el documento.")
            messagebox.showerror("Error", str(exc))
            return
        for p in self.result.periods:
            self.table.insert("", "end", values=(p.institution, p.start_date, p.end_date or "", p.source_page))
        self.replace(self.raw, "\n\n".join(f"--- Pagina {p.number} | OCR: {p.used_ocr} ---\n{p.text}" for p in self.result.pages))
        self.replace(self.warnings, "\n".join(self.result.warnings))
        self.status.set(f"{len(self.result.pages)} paginas | {len(self.result.periods)} periodos preliminares | {len(self.result.warnings)} advertencias")
        self.save_btn.configure(state="normal")

    def save(self):
        path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON", "*.json")])
        if path and self.result is not None:
            try:
                export_json(self.result, Path(path))
            except OSError as exc:
                messagebox.showerror("Error de exportacion", str(exc))

    def close(self):
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()


def main():
    root = tk.Tk()
    Desktop(root)
    root.mainloop()
