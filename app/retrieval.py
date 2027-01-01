"""Local runbook retrieval; no embedding API, network, or model needed.

Flow: trusted .md documents -> TF-IDF index -> ranked matches with file citations.
The index is deliberately tiny, deterministic, and easy to explain to beginners.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

DEFAULT_ROOT = Path(__file__).resolve().parents[1] / "docs" / "runbooks"


@dataclass(frozen=True)
class Runbook:
    key: str
    title: str
    citation: str
    content: str
    steps: tuple[str, ...]


class RunbookIndex:
    """Read a bounded directory once, then search *offline* with TF-IDF.

    Filename is document key; never interpret user queries as file paths.
    This makes citations inspectable and prevents path traversal.
    """

    def __init__(self, root: Path = DEFAULT_ROOT):
        root = Path(root)
        documents = []
        for path in sorted(root.glob("*.md")):
            text = path.read_text(encoding="utf-8")[:12000]
            title = next((line[2:].strip() for line in text.splitlines() if line.startswith("# ")), path.stem)
            steps = tuple(line[2:].strip() for line in text.splitlines() if line.startswith("- "))
            documents.append(Runbook(path.stem, title, f"docs/runbooks/{path.name}", text, steps))
        if not documents:
            raise ValueError(f"No runbooks in {root}")
        self.documents = documents
        self.vectorizer = TfidfVectorizer(ngram_range=(1, 2), strip_accents="unicode", sublinear_tf=True)
        self.matrix = self.vectorizer.fit_transform([d.title + " " + d.content for d in documents])

    def search(self, query: str, *, top_k: int = 3) -> list[dict]:
        """Rank runbooks by lexical match, returning citations and read-only steps.

        Similarity is a *retrieval score*, not probability of a true root cause.
        """
        if not query.strip():
            return []
        q = self.vectorizer.transform([query[:3000]])
        scores = cosine_similarity(q, self.matrix)[0]
        ranked = sorted(enumerate(scores), key=lambda x: (-x[1], self.documents[x[0]].key))
        return [
            {"key": self.documents[i].key, "title": self.documents[i].title,
             "citation": self.documents[i].citation, "score": round(float(score), 4),
             "steps": list(self.documents[i].steps[:5])}
            for i, score in ranked[:max(0, min(top_k, 5))] if score > 0
        ]
