import { useState } from "react";

export type RelationshipProposal = {
  outcome_description: string;
  goal_description: string;
  previous_link: { impact: string; because: string } | null;
  proposed_link: { impact: string; because: string };
};

export default function ClassroomInterpretation({ messageId, proposal, current, disabled, reviewed, onAdopt }: {
  messageId: number; proposal: RelationshipProposal; current: boolean; disabled: boolean; reviewed: boolean;
  onAdopt: (messageId: number, reason: string) => Promise<void>;
}) {
  const [reason, setReason] = useState("");
  return <aside className="organicPane" aria-label="Proposed lesson relationship">
    <h4>A relationship to review together</h4>
    <p><strong>Outcome: </strong>{proposal.outcome_description}</p>
    <p><strong>Goal: </strong>{proposal.goal_description}</p>
    <p><strong>Previously: </strong>{proposal.previous_link
      ? `${proposal.previous_link.impact} this goal, because ${proposal.previous_link.because}`
      : "No relationship to this goal was represented."}</p>
    <p><strong>Proposed: </strong>{proposal.proposed_link.impact} this goal, because {proposal.proposed_link.because}</p>
    <p className="plainHelp">This is a reading of your explanation. It still needs your review, a fresh application and teaching approval before general use.</p>
    {!current ? <p className="plainHelp">The lesson has changed since this interpretation. Discuss the current relationship again.</p> : null}
    <fieldset disabled={disabled || !current}>
      <label htmlFor={`interpretation-reason-${messageId}`}>Why should this relationship change?</label>
      <input id={`interpretation-reason-${messageId}`} value={reason} maxLength={1200} onChange={event => setReason(event.target.value)} />
      <button type="button" disabled={reason.trim().length < 12} onClick={() => void onAdopt(messageId, reason.trim())}>
        {reviewed ? "Reopen with this interpretation" : "Use this interpretation in working notes"}
      </button>
    </fieldset>
  </aside>;
}
