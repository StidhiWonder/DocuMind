import re
from collections import Counter

from documind.retrieval import Retriever, tokens


class EvidenceSelector:
    @staticmethod
    def snippet(question, text, embedder=None):
        # Επιλογή αυτούσιων προτάσεων, χωρίς σύνθεση ή μετάφραση.
        sentences = [s for s in re.split(r"(?<=[.!?;;])\s+(?=[^\W_])", text) if s.strip()]
        if len(sentences) <= 1:
            return text
        query = set(tokens(question))
        counts = [Counter(tokens(s)) for s in sentences]
        lexical = [sum(count[t] for t in query) for count in counts]
        maximum = max(lexical) or 1
        scores = [x / maximum for x in lexical]
        if embedder:
            vectors = embedder.encode([question, *sentences])
            if len(vectors) != len(sentences) + 1:
                return text
            scores = [.65 * max(0, Retriever.cosine(vectors[0], v)) + .35 * s for v, s in zip(vectors[1:], scores)]
        best = max(range(len(sentences)), key=lambda i: scores[i])
        return sentences[best] if scores[best] > 0 else text
