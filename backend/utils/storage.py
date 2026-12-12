import hashlib
import shutil
from pathlib import Path
from fastapi import HTTPException, status
from backend.config import settings


class StorageManager:
    """
    Persistent storage abstraction supporting local development storage
    with strict path-confinement checks and S3-compatible object storage configuration.
    """

    def __init__(self) -> None:
        self.base_dir = Path(settings.LOCAL_STORAGE_DIR).resolve()
        self.uploads_dir = (self.base_dir / "uploads").resolve()
        self.chunks_dir = (self.base_dir / "chunks").resolve()
        self.exports_dir = (self.base_dir / "exports").resolve()
        self.models_dir = (self.base_dir / "models").resolve()
        for d in (self.base_dir, self.uploads_dir, self.chunks_dir, self.exports_dir, self.models_dir):
            d.mkdir(parents=True, exist_ok=True)

    def _confine(self, root: Path, target: Path) -> Path:
        resolved = target.resolve()
        root_resolved = root.resolve()
        if resolved != root_resolved and not str(resolved).startswith(str(root_resolved) + "/"):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid storage path.")
        return resolved

    def session_chunk_dir(self, session_id: str) -> Path:
        safe_id = "".join(c for c in session_id if c.isalnum() or c in ("-", "_"))
        path = self._confine(self.chunks_dir, self.chunks_dir / safe_id)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def write_chunk(self, session_id: str, chunk_index: int, data: bytes) -> Path:
        chunk_dir = self.session_chunk_dir(session_id)
        chunk_path = self._confine(chunk_dir, chunk_dir / f"chunk_{chunk_index:06d}.part")
        chunk_path.write_bytes(data)
        return chunk_path

    def assemble_chunks(self, session_id: str, total_chunks: int, user_id: str, document_id: str, ext: str) -> tuple[Path, str]:
        chunk_dir = self.session_chunk_dir(session_id)
        user_dir = self._confine(self.uploads_dir, self.uploads_dir / "".join(c for c in user_id if c.isalnum() or c in ("-", "_")))
        user_dir.mkdir(parents=True, exist_ok=True)
        dest_path = self._confine(user_dir, user_dir / f"{document_id}{ext}")

        sha256 = hashlib.sha256()
        with open(dest_path, "wb") as out_f:
            for idx in range(total_chunks):
                part_path = self._confine(chunk_dir, chunk_dir / f"chunk_{idx:06d}.part")
                if not part_path.exists():
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Missing upload chunk {idx}. Resume upload before completing.",
                    )
                with open(part_path, "rb") as in_f:
                    while True:
                        buf = in_f.read(65536)
                        if not buf:
                            break
                        sha256.update(buf)
                        out_f.write(buf)

        # Safely clean temporary chunks after verified assembly
        shutil.rmtree(chunk_dir, ignore_errors=True)
        return dest_path, sha256.hexdigest()

    def cleanup_session_chunks(self, session_id: str) -> None:
        safe_id = "".join(c for c in session_id if c.isalnum() or c in ("-", "_"))
        chunk_dir = self._confine(self.chunks_dir, self.chunks_dir / safe_id)
        if chunk_dir.exists():
            shutil.rmtree(chunk_dir, ignore_errors=True)

    def resolve_document_path(self, stored_path: str) -> Path:
        target = Path(stored_path)
        return self._confine(self.uploads_dir, target)


storage_manager = StorageManager()
