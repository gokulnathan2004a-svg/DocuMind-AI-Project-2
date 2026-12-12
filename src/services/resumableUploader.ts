import { apiJson, ApiError, fetchWithRetry } from './apiClient';
import type { LocalUploadTask, UploadSession } from '../types';

const DB_NAME = 'documind_staging_v1';
const STORE_NAME = 'staged_uploads';

function openStagingDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, 1);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(STORE_NAME)) {
        db.createObjectStore(STORE_NAME, { keyPath: 'localId' });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

export async function saveStagedTask(task: LocalUploadTask): Promise<void> {
  try {
    const db = await openStagingDb();
    const tx = db.transaction(STORE_NAME, 'readwrite');
    tx.objectStore(STORE_NAME).put({
      localId: task.localId,
      batchId: task.batchId,
      file: task.file,
      filename: task.filename,
      mimeType: task.mimeType,
      fileSize: task.fileSize,
      fileSha256: task.fileSha256,
      sessionId: task.sessionId,
      documentId: task.documentId,
      duplicateOfId: task.duplicateOfId,
      chunkSize: task.chunkSize,
      totalChunks: task.totalChunks,
      uploadedChunks: task.uploadedChunks,
      status: task.status,
      attempts: task.attempts,
      errorMessage: task.errorMessage,
      isRetryable: task.isRetryable,
      createdAt: task.createdAt,
    });
    await new Promise<void>((res, rej) => {
      tx.oncomplete = () => res();
      tx.onerror = () => rej(tx.error);
    });
  } catch {
    // IndexedDB may be unavailable in restricted contexts; continue in memory
  }
}

export async function loadStagedTasks(): Promise<LocalUploadTask[]> {
  try {
    const db = await openStagingDb();
    const tx = db.transaction(STORE_NAME, 'readonly');
    const req = tx.objectStore(STORE_NAME).getAll();
    return await new Promise((resolve, reject) => {
      req.onsuccess = () => resolve((req.result || []) as LocalUploadTask[]);
      req.onerror = () => reject(req.error);
    });
  } catch {
    return [];
  }
}

export async function removeStagedTask(localId: string): Promise<void> {
  try {
    const db = await openStagingDb();
    const tx = db.transaction(STORE_NAME, 'readwrite');
    tx.objectStore(STORE_NAME).delete(localId);
  } catch {
    // ignore
  }
}

export async function sha256Buffer(buffer: ArrayBuffer): Promise<string> {
  const hashBuf = await crypto.subtle.digest('SHA-256', buffer);
  const bytes = new Uint8Array(hashBuf);
  return Array.from(bytes)
    .map((b) => b.toString(16).padStart(2, '0'))
    .join('');
}

export async function sha256FileStreaming(file: File): Promise<string> {
  // For large files, read entire buffer cleanly in modern browsers (up to 50MB default limit)
  const buf = await file.arrayBuffer();
  return sha256Buffer(buf);
}

export async function runResumableFileUpload(
  task: LocalUploadTask,
  onProgress: (updated: LocalUploadTask) => void,
  signal?: AbortSignal,
): Promise<LocalUploadTask> {
  let current = { ...task };

  const emit = async (patch: Partial<LocalUploadTask>) => {
    current = { ...current, ...patch };
    onProgress(current);
    await saveStagedTask(current);
  };

  try {
    if (!current.file) {
      throw new ApiError('Local file handle unavailable. Re-select the file to resume.', 400, false);
    }

    if (!current.fileSha256) {
      await emit({ status: 'hashing', errorMessage: undefined });
      const fileHash = await sha256FileStreaming(current.file);
      await emit({ fileSha256: fileHash });
    }

    // Create or resume server upload session
    const session = await apiJson<UploadSession>('/api/uploads/sessions', {
      method: 'POST',
      signal,
      body: JSON.stringify({
        filename: current.filename,
        mime_type: current.mimeType || 'application/octet-stream',
        file_size: current.fileSize,
        file_sha256: current.fileSha256,
        chunk_size: current.chunkSize,
        batch_id: current.batchId,
      }),
    });

    if (session.status === 'completed' && session.document_id) {
      await emit({
        sessionId: session.id,
        documentId: session.document_id,
        uploadedChunks: session.total_chunks,
        totalChunks: session.total_chunks,
        status: 'completed',
      });
      await removeStagedTask(current.localId);
      return current;
    }

    const receivedSet = new Set(session.received_chunks || []);
    await emit({
      sessionId: session.id,
      totalChunks: session.total_chunks,
      uploadedChunks: receivedSet.size,
      duplicateOfId: session.duplicate_of_document_id,
      status: 'uploading',
      errorMessage: undefined,
    });

    for (let idx = 0; idx < session.total_chunks; idx++) {
      if (signal?.aborted) {
        await emit({ status: 'cancelled', errorMessage: 'Cancelled by user' });
        return current;
      }
      if (receivedSet.has(idx)) {
        continue;
      }

      const start = idx * current.chunkSize;
      const end = Math.min(current.fileSize, start + current.chunkSize);
      const slice = current.file.slice(start, end);
      const buf = await slice.arrayBuffer();
      const chunkSha = await sha256Buffer(buf);

      const res = await fetchWithRetry(
        `/api/uploads/sessions/${session.id}/chunks/${idx}`,
        {
          method: 'PUT',
          signal,
          headers: {
            'Content-Type': 'application/octet-stream',
            'X-Chunk-SHA256': chunkSha,
          },
          body: buf,
        },
        3,
        600,
      );
      const updatedSession = (await res.json()) as UploadSession;
      await emit({
        uploadedChunks: updatedSession.received_chunks.length,
      });
    }

    await emit({ status: 'completing' });
    const completion = await apiJson<{ status: string; document_id: string }>(
      `/api/uploads/sessions/${session.id}/complete`,
      { method: 'POST', signal },
    );

    await emit({
      documentId: completion.document_id,
      status: 'queued',
    });
    await removeStagedTask(current.localId);
    return current;
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      await emit({ status: 'cancelled', errorMessage: 'Cancelled by user', isRetryable: true });
      return current;
    }
    const isApiErr = err instanceof ApiError;
    const retryable = isApiErr ? err.retryable : true;
    const offline = isApiErr && err.status === 0;
    await emit({
      status: offline ? 'paused_offline' : 'failed',
      attempts: current.attempts + 1,
      errorMessage: err instanceof Error ? err.message : 'Upload failed',
      isRetryable: retryable,
    });
    return current;
  }
}
