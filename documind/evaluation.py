import json
from pathlib import Path
from tempfile import TemporaryDirectory

from documind.paths import resource_path
from documind.service import DocuMind


class Evaluation:
    @staticmethod
    def run(embedder=None, top=3):
        root=resource_path("assets")
        cases=json.loads((root/"evaluation.json").read_text(encoding="utf-8"))
        with TemporaryDirectory(prefix="documind-eval-") as temp:
            service=DocuMind(Path(temp)/"demo.db",embedder)
            for path in sorted(root.glob("*.txt")):
                service.import_file(path)
            results=[]
            for case in cases:
                hits=service.search(case["question"],top)
                rank=next((i+1 for i,h in enumerate(hits) if h.chunk.filename==case["filename"] and
                           case["contains"].casefold() in h.chunk.text.casefold()),None)
                results.append({**case,"rank":rank,"hit":rank is not None,
                                "top_source":hits[0].chunk.filename if hits else None})
            return {"retrieval":"hybrid" if embedder else "lexical","top_k":top,"questions":len(results),
                    "hit_rate":sum(r["hit"] for r in results)/len(results),
                    "mrr":sum(1/r["rank"] for r in results if r["rank"])/len(results),"results":results}

    @staticmethod
    def demo():
        with TemporaryDirectory(prefix="documind-demo-") as temp:
            service=DocuMind(Path(temp)/"demo.db")
            for path in sorted(resource_path("assets").glob("*.txt")):
                service.import_file(path)
            return service.ask("What is the standard backup retention period?",top=1)
