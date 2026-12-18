function record(value: unknown): Record<string, unknown> { return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {}; }
export default function ClassroomEvidence({ evidence, stages }: { evidence: Record<string, unknown>; stages?: Record<string, unknown> }) {
  const express = record(stages?.express);
  const manifest = record(express.learner_evidence_manifest);
  const unobserved = record(record(express.unobserved_forms).analogies);
  return <details className="classroomEvidence"><summary>Where the learning evidence came from</summary>
    <p>The lesson card is teacher input. The responses below are Selene's recorded artifacts for this revision; they remain subject to source-alignment review.</p>
    {[["reconstruction", "Reconstruction"], ["application", "Different application"], ["counterapplication", "Contrasting application"]].map(([key, label]) => {
      const item = record(evidence[key]);
      return <section key={key}><h4>{label}</h4>{item.message_id ? <><small>Learner response · message {String(item.message_id)}</small><p>{String(item.text || "")}</p></> : <p>Still awaiting a recorded learner response.</p>}</section>;
    })}
    {unobserved.state === "not_observed" ? <p>Analogy — unobserved: {String(unobserved.reason)}</p> : null}
    {Array.isArray(manifest.scaffolding) ? <p>Teacher scaffolding, separate from learner evidence: {manifest.scaffolding.map(String).join("; ")}.</p> : null}
  </details>;
}
