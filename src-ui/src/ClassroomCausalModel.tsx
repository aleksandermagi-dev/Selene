import ClassroomGoalRelations, { type GoalRelations } from "./ClassroomGoalRelations";

export type CausalRelation = { action: string; when: Record<string, string>; because: string; impact?: string; outcome?: string; outcome_id?: string };
export type CausalModel = { goal: string; effects: CausalRelation[]; exceptions: CausalRelation[]; goal_relations?: GoalRelations };
const CONDITIONS: Record<string, string[]> = { purpose: ["exploration", "evaluation", "clarification"], stage: ["unfinished", "ready"], evidence: ["unexamined", "supported", "conflicting"], correction_scope: ["timing", "premise", "scope"] };

export default function ClassroomCausalModel({ value, purpose, onChange }: { value?: CausalModel; purpose: string; onChange: (value: CausalModel) => void }) {
  function change(kind: "effects" | "exceptions", index: number, patch: Partial<CausalRelation>) {
    if (value) onChange({ ...value, [kind]: value[kind].map((row, at) => at === index ? { ...row, ...patch } : row) });
  }
  function changeRelations(network: GoalRelations) {
    if (value) onChange({ ...value, goal_relations: network, goal: network.goals.find(goal => goal.id === network.selected_goal)?.description || "" });
  }
  function compareGoals() {
    if (!value) return;
    const outcomes = value.effects.map((row, index) => ({ id: `outcome_${index + 1}`, description: row.outcome || "" }));
    onChange({ ...value, effects: value.effects.map((row, index) => ({ action: row.action, when: row.when, because: row.because, outcome_id: outcomes[index].id })),
      goal_relations: { selected_goal: "goal_1", outcomes, goals: [{ id: "goal_1", description: value.goal,
        links: value.effects.map((row, index) => ({ outcome_id: outcomes[index].id, impact: row.impact || "supports", because: "" })) }] } });
  }
  if (!value) return <div className="organicPane"><h4>Why one action fits better</h4><p>Compare the consequences of the available choices. These are your teaching notes; learner responses remain separate.</p>
    <button type="button" onClick={() => onChange({ goal: "", effects: [
      { action: "explore", when: { purpose: purpose || "exploration" }, impact: "supports", outcome: "", because: "" },
      { action: "evaluate", when: { purpose: purpose || "exploration" }, impact: "undermines", outcome: "", because: "" },
    ], exceptions: [] })}>Add a causal comparison</button></div>;
  return <div className="organicPane classroomCausalModel">
    <h4>Why one action fits better</h4><p className="plainHelp">Describe consequences and exceptions. A competing or unknown consequence can leave the choice open.</p>
    {value.goal_relations ? <ClassroomGoalRelations value={value.goal_relations} effectOutcomeIds={value.effects.flatMap(row => row.outcome_id ? [row.outcome_id] : [])} onChange={changeRelations} /> : <>
      <label>What are we trying to preserve or achieve?<textarea value={value.goal} maxLength={500} onChange={event => onChange({ ...value, goal: event.target.value })} /></label>
      <button type="button" onClick={compareGoals}>Compare how outcomes serve different goals</button>
    </>}
    {(["effects", "exceptions"] as const).map(kind => <div key={kind}><h4>{kind === "effects" ? "Consequences of the choices" : "Conditions that change the choice"}</h4>
      {value[kind].map((row, index) => <fieldset key={`${kind}-${index}`} className="classroomCausalRelation">
        <legend>{kind === "effects" ? "Consequence" : "Exception"} {index + 1}</legend>
        <label>Action<select value={row.action} onChange={event => change(kind, index, { action: event.target.value })}>
          <option value="explore">Develop a provisional possibility</option><option value="evaluate">Examine support and counterexamples</option><option value="clarify">Clarify the missing distinction</option>
        </select></label>
        <div className="classroomRule">{Object.entries(CONDITIONS).map(([field, values]) => <label key={field}>{field === "correction_scope" ? "The correction concerns" : `When ${field} is`}<select value={row.when[field] || ""} onChange={event => {
          const when = { ...row.when }; if (event.target.value) when[field] = event.target.value; else delete when[field]; change(kind, index, { when });
        }}><option value="">Not part of this condition</option>{values.map(item => <option key={item} value={item}>{item}</option>)}</select></label>)}</div>
        {kind === "effects" && value.goal_relations ? <label>What outcome does this action lead to?<select value={row.outcome_id || ""} onChange={event => change(kind, index, { outcome_id: event.target.value })}>
          <option value="">Choose an outcome</option>
          {row.outcome_id && !value.goal_relations.outcomes.some(outcome => outcome.id === row.outcome_id) ? <option value={row.outcome_id}>Outcome no longer available</option> : null}
          {value.goal_relations.outcomes.map((outcome, at) => <option key={outcome.id} value={outcome.id}>{outcome.description || `Outcome ${at + 1} — describe it above`}</option>)}
        </select></label> : kind === "effects" ? <><label>Effect on our purpose<select value={row.impact || "supports"} onChange={event => change(kind, index, { impact: event.target.value })}><option value="supports">Supports it</option><option value="undermines">Undermines it</option></select></label>
          <label>What consequence follows?<textarea value={row.outcome || ""} maxLength={600} onChange={event => change(kind, index, { outcome: event.target.value })} /></label></> : null}
        <label>{kind === "effects" && value.goal_relations ? "Why does this action lead to that outcome?" : "Why does this change the choice?"}<textarea value={row.because} maxLength={1200} onChange={event => change(kind, index, { because: event.target.value })} /></label>
        <button type="button" onClick={() => onChange({ ...value, [kind]: value[kind].filter((_, at) => at !== index) })}>Remove this {kind === "effects" ? "consequence" : "exception"}</button>
      </fieldset>)}
      <button type="button" disabled={value[kind].length >= (kind === "effects" ? 12 : 8)} onClick={() => onChange({ ...value, [kind]: [...value[kind], {
        action: "clarify", when: { purpose: purpose || "exploration" }, because: "", ...(kind === "effects" ? value.goal_relations ? { outcome_id: "" } : { impact: "supports", outcome: "" } : {}),
      }] })}>Add {kind === "effects" ? "another consequence" : "an exception"}</button>
    </div>)}
  </div>;
}
