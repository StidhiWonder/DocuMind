import logging
import queue
import threading
from pathlib import Path
from tkinter import filedialog, messagebox, StringVar

import customtkinter as ctk

from documind import __version__
from documind.evaluation import Evaluation
from documind.local_ai import OllamaClient, SentenceEmbedder
from documind.models import DocuMindError
from documind.paths import resource_path
from documind.retrieval import Retriever
from documind.workspace import History, Reports, Settings, filter_documents

LOG = logging.getLogger(__name__)


class SourceCards:
    def __init__(self, parent):
        self.frame = ctk.CTkScrollableFrame(parent, fg_color="transparent")
        self.frame.pack(fill="both", expand=True, padx=4, pady=4)

    def display(self, sources):
        for child in self.frame.winfo_children():
            child.destroy()
        if not sources:
            ctk.CTkLabel(self.frame, text="No source passages.").pack(pady=25)
        for source in sources:
            self.add(source)

    def add(self, source):
        card = ctk.CTkFrame(self.frame)
        card.pack(fill="x", pady=5, padx=4)
        header = ctk.CTkFrame(card, fg_color="transparent")
        header.pack(fill="x", padx=12, pady=(8, 2))
        ctk.CTkLabel(header, text=f'[{source["number"]}] {source["filename"]}', font=ctk.CTkFont(weight="bold"), anchor="w", wraplength=380).pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(header, text=f'{source["score"]:.3f}', text_color=("#176345", "#6ee7b7")).pack(side="right", padx=6)
        ctk.CTkLabel(card, text=f'{source["location"]}  |  Ranking score (not confidence)', anchor="w").pack(fill="x", padx=12)
        preview = source.get("snippet", source["text"])
        snippet = ctk.CTkTextbox(card, height=76, wrap="word", fg_color="transparent")
        snippet.pack(fill="x", padx=10, pady=4)
        App.write(snippet, preview)
        full = ctk.CTkTextbox(card, height=150, wrap="word")
        App.write(full, source["text"])
        if preview != source["text"] and preview in source["text"]:
            offset = source["text"].index(preview)
            full.tag_config("evidence", background="#c9e6ff", foreground="#102340")
            full.tag_add("evidence", f"1.0+{offset}c", f"1.0+{offset+len(preview)}c")
        def toggle():
            if full.winfo_manager():
                full.pack_forget()
                button.configure(text="Expand full passage")
            else:
                full.pack(fill="x", padx=10, pady=(2, 10))
                button.configure(text="Collapse full passage")
        button = ctk.CTkButton(card, text="Expand full passage", width=160, command=toggle)
        button.pack(anchor="w", padx=12, pady=(2, 8))


