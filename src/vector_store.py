"""Qdrant + FastEmbed vector store for policy documents and past support answers."""
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.config import COLLECTION_NAME, EMBED_MODEL, POLICY_PATH, QDRANT_DIR

_CLIENT = None
_EMBEDDER = None


def split_markdown_by_heading(md_text: str) -> List[Dict[str, str]]:
    """Split a Markdown policy document into section-level chunks preserving heading path."""
    chunks: List[Dict[str, str]] = []
    h1 = ""
    h2 = ""
    h3 = ""
    buffer: List[str] = []

    def flush():
        text = "\n".join(buffer).strip()
        if not text:
            return
        heading_path = " > ".join(p for p in [h1, h2, h3] if p)
        chunks.append(
            {
                "section": h3 or h2 or h1 or "General",
                "heading_path": heading_path or "Refund Policy",
                "text": text,
            }
        )
        buffer.clear()

    for line in md_text.splitlines():
        if line.startswith("# "):
            flush()
            h1 = line[2:].strip()
            h2 = ""
            h3 = ""
        elif line.startswith("## "):
            flush()
            h2 = line[3:].strip()
            h3 = ""
        elif line.startswith("### "):
            flush()
            h3 = line[4:].strip()
        elif line.strip() == "---":
            continue
        else:
            buffer.append(line)
    flush()

    # Further split FAQ bullet pairs inside section 7 so each Q&A is searchable individually
    final_chunks: List[Dict[str, str]] = []
    for ch in chunks:
        if "Frequently Asked Support Answers" in ch["heading_path"] and "- **Q:" in ch["text"]:
            parts = re.split(r"(?=- \*\*Q:)", ch["text"])
            for p in parts:
                p = p.strip()
                if p:
                    final_chunks.append(
                        {
                            "section": "FAQ",
                            "heading_path": ch["heading_path"],
                            "text": p,
                        }
                    )
        else:
            final_chunks.append(ch)
    return final_chunks


def _get_client_and_embedder(qdrant_dir: Optional[Path] = None):
    global _CLIENT, _EMBEDDER
    from fastembed import TextEmbedding
    from qdrant_client import QdrantClient

    if _EMBEDDER is None:
        _EMBEDDER = TextEmbedding(model_name=EMBED_MODEL)

    if _CLIENT is None:
        target = Path(qdrant_dir or QDRANT_DIR)
        target.mkdir(parents=True, exist_ok=True)
        _CLIENT = QdrantClient(path=str(target))
    return _CLIENT, _EMBEDDER


def build_policy_index(
    policy_path: Optional[Path] = None,
    qdrant_dir: Optional[Path] = None,
    recreate: bool = True,
) -> int:
    """Chunk policy markdown, embed with FastEmbed, and upsert into local Qdrant."""
    from qdrant_client.models import Distance, PointStruct, VectorParams

    path = Path(policy_path or POLICY_PATH)
    md_text = path.read_text(encoding="utf-8")
    chunks = split_markdown_by_heading(md_text)

    client, embedder = _get_client_and_embedder(qdrant_dir)
    texts = [f"{c['heading_path']}\n{c['text']}" for c in chunks]
    vectors = list(embedder.embed(texts))
    dim = len(vectors[0])

    existing = [c.name for c in client.get_collections().collections]
    if recreate and COLLECTION_NAME in existing:
        client.delete_collection(COLLECTION_NAME)
        existing.remove(COLLECTION_NAME)

    if COLLECTION_NAME not in existing:
        client.create_collection(
            collection_name=COLLECTION_NAME,
            vectors_config=VectorParams(size=dim, distance=Distance.COSINE),
        )

    points = [
        PointStruct(
            id=idx,
            vector=vec.tolist(),
            payload={
                "section": chunk["section"],
                "heading_path": chunk["heading_path"],
                "text": chunk["text"],
                "source": path.name,
            },
        )
        for idx, (chunk, vec) in enumerate(zip(chunks, vectors), start=1)
    ]
    client.upsert(collection_name=COLLECTION_NAME, points=points)
    return len(points)


def search_policy_qdrant(
    query: str,
    top_k: int = 4,
    policy_path: Optional[Path] = None,
    qdrant_dir: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Semantic search over policy chunks & FAQs using Qdrant + FastEmbed."""
    try:
        client, embedder = _get_client_and_embedder(qdrant_dir)
        existing = [c.name for c in client.get_collections().collections]
        if COLLECTION_NAME not in existing:
            build_policy_index(policy_path=policy_path, qdrant_dir=qdrant_dir, recreate=False)

        qvec = next(embedder.embed([query])).tolist()
        if hasattr(client, "query_points"):
            resp = client.query_points(
                collection_name=COLLECTION_NAME,
                query=qvec,
                limit=top_k,
            )
            hits = resp.points
        else:
            hits = client.search(
                collection_name=COLLECTION_NAME,
                query_vector=qvec,
                limit=top_k,
            )
        results = []
        for h in hits:
            payload = h.payload or {}
            results.append(
                {
                    "score": round(float(h.score), 4),
                    "section": payload.get("section", ""),
                    "heading_path": payload.get("heading_path", ""),
                    "text": payload.get("text", ""),
                    "source": payload.get("source", "refund_policy.md"),
                }
            )
        return results
    except Exception:
        # Lightweight keyword fallback so unit tests or locked-DB environments stay safe
        return _keyword_fallback(query, top_k=top_k, policy_path=policy_path)


def _keyword_fallback(query: str, top_k: int = 4, policy_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    path = Path(policy_path or POLICY_PATH)
    chunks = split_markdown_by_heading(path.read_text(encoding="utf-8"))
    q_tokens = set(re.findall(r"[a-z0-9]+", query.lower()))
    scored = []
    for ch in chunks:
        c_tokens = set(re.findall(r"[a-z0-9]+", (ch["heading_path"] + " " + ch["text"]).lower()))
        overlap = len(q_tokens & c_tokens) / max(len(q_tokens), 1)
        scored.append((overlap, ch))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [
        {
            "score": round(score, 4),
            "section": ch["section"],
            "heading_path": ch["heading_path"],
            "text": ch["text"],
            "source": path.name,
        }
        for score, ch in scored[:top_k]
    ]


if __name__ == "__main__":
    count = build_policy_index()
    print(f"Indexed {count} policy chunks into Qdrant collection '{COLLECTION_NAME}'.")
