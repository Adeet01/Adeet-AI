"""
Vector RAG Module - Local Vector Memory Engine using ChromaDB
Provides persistent semantic indexing for Python, Roblox Luau, JavaScript,
HTML/CSS, and config files without context loss.
"""

import os
import glob
import math
import time
import hashlib
from typing import List, Dict, Any, Optional

try:
    from core.paths import get_user_data_dir
    CHROMA_DIR = os.path.join(get_user_data_dir(), "chroma_db")
except Exception:
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    CHROMA_DIR = os.path.join(BASE_DIR, "chroma_db")
os.makedirs(CHROMA_DIR, exist_ok=True)

SUPPORTED_EXTENSIONS = {
    ".py": "python",
    ".lua": "lua",
    ".luau": "luau",
    ".js": "javascript",
    ".ts": "typescript",
    ".html": "html",
    ".css": "css",
    ".json": "json",
    ".md": "markdown",
    ".txt": "text",
    ".bat": "batch",
    ".ps1": "powershell"
}


class LocalVectorRAG:
    def __init__(self, persist_dir: str = CHROMA_DIR, collection_name: str = "adeet_codebase"):
        self.persist_dir = persist_dir
        self.collection_name = collection_name
        self.client = None
        self.collection = None
        self._init_attempted = False

    def _ensure_chroma(self):
        """Lazily initializes ChromaDB persistent client and collection on first RAG use."""
        if self.collection is not None or self._init_attempted:
            return
        self._init_attempted = True
        try:
            import chromadb
            self.client = chromadb.PersistentClient(path=self.persist_dir)
            self.collection = self.client.get_or_create_collection(
                name=self.collection_name,
                metadata={"hnsw:space": "cosine"}
            )
            print(f"[VectorRAG]: Initialized ChromaDB persistent storage at {self.persist_dir}")
        except Exception as e:
            print(f"[VectorRAG Warning]: Failed to init ChromaDB: {e}. Fallback enabled.")
            self.client = None
            self.collection = None

    def chunk_file(self, file_path: str, chunk_lines: int = 50, overlap_lines: int = 10) -> List[Dict[str, Any]]:
        """Splits a source file into overlapping semantic line chunks with metadata."""
        if not os.path.isfile(file_path):
            return []

        try:
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
        except Exception:
            return []

        if not lines:
            return []

        ext = os.path.splitext(file_path)[1].lower()
        language = SUPPORTED_EXTENSIONS.get(ext, "text")
        filename = os.path.basename(file_path)
        rel_path = os.path.relpath(file_path, BASE_DIR) if file_path.startswith(BASE_DIR) else file_path

        chunks = []
        total_lines = len(lines)
        step = max(1, chunk_lines - overlap_lines)

        for i in range(0, total_lines, step):
            chunk_slice = lines[i:i + chunk_lines]
            chunk_text = "".join(chunk_slice).strip()
            if not chunk_text:
                continue

            start_line = i + 1
            end_line = min(total_lines, i + len(chunk_slice))
            
            # Unique ID based on file path and line numbers
            raw_id = f"{file_path}:{start_line}-{end_line}"
            chunk_id = hashlib.sha256(raw_id.encode("utf-8")).hexdigest()[:20]

            header = f"--- File: {filename} ({language}) [Lines {start_line}-{end_line}] ---\n"
            full_chunk_text = header + chunk_text

            chunks.append({
                "id": chunk_id,
                "text": full_chunk_text,
                "metadata": {
                    "filename": filename,
                    "filepath": file_path,
                    "rel_path": rel_path,
                    "language": language,
                    "start_line": start_line,
                    "end_line": end_line,
                    "timestamp": time.time()
                }
            })

            if end_line >= total_lines:
                break

        return chunks

    def index_file(self, file_path: str) -> int:
        """Indexes an individual source file into ChromaDB."""
        self._ensure_chroma()
        chunks = self.chunk_file(file_path)
        if not chunks or not self.collection:
            return 0

        documents = [c["text"] for c in chunks]
        metadatas = [c["metadata"] for c in chunks]
        ids = [c["id"] for c in chunks]

        try:
            self.collection.upsert(
                documents=documents,
                metadatas=metadatas,
                ids=ids
            )
            return len(chunks)
        except Exception as e:
            print(f"[VectorRAG Error] indexing {file_path}: {e}")
            return 0

    def index_directory(self, target_dir: str, recursive: bool = True) -> Dict[str, Any]:
        """
        Recursively scans target directory for code/script files and indexes into ChromaDB.
        """
        if not os.path.isdir(target_dir):
            return {"status": "error", "message": f"Directory not found: {target_dir}"}

        start_time = time.time()
        scanned_files = 0
        total_chunks = 0
        indexed_files = []

        for root, dirs, files in os.walk(target_dir):
            # Skip hidden / noisy directories
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ["__pycache__", "node_modules", "chroma_db", "dist", "build"]]

            for file in files:
                ext = os.path.splitext(file)[1].lower()
                if ext in SUPPORTED_EXTENSIONS:
                    full_path = os.path.join(root, file)
                    scanned_files += 1
                    chunks_added = self.index_file(full_path)
                    if chunks_added > 0:
                        total_chunks += chunks_added
                        indexed_files.append(os.path.basename(full_path))

        elapsed_ms = round((time.time() - start_time) * 1000, 2)
        return {
            "status": "success",
            "target_dir": target_dir,
            "scanned_files": scanned_files,
            "indexed_files_count": len(indexed_files),
            "total_chunks_indexed": total_chunks,
            "elapsed_ms": elapsed_ms,
            "sample_files": indexed_files[:10]
        }

    def query(self, query_text: str, n_results: int = 4) -> List[Dict[str, Any]]:
        """
        Queries ChromaDB for semantic code snippets matching query_text.
        """
        if not query_text.strip():
            return []
        self._ensure_chroma()
        if not self.collection:
            return []

        try:
            results = self.collection.query(
                query_texts=[query_text],
                n_results=n_results
            )

            hits = []
            if results and results.get("documents") and results["documents"][0]:
                docs = results["documents"][0]
                metas = results["metadatas"][0] if results.get("metadatas") else [{}] * len(docs)
                dists = results["distances"][0] if results.get("distances") else [0.0] * len(docs)
                ids = results["ids"][0] if results.get("ids") else [""] * len(docs)

                for doc, meta, dist, cid in zip(docs, metas, dists, ids):
                    # Convert cosine distance to similarity score
                    sim_score = max(0.0, min(1.0, 1.0 - dist)) if dist is not None else 1.0
                    hits.append({
                        "id": cid,
                        "text": doc,
                        "metadata": meta,
                        "similarity": round(sim_score, 4)
                    })
            return hits
        except Exception as e:
            print(f"[VectorRAG Query Error]: {e}")
            return []

    def format_rag_context(self, query_text: str, n_results: int = 3) -> str:
        """
        Retrieves relevant context and formats it cleanly for LLM system prompt injection.
        """
        hits = self.query(query_text, n_results=n_results)
        # Filter by minimum relevance threshold (40%) to prevent noise/token bloat
        hits = [h for h in hits if h.get("similarity", 0) >= 0.40]
        if not hits:
            return ""

        context_lines = [
            "\n[Local Vector Memory — RAG Retrieved Codebase Context]:",
            "The following snippets from Adeet's projects were retrieved via local semantic search:"
        ]

        for i, hit in enumerate(hits, 1):
            meta = hit.get("metadata", {})
            fn = meta.get("filename", "unknown")
            lang = meta.get("language", "text")
            sl = meta.get("start_line", 1)
            el = meta.get("end_line", "")
            score = hit.get("similarity", 0)

            context_lines.append(f"\n--- Result #{i} ({fn} [{lang}] L{sl}-L{el}, Relevance: {int(score * 100)}%) ---")
            context_lines.append(hit["text"])

        context_lines.append("\n[End of RAG Retrieved Codebase Context]\n")
        return "\n".join(context_lines)

    def get_stats(self) -> Dict[str, Any]:
        """Returns statistics about indexed vector memory."""
        self._ensure_chroma()
        count = 0
        if self.collection:
            try:
                count = self.collection.count()
            except Exception:
                count = 0

        return {
            "status": "ready" if self.collection else "disabled",
            "backend": "ChromaDB Persistent",
            "persist_dir": self.persist_dir,
            "collection": self.collection_name,
            "total_indexed_chunks": count
        }

    def clear(self) -> bool:
        """Wipes the collection for a fresh re-index."""
        self._ensure_chroma()
        if not self.client:
            return False
        try:
            self.client.delete_collection(self.collection_name)
            self.collection = self.client.get_or_create_collection(
                name=self.collection_name,
                metadata={"hnsw:space": "cosine"}
            )
            return True
        except Exception as e:
            print(f"[VectorRAG Clear Error]: {e}")
            return False
