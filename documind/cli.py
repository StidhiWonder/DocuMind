import argparse
import json
import logging
import os
import sys
from dataclasses import asdict
from pathlib import Path

from documind import __version__
from documind.evaluation import Evaluation
from documind.local_ai import OllamaClient, SentenceEmbedder
from documind.models import DocuMindError
from documind.paths import Paths, resource_path
from documind.service import DocuMind
from documind.workspace import History, Reports, Settings, filter_documents

LOG = logging.getLogger(__name__)


class CLI:
    @staticmethod
    def parser():
        parser=argparse.ArgumentParser(description="DocuMind — local-first document intelligence")
        parser.add_argument("--version",action="version",version=__version__)
        parser.add_argument("--db",type=Path)
        group=parser.add_mutually_exclusive_group()
        group.add_argument("--embedding-model",help="Local Ollama embedding model tag")
        group.add_argument("--semantic-path",help="Trusted local sentence-transformer model directory")
        parser.add_argument("--model",help="Local Ollama generation model tag")
        sub=parser.add_subparsers(dest="command")
        sub.add_parser("gui")
        imp=sub.add_parser("import")
        imp.add_argument("files",nargs="+")
        imp.add_argument("--ocr",action="store_true")
        imp.add_argument("--language",default="eng")
        listing = sub.add_parser("list")
        listing.add_argument("--filter", default="")
        listing.add_argument("--sort", choices=("recent", "name", "chunks"), default="recent")
        sub.add_parser("load-demo")
        rem=sub.add_parser("remove")
        rem.add_argument("id")
        for name in ("search","ask"):
            ask=sub.add_parser(name)
            ask.add_argument("question")
            ask.add_argument("--top",type=int,default=5)
            ask.add_argument("--document-id")
            ask.add_argument("--output",type=Path)
            ask.add_argument("--mode", choices=("auto", "lexical", "hybrid"), default="auto")
            ask.add_argument("--relative-min", type=float, default=0.0)
            if name == "ask":
                ask.add_argument("--compact", action="store_true")
                ask.add_argument("--record", action="store_true", help="Store local history including full source text")
        sub.add_parser("demo")
        hist = sub.add_parser("history")
        hist.add_argument("--id", type=int)
        hist.add_argument("--clear", action="store_true")
        hist.add_argument("--output", type=Path)
        prefs = sub.add_parser("preferences")
        prefs.add_argument("--theme", choices=("dark", "light"))
        prefs.add_argument("--mode", choices=("auto", "lexical", "hybrid"))
        prefs.add_argument("--top", type=int)
        prefs.add_argument("--relative-min", type=float)
        prefs.add_argument("--compact", choices=("on", "off"))
        prefs.add_argument("--history", choices=("on", "off"))
        models = prefs.add_mutually_exclusive_group()
        models.add_argument("--semantic-path")
        models.add_argument("--embedding-model")
        prefs.add_argument("--generation-model")
        ev=sub.add_parser("evaluate")
        ev.add_argument("--top",type=int,default=3)
        ev.add_argument("--output",type=Path)
        serve=sub.add_parser("serve")
        serve.add_argument("--port",type=int,default=8000)
        return parser

    @staticmethod
    def output(result,path=None):
        text=json.dumps(result,ensure_ascii=False,indent=2)
        if path:
            path.write_text(text,encoding="utf-8")
        # Η κονσόλα Windows μπορεί να μην υποστηρίζει όλους τους χαρακτήρες.
        try:
            print(text)
        except UnicodeEncodeError:
            print(json.dumps(result,ensure_ascii=True,indent=2))

    @classmethod
    def main(cls,argv=None):
        args=cls.parser().parse_args(argv)
        try:
            Paths.setup_logging()
            LOG.info("Command started name=%s",args.command or "gui")
            if args.command=="demo":
                cls.output(asdict(Evaluation.demo()))
                return 0
            if args.command == "preferences":
                settings = Settings()
                prefs = settings.load()
                for name in ("theme", "mode", "top", "relative_min", "semantic_path", "embedding_model", "generation_model", "history", "compact"):
                    value = getattr(args, name)
                    if value is not None:
                        setattr(prefs, name, value == "on" if name in ("history", "compact") else value)
                        if name == "semantic_path":
                            prefs.embedding_model = ""
                            if value:
                                prefs.semantic_path = str(Path(value).resolve())
                        if name == "embedding_model":
                            prefs.semantic_path = ""
                settings.save(prefs)
                cls.output(asdict(prefs))
                return 0
            embedder=OllamaClient(args.embedding_model) if args.embedding_model else (
                SentenceEmbedder(args.semantic_path) if args.semantic_path else None)
            if args.command=="evaluate":
                cls.output(Evaluation.run(embedder,args.top),args.output)
                return 0
            generator=OllamaClient(args.model) if args.model else None
            service=DocuMind(args.db or Paths.database(),embedder,generator)
            if args.command in (None,"gui"):
                from documind.gui import App
                App(service, explicit_models=bool(args.embedding_model or args.semantic_path or args.model)).run()
                return 0
            if args.command=="serve":
                from documind.api import create_app
                import uvicorn
                uvicorn.run(create_app(service,os.environ.get("DOCUMIND_API_KEY")),host="127.0.0.1",port=args.port,
                            access_log=False)
                return 0
            if args.command=="import":
                for path in args.files:
                    cls.output(service.import_file(path,args.ocr,args.language))
            elif args.command=="load-demo":
                cls.output([service.import_file(p) for p in sorted(resource_path("assets").glob("*.txt"))])
            elif args.command=="list":
                cls.output(filter_documents(service.library.list(), args.filter, args.sort))
            elif args.command=="remove":
                if not service.library.remove(args.id):
                    raise DocuMindError("Document not found.")
                cls.output({"removed":True})
            elif args.command=="search":
                cls.output([asdict(h) for h in service.search(args.question,args.top,args.document_id,args.relative_min,args.mode)],args.output)
            elif args.command=="ask":
                answer = service.ask(args.question,args.top,args.document_id,args.relative_min,args.mode,args.compact)
                if args.record:
                    History(service.library).add(answer)
                if args.output:
                    Reports.write(answer, args.output, args.output.suffix.lower().lstrip(".") or "json")
                cls.output(asdict(answer))
            elif args.command == "history":
                history = History(service.library)
                if args.clear:
                    history.clear()
                    cls.output({"cleared": True})
                elif args.id is not None:
                    answer = history.get(args.id)
                    if args.output:
                        Reports.write(answer, args.output)
                    cls.output(asdict(answer))
                else:
                    cls.output(history.list())
            return 0
        except (DocuMindError,ValueError,OSError,ImportError) as exc:
            LOG.error("Command failed type=%s",type(exc).__name__)
            print(str(exc) if isinstance(exc,DocuMindError) else f"Operation failed ({type(exc).__name__}).",file=sys.stderr)
            return 1


def main(argv=None):
    return CLI.main(argv)
