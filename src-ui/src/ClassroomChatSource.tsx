import { useEffect, useRef, useState } from "react";
import { api } from "./api";

type Selection = { session_id: number; messages: Array<{ id: number; role: string; content: string }>; source_refs: string[] };
type Preview = { selection: Selection; fingerprint: string };
const TEACHER = { claimed_speaker: "Aleks", channel: "desktop", authentication_strength: "local_desktop_session", purpose: "classroom_teaching", attribution_source: "selected_chat_classroom_ui" };
export default function ClassroomChatSource({ sessionId, messageId, previousId, onClose, onOpen }: { sessionId: number; messageId: number; previousId?: number; onClose: () => void; onOpen: (id: number) => void }) {
  const [context, setContext] = useState(false);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const active = useRef(true);
  const submitting = useRef(false);
  useEffect(() => { active.current = true; const node = dialog.current; node?.showModal(); return () => { active.current = false; node?.close(); }; }, []);
  useEffect(() => {
    const controller = new AbortController(); setPreview(null); setError("");
    api<Preview>("/api/classroom/preview-chat", { method: "POST", signal: controller.signal, body: JSON.stringify({ session_id: sessionId, message_ids: context && previousId ? [previousId, messageId] : [messageId], speaker_envelope: TEACHER }) })
      .then(value => { if (!controller.signal.aborted) setPreview(value); }).catch(err => { if (!controller.signal.aborted) setError(String(err)); });
    return () => controller.abort();
  }, [sessionId, messageId, previousId, context]);
  async function open() {
    if (!preview || submitting.current) return;
    submitting.current = true; setBusy(true); setError("");
    try {
      const value = await api<{ item: { id: number } }>("/api/classroom/from-chat", { method: "POST", body: JSON.stringify({ session_id: preview.selection.session_id, message_ids: preview.selection.messages.map(item => item.id), preview_fingerprint: preview.fingerprint, speaker_envelope: TEACHER }) });
      if (active.current) onOpen(value.item.id);
    } catch (err) { if (active.current) setError(String(err)); }
    finally { submitting.current = false; if (active.current) setBusy(false); }
  }
  return <dialog ref={dialog} className="classroomSourceDialog organicPane" aria-labelledby="classroomSourceTitle" onCancel={event => { event.preventDefault(); if (!busy) onClose(); }}>
    <h2 id="classroomSourceTitle">Bring this moment to Classroom</h2>
    <p>Only the messages shown below will become source context. They are separate from Selene's new responses and learning evidence.</p>
    {previousId ? <label className="classroomCheck"><input type="checkbox" checked={context} disabled={busy} onChange={event => setContext(event.target.checked)} />Include the preceding message for context</label> : null}
    {preview?.selection.messages.map(item => <blockquote key={item.id}><strong>{item.role === "selene" ? "Selene" : "Original speaker"} · message {item.id}</strong><p>{item.content}</p></blockquote>)}
    {error ? <p role="alert">{error}</p> : null}
    {!preview && !error ? <p role="status">Reading the selected source…</p> : null}
    <div className="classroomActions"><button onClick={() => void open()} disabled={!preview || busy}>Open Classroom with this selection</button><button onClick={onClose} disabled={busy}>Cancel</button></div>
  </dialog>;
}
