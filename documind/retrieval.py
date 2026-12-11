import math
import re
import unicodedata
from collections import Counter

from documind.models import DocuMindError, Hit

STOP = set("a an the is are was were what which how who where when why to of in on for and or with does do did it its this that from be by as at can please tell me about ποιο ποια ποιος ποιες τι πως πώς πότε που πού το τα τη την τον της του των και σε για με απο από ειναι είναι να μου".split())


def tokens(text):
    norm = "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))
    return [t for t in re.findall(r"[^\W_]+", norm) if t not in STOP and len(t) > 1]


class Retriever:
    def __init__(self, embedder=None):
        self.embedder = embedder
        self.cache = {}

    def lexical(self, chunks, question):
        query = set(tokens(question))
        counts = [Counter(tokens(c.text)) for c in chunks]
        avg = sum(sum(c.values()) for c in counts) / max(1, len(counts)) or 1
        df = Counter(t for count in counts for t in query if t in count)
        scores = []
        for count in counts:
            length = sum(count.values())
            score = sum(math.log(1+(len(chunks)-df[t]+0.5)/(df[t]+0.5)) *
                        count[t]*2.2/(count[t]+1.2*(0.25+0.75*length/avg)) for t in query if count[t])
            scores.append(score)
        return scores

    def search(self, chunks, question, top=5, relative_min=0.0, mode="auto"):
        if not question.strip() or len(question) > 2000 or not 1 <= top <= 10:
            raise DocuMindError("Question must contain 1–2000 characters; top must be 1–10.")
        if not 0 <= relative_min <= 1 or mode not in ("auto", "lexical", "hybrid"):
            raise DocuMindError("Invalid retrieval mode or relative score.")
        if mode == "hybrid" and self.embedder is None:
            raise DocuMindError("Hybrid retrieval requires an embedding model.")
        if not chunks:
            return []
        lexical = self.lexical(chunks, question)
        if self.embedder is None or mode == "lexical":
            scores = lexical
        else:
            # Η προσωρινή μνήμη συνδέεται με το ακριβές κείμενο, όχι μόνο το ID.
            if len(self.cache) + len(chunks) > 24000:
                self.cache.clear()
            missing = list(dict.fromkeys(c.text for c in chunks if c.text not in self.cache))
            for i in range(0, len(missing), 32):
                batch = missing[i:i+32]
                vectors = self.embedder.encode(batch)
                if len(vectors) != len(batch):
                    raise DocuMindError("Embedding response length mismatch.")
                self.cache.update(zip(batch, vectors))
            q = self.embedder.encode([question])[0]
            dense = [self.cosine(q, self.cache[c.text]) for c in chunks]
            # Υβριδική κατάταξη με ήπιο όριο απόρριψης, όχι βαθμός βεβαιότητας.
            maximum = max(lexical) or 1
            scores = [0.65 * max(0, dense_score) + 0.35 * lexical_score / maximum
                      if dense_score >= .30 or lexical_score > 0 else 0
                      for dense_score, lexical_score in zip(dense, lexical)]
        cutoff = max(scores, default=0) * relative_min
        hits = [Hit(c, round(s, 6)) for c, s in zip(chunks, scores) if s > 0 and s >= cutoff]
        return sorted(hits, key=lambda h: (-h.score, h.chunk.id))[:top]

    @staticmethod
    def cosine(a, b):
        if len(a) != len(b) or not a or not all(math.isfinite(x) for x in [*a, *b]):
            raise DocuMindError("Invalid embedding dimensions or values.")
        norm = math.sqrt(sum(x*x for x in a)*sum(x*x for x in b))
        return sum(x*y for x,y in zip(a,b))/norm if norm else 0.0