class App:
    TAB_NAMES = ("Answer", "Sources", "Local AI settings", "History", "Evaluation")

    def __init__(self, service, explicit_models=False):
        self.service = service
        self.settings = Settings()
        self.prefs = self.settings.load()
        self.history = History(service.library)
        self.root = ctk.CTk()
        ctk.set_appearance_mode(self.prefs.theme)
        ctk.set_default_color_theme("blue")
        self.root.title(f"DocuMind {__version__} | Professional Edition")
        self.root.geometry("1280x820")
        self.root.minsize(850, 620)
        self.result_queue = queue.Queue()
        self.busy = False
        self.selected = None
        self.last_answer = None
        self.all_docs = []
        if explicit_models or service.retriever.embedder or service.generator:
            embedder = service.retriever.embedder
            self.prefs.semantic_path = embedder.path if isinstance(embedder, SentenceEmbedder) else ""
            self.prefs.embedding_model = embedder.model if isinstance(embedder, OllamaClient) else ""
            self.prefs.generation_model = service.generator.model if isinstance(service.generator, OllamaClient) else ""
        self.build()
        self.refresh()
        self.refresh_history()
        self.root.after(100, self.poll)
        if not explicit_models and not service.retriever.embedder and not service.generator and any((self.prefs.semantic_path,self.prefs.embedding_model,self.prefs.generation_model)):
            self.root.after(150, self.apply_models)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    def build(self):
        self.root.grid_columnconfigure(1, weight=1)
        self.root.grid_rowconfigure(1, weight=1)
        header = ctk.CTkFrame(self.root, corner_radius=0)
        header.grid(row=0, column=0, columnspan=2, sticky="ew")
        ctk.CTkLabel(header, text="DOCUMIND", font=ctk.CTkFont(size=25, weight="bold"), text_color=("#1d4ed8", "#93c5fd")).pack(side="left", padx=(18, 8), pady=12)
        ctk.CTkLabel(header, text="PROFESSIONAL  /  LOCAL WORKSPACE", text_color=("#475569", "#a5b4ca")).pack(side="left", padx=6)
        ctk.CTkButton(header, text="Theme  Ctrl+T", width=110, command=self.theme).pack(side="right", padx=12)
        self.mode = ctk.CTkLabel(header, text="")
        self.mode.pack(side="right", padx=8)
        self.build_library()
        self.build_workspace()
        shortcuts = [("<Control-o>", self.import_files), ("<Control-d>", self.demo), ("<Control-s>", self.export), ("<Control-t>", self.theme), ("<Control-r>", self.refresh), ("<Control-Delete>", self.remove), ("<Control-l>", self.apply_models), ("<Control-f>", self.focus_filter), ("<Control-k>", self.focus_question), ("<Control-e>", self.evaluate), ("<Control-h>", self.refresh_history), ("<Control-Shift-H>", self.clear_history), ("<Control-Shift-A>", lambda: self.select(None)), ("<Control-Shift-S>", self.save_preferences)]
        for key, fn in shortcuts:
            self.root.bind(key, lambda event, f=fn: f())
        for index, name in enumerate(self.TAB_NAMES, 1):
            self.root.bind(f"<Control-Key-{index}>", lambda event, n=name: self.tabs.set(n))
        self.question.bind("<Return>", lambda event: self.ask())
        self.update_mode()

    def build_library(self):
        side = ctk.CTkFrame(self.root, width=270)
        side.grid(row=1, column=0, sticky="nsew", padx=(12, 6), pady=12)
        side.grid_propagate(False)
        side.grid_columnconfigure(0, weight=1)
        side.grid_rowconfigure(5, weight=1)
        ctk.CTkLabel(side, text="Document library", font=ctk.CTkFont(size=19, weight="bold")).grid(row=0, column=0, sticky="w", padx=12, pady=(10, 4))
        ctk.CTkButton(side, text="+ Import  Ctrl+O", command=self.import_files).grid(row=1, column=0, sticky="ew", padx=12, pady=3)
        ctk.CTkButton(side, text="Load sample library", command=self.demo, fg_color=("#475569", "#334155")).grid(row=2, column=0, sticky="ew", padx=12, pady=3)
        self.filter = StringVar(value="")
        self.filter_entry = ctk.CTkEntry(side, textvariable=self.filter, placeholder_text="Filter filenames")
        self.filter_entry.grid(row=3, column=0, sticky="ew", padx=12, pady=(8, 3))
        self.filter.trace_add("write", lambda *_: self.render_documents())
        self.sort = ctk.CTkOptionMenu(side, values=["recent", "name", "chunks"], command=lambda _: self.render_documents())
        self.sort.grid(row=4, column=0, sticky="ew", padx=12, pady=3)
        self.docs = ctk.CTkScrollableFrame(side, label_text="Indexed documents")
        self.docs.grid(row=5, column=0, sticky="nsew", padx=6, pady=6)
        self.count = ctk.CTkLabel(side, text="0 documents")
        self.count.grid(row=6, column=0, sticky="w", padx=12)
        ctk.CTkButton(side, text="All documents", command=lambda: self.select(None)).grid(row=7, column=0, sticky="ew", padx=12, pady=3)
        ctk.CTkButton(side, text="Remove selected", command=self.remove, fg_color="#8b3c44").grid(row=8, column=0, sticky="ew", padx=12, pady=3)
        self.ocr = ctk.CTkSwitch(side, text="OCR blank PDF pages")
        self.ocr.grid(row=9, column=0, sticky="w", padx=12, pady=4)
        self.lang = ctk.CTkEntry(side, placeholder_text="OCR languages")
        self.lang.insert(0, "eng")
        self.lang.grid(row=10, column=0, sticky="ew", padx=12, pady=(2, 10))

    def build_workspace(self):
        main = ctk.CTkFrame(self.root)
        main.grid(row=1, column=1, sticky="nsew", padx=(6, 12), pady=12)
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(3, weight=1)
        self.scope = ctk.CTkLabel(main, text="Search all documents", font=ctk.CTkFont(size=20, weight="bold"))
        self.scope.grid(row=0, column=0, sticky="w", padx=16, pady=(10, 4))
        querybar = ctk.CTkFrame(main, fg_color="transparent")
        querybar.grid(row=1, column=0, sticky="ew", padx=12, pady=4)
        querybar.grid_columnconfigure(0, weight=1)
        self.question = ctk.CTkEntry(querybar, placeholder_text="Ask a question about your documents…", height=40)
        self.question.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        ctk.CTkButton(querybar, text="Search ↵", width=95, height=40, command=self.ask).grid(row=0, column=1)
        options = ctk.CTkFrame(main, fg_color="transparent")
        options.grid(row=2, column=0, sticky="ew", padx=12, pady=4)
        options.grid_columnconfigure(3, weight=1)
        self.search_mode = ctk.CTkOptionMenu(options, values=["auto", "lexical", "hybrid"], width=100, command=lambda _: self.save_preferences())
        self.search_mode.set(self.prefs.mode)
        self.search_mode.grid(row=0, column=0, padx=(0, 6))
        ctk.CTkLabel(options, text="Top").grid(row=0, column=1)
        self.top = ctk.CTkOptionMenu(options, values=[str(i) for i in range(1, 11)], width=58, command=lambda _: self.save_preferences())
        self.top.set(str(self.prefs.top))
        self.top.grid(row=0, column=2, padx=6)
        self.cutoff = ctk.CTkSlider(options, from_=0, to=1, number_of_steps=20, command=self.cutoff_change)
        self.cutoff.set(self.prefs.relative_min)
        self.cutoff.grid(row=0, column=3, sticky="ew", padx=6)
        self.cutoff_label = ctk.CTkLabel(options, text=f"Relative ≥ {self.prefs.relative_min:.0%}")
        self.cutoff_label.grid(row=0, column=4, padx=3)
        self.compact = ctk.CTkSwitch(options, text="Snippets", command=self.save_preferences)
        if self.prefs.compact:
            self.compact.select()
        self.compact.grid(row=1, column=0, columnspan=2, sticky="w", pady=5)
        self.metrics = ctk.CTkLabel(options, text="Ready · no search yet", anchor="e")
        self.metrics.grid(row=1, column=2, columnspan=3, sticky="e")
        self.tabs = ctk.CTkTabview(main)
        self.tabs.grid(row=3, column=0, sticky="nsew", padx=10, pady=4)
        for name in self.TAB_NAMES:
            self.tabs.add(name)
        self.answer = ctk.CTkTextbox(self.tabs.tab("Answer"), wrap="word", font=ctk.CTkFont(size=15))
        self.answer.pack(fill="both", expand=True, padx=6, pady=6)
        self.write(self.answer, "Search your library to inspect evidence.\n\nChoose lexical or hybrid ranking; local model configuration is in Local AI settings.")
        self.sources = SourceCards(self.tabs.tab("Sources"))
        self.build_settings()
        self.build_history()
        self.build_evaluation()
        bar = ctk.CTkFrame(main, fg_color="transparent")
        bar.grid(row=4, column=0, sticky="ew", padx=12, pady=8)
        ctk.CTkButton(bar, text="Export  Ctrl+S", width=120, command=self.export).pack(side="left")
        self.status = ctk.CTkLabel(bar, text="Ready")
        self.status.pack(side="right", padx=8)

    def build_settings(self):
        panel = ctk.CTkScrollableFrame(self.tabs.tab("Local AI settings"), fg_color="transparent")
        panel.pack(fill="both", expand=True)
        ctk.CTkLabel(panel, text="Local AI models", font=ctk.CTkFont(size=20, weight="bold")).pack(anchor="w", padx=12, pady=10)
        ctk.CTkLabel(panel, text="Use trusted models. Leave Ollama fields empty for Sentence Transformers.", wraplength=450, justify="left").pack(anchor="w", padx=12)
        for attr, title, value in [("embed", "Ollama embedding model", self.prefs.embedding_model), ("st", "Local sentence-transformer directory", self.prefs.semantic_path), ("model", "Ollama generation model", self.prefs.generation_model)]:
            ctk.CTkLabel(panel, text=title).pack(anchor="w", padx=12, pady=(8, 1))
            entry = ctk.CTkEntry(panel)
            entry.insert(0, value)
            entry.pack(fill="x", padx=12, pady=3)
            setattr(self, attr, entry)
        ctk.CTkButton(panel, text="Browse local model folder", command=self.browse_model).pack(anchor="w", padx=12, pady=4)
        ctk.CTkButton(panel, text="Apply models  Ctrl+L", command=self.apply_models).pack(anchor="w", padx=12, pady=8)
        self.history_switch = ctk.CTkSwitch(panel, text="Record search history locally", command=self.save_preferences)
        if self.prefs.history:
            self.history_switch.select()
        self.history_switch.pack(anchor="w", padx=12, pady=8)
        ctk.CTkLabel(panel, text="History is optional and stores questions and full source text in this database. Removing a document does not erase historical snapshots; use Clear history.", wraplength=440, justify="left").pack(anchor="w", padx=12, pady=4)

    def build_history(self):
        panel = self.tabs.tab("History")
        bar = ctk.CTkFrame(panel, fg_color="transparent")
        bar.pack(fill="x", pady=4)
        ctk.CTkButton(bar, text="Refresh", width=90, command=self.refresh_history).pack(side="left", padx=4)
        ctk.CTkButton(bar, text="Clear history", width=110, fg_color="#8b3c44", command=self.clear_history).pack(side="right", padx=4)
        self.history_rows = ctk.CTkScrollableFrame(panel)
        self.history_rows.pack(fill="both", expand=True, padx=4, pady=4)

    def build_evaluation(self):
        panel = self.tabs.tab("Evaluation")
        ctk.CTkLabel(panel, text="Synthetic retrieval benchmark", font=ctk.CTkFont(size=20, weight="bold")).pack(anchor="w", padx=12, pady=8)
        ctk.CTkLabel(panel, text="12 labeled questions · 5 sample documents · independent temporary database", wraplength=430).pack(anchor="w", padx=12)
        ctk.CTkButton(panel, text="Run lexical / hybrid benchmark  Ctrl+E", command=self.evaluate).pack(anchor="w", padx=12, pady=8)
        self.eval_rows = ctk.CTkScrollableFrame(panel)
        self.eval_rows.pack(fill="both", expand=True, padx=6, pady=6)

    def focus_filter(self):
        self.filter_entry.focus_set()

    def focus_question(self):
        self.question.focus_set()

    def cutoff_change(self, value):
        self.cutoff_label.configure(text=f"Relative ≥ {value:.0%}")
        self.prefs.relative_min = value
        # Η ρύθμιση αποθηκεύεται με αναζήτηση ή έξοδο, όχι σε κάθε κίνηση.

    def save_preferences(self):
        self.prefs.mode = self.search_mode.get()
        self.prefs.top = int(self.top.get())
        self.prefs.relative_min = self.cutoff.get()
        self.prefs.compact = bool(self.compact.get())
        self.prefs.history = bool(self.history_switch.get())
        try:
            self.settings.save(self.prefs)
        except (OSError, DocuMindError):
            LOG.warning("Preferences could not be saved")
            self.status.configure(text="Preferences not saved")
        self.update_mode()

    def update_mode(self):
        requested = self.search_mode.get()
        mode = "LEXICAL" if requested == "lexical" or not self.service.retriever.embedder else "HYBRID"
        if requested == "hybrid" and not self.service.retriever.embedder:
            mode = "MODEL REQUIRED"
        self.mode.configure(text=f'{mode} / {"OLLAMA" if self.service.generator else "EXTRACTIVE"}')

    def refresh(self):
        self.all_docs = self.service.library.list()
        if self.selected and not any(d["id"] == self.selected for d in self.all_docs):
            self.selected = None
            self.scope.configure(text="Search all documents")
        self.render_documents()

    def render_documents(self):
        for child in self.docs.winfo_children():
            child.destroy()
        docs = filter_documents(self.all_docs, self.filter.get(), self.sort.get())
        for doc in docs:
            text = doc["filename"][:27] + f'  ·  {doc["chunks"]}'
            ctk.CTkButton(self.docs, text=text, anchor="w", fg_color="#1d4ed8" if doc["id"] == self.selected else "transparent", text_color=("white", "white") if doc["id"] == self.selected else ("#172033", "#e2e8f0"), command=lambda d=doc: self.select(d)).pack(fill="x", pady=3)
        self.count.configure(text=f"{len(docs)}/{len(self.all_docs)} documents  ·  {sum(d['chunks'] for d in docs)} chunks")

    def select(self, doc):
        self.selected = doc["id"] if doc else None
        self.scope.configure(text=("Document: " + doc["filename"][:45]) if doc else "Search all documents")
        self.render_documents()

    def task(self, action, callback):
        if self.busy:
            self.status.configure(text="Operation already running…")
            return
        self.busy = True
        self.status.configure(text="Working…")
        def work():
            try:
                self.result_queue.put((callback, action(), None))
            except Exception as exc:
                LOG.warning("Desktop operation failed type=%s", type(exc).__name__)
                self.result_queue.put((callback, None, str(exc) if isinstance(exc, DocuMindError) else f"Operation failed ({type(exc).__name__})."))
        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        try:
            callback, result, error = self.result_queue.get_nowait()
        except queue.Empty:
            pass
        else:
            self.busy = False
            self.status.configure(text="Ready" if not error else "Error")
            if error:
                messagebox.showerror("DocuMind", error)
            else:
                callback(result)
        self.root.after(100, self.poll)

    def import_files(self):
        if self.busy:
            return
        files = filedialog.askopenfilenames(filetypes=[("Documents", "*.pdf *.docx *.txt *.md")])
        if files:
            ocr, language = bool(self.ocr.get()), self.lang.get()
            self.task(lambda: [self.service.import_file(p, ocr, language) for p in files], lambda _: self.refresh())

    def demo(self):
        self.task(lambda: [self.service.import_file(p) for p in sorted(resource_path("assets").glob("*.txt"))], lambda _: self.refresh())

    def ask(self):
        self.save_preferences()
        q, scope = self.question.get(), self.selected
        options = (self.prefs.top, scope, self.prefs.relative_min, self.prefs.mode, self.prefs.compact)
        record = self.prefs.history
        def run():
            answer = self.service.ask(q, *options)
            if record:
                self.history.add(answer)
            return answer
        self.task(run, self.display)

    def display(self, answer, historical=False):
        self.last_answer = answer
        self.write(self.answer, f"{answer.mode.upper()} · {answer.retrieval.upper()}\n{answer.warning}\n\n{answer.answer}")
        self.sources.display(answer.sources)
        self.metrics.configure(text=f"{'Saved · ' if historical else ''}{len(answer.sources)} sources · {answer.elapsed_ms:,.0f} ms · {answer.retrieval}")
        self.tabs.set("Answer")
        self.refresh_history()

    @staticmethod
    def write(widget, text):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        widget.configure(state="disabled")

    def browse_model(self):
        path = filedialog.askdirectory()
        if path:
            self.st.delete(0, "end")
            self.st.insert(0, path)
            self.embed.delete(0, "end")

    def apply_models(self):
        em, st, model = self.embed.get().strip(), self.st.get().strip(), self.model.get().strip()
        def load():
            if em and st:
                raise DocuMindError("Choose one embedding backend.")
            return Retriever(OllamaClient(em) if em else SentenceEmbedder(st) if st else None), OllamaClient(model) if model else None
        def apply(pair):
            self.service.retriever, self.service.generator = pair
            self.prefs.embedding_model, self.prefs.semantic_path, self.prefs.generation_model = em, str(Path(st).resolve()) if st else "", model
            self.save_preferences()
            self.status.configure(text="Models applied")
        self.task(load, apply)

    def remove(self):
        if self.busy or not self.selected:
            return
        if messagebox.askyesno("Remove document", "Remove selected document from the local index? Original file and history snapshots are not changed."):
            doc = self.selected
            def removed(_):
                self.select(None)
                self.refresh()
            self.task(lambda: self.service.library.remove(doc), removed)

    def export(self):
        if self.last_answer is None or self.busy:
            return
        path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON", "*.json"), ("Markdown", "*.md"), ("Text", "*.txt")])
        if path:
            result = self.last_answer
            self.task(lambda: Reports.write(result, path), lambda _: self.status.configure(text="Exported"))

    def refresh_history(self):
        for child in self.history_rows.winfo_children():
            child.destroy()
        rows = self.history.list()
        if not rows:
            ctk.CTkLabel(self.history_rows, text="No history. Enable recording in Local AI settings.").pack(pady=20)
        for row in rows:
            ctk.CTkButton(self.history_rows, text=f'{row["created"]} UTC · {row["question"][:65]}', anchor="w", command=lambda i=row["id"]: self.open_history(i)).pack(fill="x", pady=3)

    def open_history(self, identifier):
        def show(answer):
            self.question.delete(0, "end")
            self.question.insert(0, answer.question)
            self.display(answer, historical=True)
        self.task(lambda: self.history.get(identifier), show)

    def clear_history(self):
        if not self.busy and messagebox.askyesno("Clear history", "Delete all saved search snapshots in this library?"):
            self.task(self.history.clear, lambda _: self.refresh_history())

    def evaluate(self):
        embedder = self.service.retriever.embedder
        top = int(self.top.get())
        self.tabs.set("Evaluation")
        self.task(lambda: [Evaluation.run(None, top)] + ([Evaluation.run(embedder, top)] if embedder else []), self.display_evaluation)

    def display_evaluation(self, reports):
        for child in self.eval_rows.winfo_children():
            child.destroy()
        for report in reports:
            card = ctk.CTkFrame(self.eval_rows)
            card.pack(fill="x", padx=6, pady=6)
            ctk.CTkLabel(card, text=report["retrieval"].upper(), font=ctk.CTkFont(size=17, weight="bold")).pack(anchor="w", padx=12, pady=6)
            for label, value in [(f'Hit@{report["top_k"]}', report["hit_rate"]), ("MRR", report["mrr"])]:
                ctk.CTkLabel(card, text=f"{label}: {value:.2%}").pack(anchor="w", padx=12)
                progress = ctk.CTkProgressBar(card)
                progress.pack(fill="x", padx=12, pady=(0, 8))
                progress.set(value)
            ctk.CTkLabel(card, text=f'{sum(r["hit"] for r in report["results"])}/{report["questions"]} matching passages').pack(anchor="w", padx=12, pady=4)

    def theme(self):
        self.prefs.theme = "light" if ctk.get_appearance_mode() == "Dark" else "dark"
        ctk.set_appearance_mode(self.prefs.theme)
        self.save_preferences()

    def close(self):
        if self.busy:
            self.status.configure(text="Operation running; close after completion")
            return
        self.save_preferences()
        self.root.destroy()

    def run(self):
        self.root.mainloop()
