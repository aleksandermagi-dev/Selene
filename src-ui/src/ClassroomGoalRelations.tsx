export type GoalLink = { outcome_id: string; impact: string; because: string };
export type GoalRelations = {
  selected_goal: string;
  outcomes: { id: string; description: string }[];
  goals: { id: string; description: string; links: GoalLink[] }[];
};

function nextId(prefix: string, rows: { id: string }[]) {
  const used = new Set(rows.map(row => row.id));
  let index = 1;
  while (used.has(`${prefix}_${index}`)) index++;
  return `${prefix}_${index}`;
}

export default function ClassroomGoalRelations({ value, effectOutcomeIds, onChange }: {
  value: GoalRelations; effectOutcomeIds: string[]; onChange: (value: GoalRelations) => void;
}) {
  function changeGoal(id: string, patch: Partial<GoalRelations["goals"][number]>) {
    onChange({ ...value, goals: value.goals.map(goal => goal.id === id ? { ...goal, ...patch } : goal) });
  }
  function changeLink(goalId: string, index: number, patch: Partial<GoalLink>) {
    const goal = value.goals.find(row => row.id === goalId);
    if (goal) changeGoal(goalId, { links: goal.links.map((link, at) => at === index ? { ...link, ...patch } : link) });
  }
  return <div className="classroomGoalRelations">
    <h4>How outcomes serve different goals</h4>
    <p className="plainHelp">A consequence can help one goal and hinder another. Describe both relationships before reviewing the lesson. The selected goal governs the comparison below; revisit the lesson’s example action when changing goals.</p>
    <h4>Expected outcomes</h4>
    {value.outcomes.map((outcome, index) => {
      const referenced = effectOutcomeIds.includes(outcome.id) || value.goals.some(goal => goal.links.some(link => link.outcome_id === outcome.id));
      return <fieldset key={outcome.id} className="classroomCausalRelation"><legend>Outcome {index + 1}</legend>
        <label>What could happen?<textarea value={outcome.description} maxLength={600} onChange={event => onChange({ ...value, outcomes: value.outcomes.map(row => row.id === outcome.id ? { ...row, description: event.target.value } : row) })} /></label>
        <button type="button" disabled={referenced} title={referenced ? "Remove this outcome from actions and goals first." : undefined}
          onClick={() => onChange({ ...value, outcomes: value.outcomes.filter(row => row.id !== outcome.id) })}>Remove outcome {index + 1}</button>
      </fieldset>;
    })}
    <button type="button" disabled={value.outcomes.length >= 12} onClick={() => onChange({ ...value, outcomes: [...value.outcomes, { id: nextId("outcome", value.outcomes), description: "" }] })}>Add an outcome</button>
    <h4>Goals and their reasons</h4>
    {value.goals.map((goal, index) => <fieldset key={goal.id} className="classroomCausalRelation"><legend>Goal {index + 1}</legend>
      <label>What would this goal achieve or preserve?<textarea value={goal.description} maxLength={600} onChange={event => changeGoal(goal.id, { description: event.target.value })} /></label>
      {goal.links.map((link, at) => <fieldset key={at} className="classroomCausalRelation"><legend>Relationship {at + 1} for goal {index + 1}</legend>
        <label>Expected outcome<select value={link.outcome_id} onChange={event => changeLink(goal.id, at, { outcome_id: event.target.value })}>
          <option value="">Choose an outcome</option>
          {link.outcome_id && !value.outcomes.some(row => row.id === link.outcome_id) ? <option value={link.outcome_id}>Outcome no longer available</option> : null}
          {value.outcomes.map((row, n) => <option key={row.id} value={row.id}>{row.description || `Outcome ${n + 1} — describe it above`}</option>)}
        </select></label>
        <label>Relationship to this goal<select value={link.impact} onChange={event => changeLink(goal.id, at, { impact: event.target.value })}>
          <option value="supports">Supports it</option><option value="undermines">Undermines it</option>
        </select></label>
        <label>Why does this outcome help or hinder this goal?<textarea value={link.because} maxLength={1200} onChange={event => changeLink(goal.id, at, { because: event.target.value })} /></label>
        <button type="button" onClick={() => changeGoal(goal.id, { links: goal.links.filter((_, n) => n !== at) })}>Remove relationship {at + 1} for goal {index + 1}</button>
      </fieldset>)}
      <button type="button" disabled={goal.links.length >= 24} onClick={() => changeGoal(goal.id, { links: [...goal.links, { outcome_id: "", impact: "supports", because: "" }] })}>Add a relationship for goal {index + 1}</button>
      <button type="button" onClick={() => onChange({ ...value, goals: value.goals.filter(row => row.id !== goal.id), selected_goal: value.selected_goal === goal.id ? "" : value.selected_goal })}>Remove goal {index + 1}</button>
    </fieldset>)}
    <button type="button" disabled={value.goals.length >= 6} onClick={() => onChange({ ...value, goals: [...value.goals, { id: nextId("goal", value.goals), description: "", links: [] }] })}>Add a goal</button>
    <label>Goal for this comparison<select value={value.selected_goal} onChange={event => onChange({ ...value, selected_goal: event.target.value })}>
      <option value="">Choose the goal to consider</option>
      {value.selected_goal && !value.goals.some(goal => goal.id === value.selected_goal) ? <option value={value.selected_goal}>Goal no longer available</option> : null}
      {value.goals.map((goal, index) => <option key={goal.id} value={goal.id}>{goal.description || `Goal ${index + 1} — describe it above`}</option>)}
    </select></label>
  </div>;
}
