import { useCallback, useEffect, useRef, useState } from "react";
import { FileText, RefreshCw, Trash2, Upload } from "lucide-react";
import { api, ApiError } from "../api/client";
import type { DocumentRow, IngestResult, Stats } from "../api/types";
import { Empty, ErrorBox, Loading } from "../components/States";

interface UploadState {
  name: string;
  status: "uploading" | "indexed" | "unchanged" | "duplicate" | "error";
  detail?: string;
}

function describe(err: unknown): string {
  if (err instanceof ApiError && err.status === 403) return "Your account can view documents but not change them.";
  return err instanceof Error ? err.message : "Something went wrong.";
}

export function KnowledgeBase() {
  const [docs, setDocs] = useState<DocumentRow[] | null>(null);
  const [stats, setStats] = useState<Stats | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [uploads, setUploads] = useState<UploadState[]>([]);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);

  const refresh = useCallback(async () => {
    try {
      const [list, s] = await Promise.all([api.documents(), api.stats()]);
      setDocs(list.documents);
      setStats(s);
      setError(null);
    } catch (e) {
      setError(describe(e));
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  async function uploadFiles(files: FileList | null) {
    if (!files || files.length === 0) return;
    setBusy(true);
    setNotice(null);
    for (const file of Array.from(files)) {
      setUploads((u) => [...u, { name: file.name, status: "uploading" }]);
      try {
        const r: IngestResult = await api.upload(file);
        setUploads((u) => u.map((x) => (x.name === file.name && x.status === "uploading" ? { ...x, status: r.status, detail: r.detail || undefined } : x)));
      } catch (e) {
        setUploads((u) => u.map((x) => (x.name === file.name && x.status === "uploading" ? { ...x, status: "error", detail: describe(e) } : x)));
      }
    }
    if (input.current) input.current.value = "";
    setBusy(false);
    await refresh();
  }

  async function reindex() {
    setBusy(true);
    setNotice(null);
    try {
      const r = await api.reindex();
      const failed = r.results.filter((x) => x.status === "error").length;
      setNotice("Re-index finished: " + r.documents + " documents, " + r.chunks + " chunks" + (failed ? ", " + failed + " file(s) could not be indexed." : "."));
      await refresh();
    } catch (e) {
      setError(describe(e));
    } finally {
      setBusy(false);
    }
  }

  async function remove(name: string) {
    if (!window.confirm("Delete " + name + " and all of its indexed chunks?")) return;
    setBusy(true);
    try {
      const r = await api.remove(name);
      setNotice("Deleted " + r.file + " (" + r.chunks_removed + " chunks removed).");
      await refresh();
    } catch (e) {
      setError(describe(e));
    } finally {
      setBusy(false);
    }
  }

  if (error && !docs) return <ErrorBox message={error} onRetry={() => void refresh()} />;
  if (!docs || !stats) return <Loading label="Loading documents" />;

  return (
    <div className="page">
      <div className="stat-grid stat-grid--two">
        <div className="card stat">
          <FileText size={18} aria-hidden="true" />
          <div className="stat__value">{stats.documents}</div>
          <div className="stat__label">Documents</div>
        </div>
        <div className="card stat">
          <FileText size={18} aria-hidden="true" />
          <div className="stat__value">{stats.chunks}</div>
          <div className="stat__label">Chunks</div>
        </div>
      </div>

      <section className="card">
        <div className="section-head">
          <h2 className="section-title">Upload</h2>
          <button type="button" className="btn" onClick={() => void reindex()} disabled={busy}>
            <RefreshCw size={14} aria-hidden="true" /> Re-index all
          </button>
        </div>
        <label className="dropzone">
          <Upload size={20} aria-hidden="true" />
          <span>Choose PDF, DOCX, MD, or TXT files (up to 20 MB each)</span>
          <input
            ref={input}
            type="file"
            multiple
            accept=".pdf,.docx,.md,.txt"
            disabled={busy}
            onChange={(e) => void uploadFiles(e.target.files)}
          />
        </label>
        {uploads.length > 0 && (
          <ul className="list">
            {uploads.map((u, i) => (
              <li key={u.name + i} className="list__row">
                <span className="list__main">{u.name}</span>
                <span className={"pill pill--" + u.status}>{u.status}</span>
                {u.detail && <span className="list__detail">{u.detail}</span>}
              </li>
            ))}
          </ul>
        )}
        {notice && <div className="notice" role="status">{notice}</div>}
        {error && <ErrorBox message={error} />}
      </section>

      <section className="card">
        <h2 className="section-title">Indexed documents</h2>
        {docs.length === 0 ? (
          <Empty title="No documents indexed yet" hint="Upload a file above. It is parsed, chunked, and embedded on this machine." />
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>File</th>
                  <th>Chunks</th>
                  <th>Pages</th>
                  <th>On disk</th>
                  <th aria-label="Actions" />
                </tr>
              </thead>
              <tbody>
                {docs.map((d) => (
                  <tr key={d.file}>
                    <td className="mono">{d.file}</td>
                    <td>{d.chunks}</td>
                    <td>{d.pages || "-"}</td>
                    <td>{d.on_disk ? "yes" : "no"}</td>
                    <td className="table__actions">
                      <button type="button" className="icon-btn" aria-label={"Delete " + d.file} onClick={() => void remove(d.file)} disabled={busy}>
                        <Trash2 size={14} aria-hidden="true" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
