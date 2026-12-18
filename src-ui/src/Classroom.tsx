import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { api } from "./api";
import ClassroomEvidence from "./ClassroomEvidence";
import ClassroomCausalModel, { type CausalModel } from "./ClassroomCausalModel";
import ClassroomInterpretation, { type RelationshipProposal } from "./ClassroomInterpretation";

type LessonKey = "principle" | "why" | "scope" | "limit" | "example" | "counterexample" | "when_purpose" | "preferred_action";
type Lesson = Record<LessonKey, string> & { causal_model?: CausalModel };
type Session = { id: number; title: string; status: string; classification: string; concept_id: number | null; study_session_id: number | null; lesson: Lesson; lesson_fingerprint: string; evidence: Record<string, unknown>; practice_enabled: number };
type StudyOrigin = { study_session_id: number; question_id: number; question_text: string; formation_state: string; uncertainty_context: string; current_understanding: string; uncertainties: string[]; source_refs: string[]; question_status: string; returned_answer_message_id: number | null; teaching_candidate_id: number | null; linked_ponderings: Array<{ id: number; current_fit: string; missing_bridge: string }> };
type Detail = { chat_origin?: { messages: Array<{ id: number; role: string; content: string }>; source_refs: string[] } | null; item: Session; study_origin?: StudyOrigin | null; messages: Array<{ id: number; role: string; content: string; classroom: { kind?: string; missing_field?: string; artifact_provenance?: { lesson_fingerprint: string }; clarification?: { scope?: string }; decision?: { scenario?: string; relationship_proposal?: RelationshipProposal } } }>; lifecycle: { item: Record<string, unknown> } | null };
type Summary = Pick<Session, "id" | "title" | "status">;
type PendingApplication = { scenario: string; state: string; question_message_id: number; current_understanding: string; why_it_matters: string; missing_field?: string };
const EMPTY: Lesson = { principle: "", why: "", scope: "", limit: "", example: "", counterexample: "", when_purpose: "", preferred_action: "" };
const FIELDS: Array<[LessonKey, string, string]> = [
  ["principle", "The distinction", "What are we trying to understand?"],
  ["why", "Why it matters", "What consequence or purpose explains the choice?"],
  ["scope", "Where it applies", "Which context makes this useful?"],
  ["limit", "Where it stops", "What remains uncertain, or calls for a different choice?"],
  ["example", "An example", "Describe a situation where it fits."],
  ["counterexample", "A nearby contrast", "Describe a situation where it does not fit."],
];
const TEACHER = { claimed_speaker: "Aleks", channel: "desktop", authentication_strength: "local_desktop_session", purpose: "classroom_teaching", attribution_source: "resident_classroom_ui" };

export default function Classroom({ initialClassroomId, onStudy, onDream }: { initialClassroomId?: number; onStudy: (sessionId: number) => Promise<void>; onDream: () => void }) {
  const [sessions, setSessions] = useState<Summary[]>([]);
  const [view, setView] = useState<Detail | null>(null);
  const [topic, setTopic] = useState("");
  const [message, setMessage] = useState("");
  const [lesson, setLesson] = useState<Lesson>(EMPTY);
  const [classification, setClassification] = useState("unclear");
  const [action, setAction] = useState("discuss");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [sourceReviewed, setSourceReviewed] = useState(false);
  const [useInChat, setUseInChat] = useState(false);
  const [revisionReason, setRevisionReason] = useState("");
  const [clarificationPurpose, setClarificationPurpose] = useState("");
  const [clarificationReason, setClarificationReason] = useState("");
  const inFlight = useRef(false);
  const requestId = useRef(0);
  const activeRef = useRef(true);
  const transcript = useRef<HTMLDivElement>(null);
  const followNextReply = useRef(false);
  const messageInput = useRef<HTMLTextAreaElement>(null);
  const lessonNotes = useRef<HTMLDetailsElement>(null);

  useEffect(() => {
    activeRef.current = true;
    const controller = new AbortController();
    api<{ items: Summary[] }>("/api/classroom/sessions", { signal: controller.signal })
      .then(result => { if (activeRef.current) setSessions(result.items); })
      .catch(err => { if (!controller.signal.aborted) setError(String(err)); });
    return () => { activeRef.current = false; controller.abort(); requestId.current += 1; };
  }, []);

  useEffect(() => {
    if (!initialClassroomId) return;
    const current = ++requestId.current;
    const controller = new AbortController();
    api<Detail>(`/api/classroom/session?classroom_id=${initialClassroomId}`, { signal: controller.signal })
      .then(result => { if (current === requestId.current) receive(result); }).catch(err => { if (!controller.signal.aborted) setError(String(err)); });
    return () => controller.abort();
  }, [initialClassroomId]);

  useLayoutEffect(() => {
    if (!followNextReply.current) return;
    followNextReply.current = false;
    const log = transcript.current;
    if (log) log.scrollTop = log.scrollHeight;
  }, [view]);

  function receive(result: Detail, followReply = false) {
    if (!activeRef.current) return;
    followNextReply.current = followReply;
    setView(result);
    setLesson({ ...EMPTY, ...result.item.lesson });
    setClassification(result.item.classification);
    setUseInChat(Boolean(result.item.practice_enabled));
    setSourceReviewed(false);
    setClarificationPurpose("");
    setClarificationReason("");
    setSessions(current => [{ id: result.item.id, title: result.item.title, status: result.item.status }, ...current.filter(item => item.id !== result.item.id)]);
  }

  async function run(work: () => Promise<void>) {
    if (inFlight.current) return;
    inFlight.current = true;
    requestId.current += 1;
    setBusy(true); setError("");
    try { await work(); }
    catch (err) { if (activeRef.current) setError(err instanceof Error ? err.message : String(err)); }
    finally { inFlight.current = false; if (activeRef.current) setBusy(false); }
  }

  async function post(path: string, values: Record<string, unknown> = {}) {
    return api<Detail>(`/api/classroom/${path}`, { method: "POST", body: JSON.stringify({ classroom_id: view?.item.id, speaker_envelope: TEACHER, ...values }) });
  }

  async function open(id: number) {
    await run(async () => {
      const current = requestId.current;
      const result = await api<Detail>(`/api/classroom/session?classroom_id=${id}`);
      if (activeRef.current && requestId.current === current) { receive(result); setMessage(""); }
    });
  }

  async function saveDraft() {
    if (!view?.item.concept_id) return post("update", { lesson, classification });
    if (draftChanged) throw new Error("Keep the revised working notes before continuing this lesson.");
    return view;
  }

  async function send(mode = action) {
    if (!view || view.item.status !== "active") return;
    const content = mode === "reflect" ? "Explain the distinction, its reason and its limits in your own words." : message.trim();
    if (!content) return;
    await run(async () => {
      await saveDraft();
      const result = await post("send", { text: content, action: mode });
      if (!activeRef.current) return;
      receive(result, true);
      if (mode !== "reflect") setMessage("");
    });
  }

  const stages = view?.lifecycle?.item;
  const reviewed = stages?.approval_status === "approved_by_aleks";
  const ready = ["acquire_status", "integrate_status", "express_status"].every(key => stages?.[key] === "complete");
  const active = view?.item.status === "active";
  const pending = view?.item.evidence.pending_application as PendingApplication | undefined;
  const draftChanged = Boolean(view && (classification !== view.item.classification || Object.keys(EMPTY).some(key => lesson[key as LessonKey] !== (view.item.lesson[key as LessonKey] || "")) || JSON.stringify(lesson.causal_model) !== JSON.stringify(view.item.lesson.causal_model)));
  const gapField = pending?.missing_field || "purpose";
  const gapOptions: Record<string, string[]> = { purpose: ["exploration", "evaluation", "clarification"], stage: ["unfinished", "ready"], evidence: ["unexamined", "supported", "conflicting"], correction_scope: ["timing", "premise", "scope"], relation_interpretation: ["causal", "association"] };

  async function resolveApplication(defer = false) {
    if (!pending || !active || draftChanged) return;
    await run(async () => {
      receive(await post("send", {
        action: defer ? "defer_application" : "clarify_application",
        text: defer ? "Leave this example open for later." : clarificationReason.trim(),
        clarification_purpose: clarificationPurpose,
        clarification_value: clarificationPurpose,
        question_message_id: pending.question_message_id,
      }), true);
    });
  }

  return <section className="seleneLivingSurface classroomSurface">
    <div className="frontSurfaceHeader">
      <div><span className="modeLine">understand · question · apply · revisit</span><h2>Classroom</h2></div>
      <p>A place for you and Selene to work through a thought together.</p>
    </div>
    <div className="classroomLayout">
      <aside className="organicPane classroomSessions" aria-label="Classroom conversations">
        <h3>Begin with a topic</h3>
        <form onSubmit={event => { event.preventDefault(); void run(async () => {
          const result = await post("start", { title: topic.trim() });
          if (activeRef.current) { receive(result); setTopic(""); setMessage(""); }
        }); }}>
          <label htmlFor="classroomTopic">What shall we work on?</label>
          <input id="classroomTopic" value={topic} maxLength={240} onChange={event => setTopic(event.target.value)} placeholder="A question, an idea, a distinction…" />
          <button disabled={busy || !topic.trim()} type="submit">Open a classroom</button>
        </form>
        <h3>Return to a conversation</h3>
        {sessions.length ? sessions.map(item => <button type="button" key={item.id} disabled={busy} aria-current={view?.item.id === item.id ? "page" : undefined} onClick={() => void open(item.id)}>
          <strong>{item.title}</strong><span>{item.status}</span>
        </button>) : <p className="plainHelp">Your classroom conversations will appear here.</p>}
      </aside>
      <div className="classroomMain">
        {error ? <p role="alert" className="classroomError">{error}</p> : null}
        {view ? <>
          <div className="classroomHeading"><h3>{view.item.title}</h3>
            <button type="button" disabled={busy} onClick={() => void run(async () => receive(await post("update", { session_state: active ? "paused" : "active" })))}>{active ? "Pause" : "Resume"}</button>
            <span role="status">{busy ? "Working…" : view.item.status}</span>
          </div>
          <nav className="classroomActions classroomJump" aria-label="Classroom shortcuts">
            <button type="button" disabled={busy || !active} onClick={() => {
              messageInput.current?.scrollIntoView({ block: "center" });
              messageInput.current?.focus({ preventScroll: true });
            }}>Jump to your turn</button>
            <button type="button" onClick={() => {
              const notes = lessonNotes.current;
              if (!notes) return;
              notes.open = true;
              notes.scrollIntoView({ block: "start" });
              notes.querySelector("summary")?.focus({ preventScroll: true });
            }}>Jump to lesson notes</button>
          </nav>
          {view.chat_origin ? <aside className="organicPane" aria-label="Selected Chat example"><h4>The moment we selected</h4><p>Original source context; these messages are not new learner evidence.</p>{view.chat_origin.messages.map(item => <blockquote key={item.id}><strong>{item.role === "selene" ? "Selene" : "Original speaker"} · message {item.id}</strong><p>{item.content}</p></blockquote>)}</aside> : null}
          {view.study_origin ? <aside className="organicPane classroomStudyOrigin" aria-label="Original Study question">
            <h4>Continuing a Study question</h4><p>{view.study_origin.question_text || "The question is still finding its words."}</p>
            {view.study_origin.current_understanding ? <p><strong>Understanding recorded in Study: </strong>{view.study_origin.current_understanding}</p> : null}
            {view.study_origin.uncertainty_context ? <p><strong>What remains unclear: </strong>{view.study_origin.uncertainty_context}</p> : null}
            {view.study_origin.linked_ponderings?.length ? <details><summary>Linked Study reflections — still provisional</summary>{view.study_origin.linked_ponderings.map(thread => <div key={thread.id}><p>{thread.current_fit}</p><p>{thread.missing_bridge}</p></div>)}</details> : null}
            <p className="plainHelp">{view.study_origin.returned_answer_message_id ? "An answer has returned to Study. Its general use still requires teaching review." : "Discuss first. Choose one of your recorded replies below when it is ready to return as your answer."}</p>
            <button type="button" disabled={busy} onClick={() => void run(async () => { if (view.study_origin) await onStudy(view.study_origin.study_session_id); })}>Return to the original Study session</button>
          </aside> : null}
          <div key={view.item.id} className="classroomTranscript" ref={transcript} tabIndex={0} role="log" aria-label="Classroom conversation" aria-live="polite" aria-busy={busy}>
            {view.messages.length ? view.messages.map(item => <article key={item.id} className={`classroomMessage ${item.role === "selene" ? "learner" : "teacher"}`}>
              <strong>{item.role === "selene" ? "Selene" : "Aleks"}</strong>
              {item.classroom.clarification?.scope === "this_application_only" ? <p className="plainHelp">Returning to: {item.classroom.decision?.scenario}</p> : null}
              <p>{item.content}</p>
              {item.classroom.decision?.relationship_proposal ? <ClassroomInterpretation
                messageId={item.id} proposal={item.classroom.decision.relationship_proposal}
                current={item.classroom.artifact_provenance?.lesson_fingerprint === view.item.lesson_fingerprint}
                disabled={busy || !active || draftChanged} reviewed={reviewed}
                onAdopt={async (interpretation_message_id, reason) => { await run(async () => {
                  receive(await post(reviewed ? "reopen" : "update", { interpretation_message_id, reason, revision_reason: reason }));
                }); }} /> : null}
              {view.study_origin?.question_status === "open" && item.role === "user" ? <button type="button" disabled={busy || !active} onClick={() => void run(async () => receive(await post("study-answer", { message_id: item.id })))}>Return this answer to Study</button> : null}
              {item.classroom.kind === "question" ? <span className="plainHelp">A question to work through together</span> : null}
            </article>) : <p className="plainHelp">Start the conversation in your own words. You can collect the lesson's reason and examples as they become clear.</p>}
          </div>
          {pending ? <details className="organicPane classroomClarification" open={pending.state !== "deferred"}>
            <summary>{pending.state === "deferred" ? "An example we kept open" : "A distinction to clarify together"}</summary>
            <blockquote>{pending.scenario}</blockquote>
            <p>{pending.current_understanding}</p>
            <p className="plainHelp">{pending.why_it_matters}</p>
            {draftChanged ? <p className="plainHelp">The working lesson has changed. Keep the revised notes and try the example again.</p> : null}
            <fieldset disabled={busy || !active || draftChanged}>
              {gapOptions[gapField] ? <label htmlFor="applicationPurpose">{gapField === "purpose" ? "Purpose of this example" : `Clarify ${gapField.replace(/_/g, " ")}`}<select id="applicationPurpose" value={clarificationPurpose} onChange={event => setClarificationPurpose(event.target.value)}>
                <option value="">Still unclear</option>{gapOptions[gapField].map(value => <option key={value} value={value}>{value}</option>)}
              </select></label> : null}
              <label htmlFor="applicationExplanation">{gapField === "relational_basis" ? "What changes, and under what condition?" : "Why this distinction fits"}<textarea id="applicationExplanation" value={clarificationReason} onChange={event => setClarificationReason(event.target.value)} maxLength={2400} rows={2} placeholder={gapField === "relational_basis" ? "For example: the recorded outcome changes when the proposed condition changes." : "Explain the relevant context."} /></label>
              <div className="classroomActions"><button type="button" disabled={(!clarificationPurpose && gapField !== "relational_basis") || !clarificationReason.trim()} onClick={() => void resolveApplication()}>Apply to this same example</button>
              {pending.state !== "deferred" ? <button type="button" onClick={() => void resolveApplication(true)}>Leave this open</button> : null}</div>
            </fieldset>
            <p className="plainHelp">This clarification belongs to this example. The lesson's broader scope still needs review.</p>
          </details> : null}
          <form className="classroomComposer" onSubmit={event => { event.preventDefault(); void send(); }}>
            <label htmlFor="classroomMessage">Your turn</label>
            <textarea id="classroomMessage" ref={messageInput} value={message} onChange={event => setMessage(event.target.value)} maxLength={2400} disabled={busy || !active} rows={3} placeholder={action === "apply" ? "Describe a different situation, or a nearby counterexample…" : "Explain, ask, explore, or answer Selene's question…"} />
            <div className="classroomActions"><label>Work together by <select value={action} onChange={event => setAction(event.target.value)} disabled={busy || !active}>
              <option value="discuss">discussing</option><option value="apply">trying a different situation</option>
            </select></label><button type="submit" disabled={busy || !active || !message.trim()}>Send</button>
            <button type="button" disabled={busy || !active} onClick={() => void send("reflect")}>What do you understand so far?</button></div>
          </form>
          <details className="organicPane classroomLesson" ref={lessonNotes}>
            <summary>The lesson we are shaping</summary>
            <p className="plainHelp">Collect the reason, scope and contrasts here. This first practice connects conversational purpose to a choice of action.</p>
            <fieldset disabled={busy}>
              <label>What kind of moment is this? <select value={classification} onChange={event => setClassification(event.target.value)}>
                <option value="unclear">Still understanding it</option><option value="context">Missing context</option><option value="conceptual">A conceptual distinction</option><option value="judgment">Conversational judgment</option><option value="knowledge">A knowledge correction</option><option value="engineering">An engineering defect</option><option value="ordinary_variation">Ordinary variation or disagreement</option>
              </select></label>
              {FIELDS.map(([key, label, placeholder]) => <label key={key} htmlFor={`classroom-${key}`}>{label}<textarea id={`classroom-${key}`} rows={2} value={lesson[key]} placeholder={placeholder} maxLength={1800} onChange={event => setLesson(current => ({ ...current, [key]: event.target.value }))} /></label>)}
              <div className="classroomRule"><label>When the purpose is <select value={lesson.when_purpose} onChange={event => setLesson(current => ({ ...current, when_purpose: event.target.value }))}>
                <option value="">Choose a purpose</option><option value="exploration">exploration</option><option value="evaluation">evaluation</option><option value="clarification">clarification</option>
              </select></label><label>The useful action is <select value={lesson.preferred_action} onChange={event => setLesson(current => ({ ...current, preferred_action: event.target.value }))}>
                <option value="">Choose an action</option><option value="explore">develop a provisional possibility</option><option value="evaluate">examine support and counterexamples</option><option value="clarify">identify the missing distinction</option>
              </select></label></div>
              <ClassroomCausalModel value={lesson.causal_model} purpose={lesson.when_purpose} onChange={causal_model => setLesson(current => ({ ...current, causal_model }))} />
              {!view.item.concept_id ? <button type="button" onClick={() => void run(async () => receive(await post("update", { lesson, classification })))}>Keep these working notes</button> : <>
                <label htmlFor="classroomRevision">Why are we revisiting this lesson?</label><input id="classroomRevision" value={revisionReason} onChange={event => setRevisionReason(event.target.value)} />
                {!reviewed ? <button type="button" disabled={!draftChanged || revisionReason.trim().length < 12} onClick={() => void run(async () => { receive(await post("update", { lesson, classification, revision_reason: revisionReason.trim() })); setRevisionReason(""); })}>Keep revised working notes</button> : null}
                <button type="button" disabled={!reviewed || !revisionReason.trim()} onClick={() => void run(async () => { receive(await post("reopen", { lesson, reason: revisionReason.trim() })); setRevisionReason(""); })}>Reopen with the revised card</button>
              </>}
            </fieldset>
          </details>
          <details className="organicPane classroomReview">
            <summary>Review, retain, or keep exploring</summary>
            <p className="plainHelp">A reconstruction, a different application and a counterexample make the evidence reviewable. They do not establish unlimited understanding.</p>
            <ul><li>Reconstruction: {view.item.evidence.reconstruction ? "recorded" : "still to explore"}</li><li>Different application: {view.item.evidence.application ? "recorded" : "still to explore"}</li><li>Counterexample: {view.item.evidence.counterapplication ? "recorded" : "still to explore"}</li></ul>
            <ClassroomEvidence evidence={view.item.evidence} stages={stages} />
            <label className="classroomCheck"><input type="checkbox" checked={reviewed || sourceReviewed} onChange={event => setSourceReviewed(event.target.checked)} disabled={busy || reviewed} />I have reviewed the meaning, source alignment, scope and limits.</label>
            <button type="button" disabled={busy || reviewed || !sourceReviewed} onClick={() => void run(async () => { await saveDraft(); receive(await post("review", { source_alignment: true })); })}>Prepare the teaching review</button>
            {stages ? <p>Acquire: {String(stages.acquire_status).replace(/_/g, " ")} · Integrate: {String(stages.integrate_status).replace(/_/g, " ")} · Express: {String(stages.express_status).replace(/_/g, " ")}</p> : null}
            <label className="classroomCheck"><input type="checkbox" checked={useInChat} onChange={event => setUseInChat(event.target.checked)} disabled={busy || reviewed} />Use this reviewed method in desktop conversation with me when its represented conditions fit.</label>
            <button type="button" disabled={busy || !ready || reviewed || draftChanged} onClick={() => void run(async () => receive(await post("approve", { aleks_approved: true, use_in_chat: useInChat })))}>{reviewed ? "Reviewed lesson retained" : "Approve this reviewed lesson"}</button>
            <div className="classroomActions"><button type="button" disabled={busy || !reviewed} onClick={() => void run(async () => { const result = await post("study"); receive(result); if (result.item.study_session_id) await onStudy(result.item.study_session_id); })}>Continue in Study</button><button type="button" onClick={onDream} disabled={busy}>Open Dream</button></div>
            <p className="plainHelp">Study can revisit approved understanding. Dream's existing review path can return an eligible reflection to waking Study.</p>
          </details>
        </> : <div className="organicPane classroomWelcome"><span className="modeLine">Room to understand</span><h3>Bring a thought. Find the reason together.</h3><p>An unfinished idea, a question, or a moment that deserves another look can be a starting point. You can discuss first and shape a lesson when the distinction becomes clear.</p></div>}
      </div>
    </div>
  </section>;
}
