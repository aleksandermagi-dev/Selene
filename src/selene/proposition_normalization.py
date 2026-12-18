from __future__ import annotations

import re
from typing import Any

from .registry import truncate


_RELATION_PREDICATE = (
    r"is|are|was|were|has|have|costs?|weighs?|holds?|uses?|contains?|"
    r"bends?|leans?|tilts?|points?|faces?|grows?|dropped?|drops?|rose|rises?|"
    r"changed?|stayed?|remained?|flashes?|flashed|flickers?|flickered|"
    r"glows?|glowed|dims?|dimmed|darkens?|darkened|brightens?|brightened|"
    r"starts?|started|stops?|stopped|fails?|failed|cracks?|cracked|"
    r"breaks?|broke|falls?|fell|opens?|opened|closes?|closed|leaks?|leaked|"
    r"spills?|spilled|heats?|heated|cools?|cooled"
)


def extract_visible_options(text: str) -> dict[str, Any]:
    """Normalize explicitly visible alternatives without deciding between them."""

    normalized = " ".join(str(text or "").replace("’", "'").split())
    if not normalized:
        return {"values": [], "subject": "", "append_subject_to_label": False}

    container = re.search(
        r"\b(?:have|consider|compare|between)\s+(?:two|three|four|several|some|\d+)?\s*"
        r"(?P<subject>plans?|options?|choices?|approaches?|routes?|designs?|candidates?)\s*:\s*"
        r"(?P<body>[^.?!]{4,900})",
        normalized,
        flags=re.IGNORECASE,
    )
    if not container:
        # A counted, colon-delimited set is an option container even when the
        # speaker names concrete objects instead of calling them "options".
        # Requiring both the visible count and repeated determiners keeps this
        # bounded to explicit alternatives.
        container = re.search(
            r"\b(?:have|consider|compare|between)\s+"
            r"(?:two|three|four|\d+)\s+"
            r"(?P<subject>[a-z][a-z0-9'-]*(?:\s+[a-z][a-z0-9'-]*){0,2})\s*:\s*"
            r"(?P<body>(?:one|a|an|the)\s+[^.?!]{2,880})",
            normalized,
            flags=re.IGNORECASE,
        )
    if not container:
        # Ordinary speakers often introduce a concrete set as a noun phrase
        # rather than with a routing verb: "two clamps, one ... and one ...".
        # The visible count, concrete plural subject, delimiter, and repeated
        # determiners together are the structure; no fixture noun is needed.
        container = re.search(
            r"\b(?:two|three|four|five|six|[2-6])\s+"
            r"(?P<subject>[a-z][a-z0-9'-]*(?:\s+[a-z][a-z0-9'-]*){0,2})\s*[:,]\s*"
            r"(?P<body>(?:one|a|an|the)\s+[^.?!]{2,880})",
            normalized,
            flags=re.IGNORECASE,
        )
    if container:
        parts = re.split(
            r"\s*,\s*(?:and\s+)?(?=(?:one|a|an|the)\s+)|"
            r"\s+and\s+(?=(?:one|a|an|the)\s+)",
            container.group("body"),
            flags=re.IGNORECASE,
        )
        values = [_clean_option(item) for item in parts[:6]]
        values = _unique([item for item in values if item])
        if len(values) >= 2:
            return {
                "values": values,
                "subject": _singular_subject(container.group("subject")),
                "append_subject_to_label": True,
            }

    pair_patterns = (
        r"\b(?:decide|deciding|choose|choosing|wonder|wondering|consider|considering)\s+"
        r"whether\s+(?:to\s+)?(?P<left>.{1,120}?)\s+"
        r"(?:or|and)\s+(?:to\s+)?(?P<right>.{1,120}?)(?:[,.;?]|$)",
        r"\b(?:would\s+you\s+rather|do\s+you\s+prefer)\s+(?:to\s+)?"
        r"(?P<left>.{1,120}?)\s+or\s+(?:to\s+)?(?P<right>.{1,120}?)(?:[,.;?]|$)",
        r"\b(?:choose|pick|decide)\s+between\s+(?P<left>.{1,120}?)\s+and\s+"
        r"(?P<right>.{1,120}?)(?:[,.;?]|$)",
        r"\b(?:compare|contrast)\s+(?P<left>.{1,120}?)\s+"
        r"(?:and|with|versus|vs\.?)\s+(?P<right>.{1,120}?)(?:[,.;?]|$)",
        r"\bwhich\s+is\s+(?:better|preferable)(?:\s+here)?\s*[, :]\s*"
        r"(?P<left>.{1,100}?)\s+or\s+(?P<right>.{1,100}?)(?:[,.;?]|$)",
        r"\bwhich(?:\s+would\s+you\s+(?:choose|pick|prefer))?[, :]?\s*"
        r"(?P<left>.{1,100}?)\s+or\s+(?P<right>.{1,100}?)(?:[,.;?]|$)",
        r"\b(?:options?|choices?)\s+(?:are|include)\s+(?P<left>.{1,120}?)\s+"
        r"(?:and|or)\s+(?P<right>.{1,120}?)(?:[,.;?]|$)",
    )
    for pattern in pair_patterns:
        match = re.search(pattern, normalized, flags=re.IGNORECASE)
        if not match:
            continue
        values = _unique(
            [_clean_option(match.group("left")), _clean_option(match.group("right"))]
        )
        if len(values) >= 2:
            return {
                "values": values,
                "subject": "option",
                "append_subject_to_label": False,
            }
    return {"values": [], "subject": "", "append_subject_to_label": False}


def extract_visible_relations(text: str) -> list[dict[str, Any]]:
    """Return visible subject/predicate/object structures, never inferred truth."""

    normalized = " ".join(str(text or "").replace("’", "'").split()).strip(" ,;:")
    if not normalized:
        return []
    relations: list[dict[str, Any]] = []

    reported_location = re.search(
        r"\b(?:i|we)\s+(?:have\s+)?(?P<action>moved|put|placed|set)\s+"
        r"(?:the\s+)?(?P<subject>[A-Za-z0-9][A-Za-z0-9_' -]{0,90}?)\s+"
        r"(?:back\s+)?(?P<preposition>to|on|in|at|near|by|beside|inside|outside)\s+"
        r"(?:the\s+)?(?P<object>[^.?!;,]{1,100})(?:[.?!;,]|$)",
        normalized,
        flags=re.IGNORECASE,
    )
    if reported_location:
        subject = _clean_subject(reported_location.group("subject"))
        obj = reported_location.group("object").strip(" ,.;")
        relations.append(
            {
                "subject": subject,
                "predicate": "located_at",
                "object": obj,
                "relation_type": "location",
                "state_update": True,
                "replacement_key": f"relation:location:{_key(subject)}",
                "reported_action": reported_location.group("action").lower(),
                "preposition": reported_location.group("preposition").lower(),
            }
        )

    parts = re.split(
        rf"\s+and\s+(?=(?:the|a|an)?\s*[A-Za-z0-9][A-Za-z0-9_' -]{{0,70}}?\s+(?:{_RELATION_PREDICATE})\b)",
        normalized,
        flags=re.IGNORECASE,
    )
    for part in parts[:8]:
        match = re.match(
            rf"^(?P<subject>(?:the|a|an)?\s*[A-Za-z0-9][A-Za-z0-9_' -]{{0,90}}?)\s+"
            rf"(?P<predicate>{_RELATION_PREDICATE})\s+"
            r"(?P<object>[^?]{1,240}?)(?:[.!]|$)",
            part.strip(" ,;"),
            flags=re.IGNORECASE,
        )
        if not match:
            continue
        subject = _clean_subject(match.group("subject"))
        predicate = match.group("predicate").lower()
        obj = match.group("object").strip(" ,.;")
        relations.append(
            {
                "subject": subject,
                "predicate": predicate,
                "object": obj,
                "relation_type": (
                    "attribute"
                    if predicate in {"is", "are", "was", "were", "stayed", "remained"}
                    else "visible_relation"
                ),
                "state_update": False,
                "replacement_key": "",
            }
        )
    return _unique_relations(relations)


def extract_requested_operations(text: str) -> list[dict[str, Any]]:
    """Normalize explicit visible actions without claiming they occurred."""

    normalized = " ".join(str(text or "").replace("’", "'").split()).strip(" ,;:")
    match = re.match(
        r"^(?:please\s+)?(?P<action>move|put|place|set)\s+(?:the\s+)?"
        r"(?P<subject>[A-Za-z0-9][A-Za-z0-9_' -]{0,90}?)\s+(?:back\s+)?"
        r"(?P<preposition>to|on|in|at|near|by|beside|inside|outside)\s+(?:the\s+)?"
        r"(?P<object>[^.?!;,]{1,100})(?:[.?!;,]|$)",
        normalized,
        flags=re.IGNORECASE,
    )
    if not match:
        return []
    return [
        {
            "action": match.group("action").lower(),
            "subject": _clean_subject(match.group("subject")),
            "object": match.group("object").strip(" ,.;"),
            "preposition": match.group("preposition").lower(),
            "operation_status": "requested_not_executed",
        }
    ]


def _clean_option(value: str) -> str:
    clean = re.sub(
        r"^(?:one|the|a|an)\s+", "", str(value or "").strip(" ,.;:?"), flags=re.IGNORECASE
    )
    clean = re.split(
        r"\b(?:and then|then|because|so that|while|which sounds better|what sounds better|"
        r"compare|recommend|choose|pick|(?:and\s+)?(?:tell|show|give)\s+(?:me|us)|"
        r"(?:and\s+)?explain(?:\s+(?:to\s+)?(?:me|us))?)\b",
        clean,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    clean = re.sub(
        r"\s+(?:as|in)\s+(?:a\s+)?(?:venn\s+diagram|table|list|chart|matrix)$",
        "",
        clean,
        flags=re.IGNORECASE,
    )
    return truncate(clean.strip(" ,.;:?"), 160)


def _clean_subject(value: str) -> str:
    return re.sub(r"^(?:the|a|an)\s+", "", value.strip(), flags=re.IGNORECASE)


def _singular_subject(value: str) -> str:
    normalized = str(value or "").lower()
    mapped = {
        "plans": "plan",
        "options": "option",
        "choices": "choice",
        "approaches": "approach",
        "routes": "route",
        "designs": "design",
        "candidates": "candidate",
    }.get(normalized)
    if mapped:
        return mapped
    words = normalized.split()
    if words and words[-1].endswith("s") and not words[-1].endswith("ss"):
        words[-1] = words[-1][:-1]
    return " ".join(words)


def _key(value: str) -> str:
    return "-".join(re.findall(r"[a-z0-9]+", value.lower()))[:100]


def _unique(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        clean = str(value or "").strip()
        key = " ".join(clean.casefold().split())
        if key and key not in seen:
            seen.add(key)
            result.append(clean)
    return result[:6]


def _unique_relations(values: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for value in values:
        key = (
            _key(str(value.get("subject") or "")),
            _key(str(value.get("predicate") or "")),
            _key(str(value.get("object") or "")),
        )
        if all(key) and key not in seen:
            seen.add(key)
            result.append(value)
    return result[:12]


_CORRECTION_VERB = r"correct(?:ing|s|ed)?|revis(?:e|es|ed|ing)|object(?:ing|s|ed)?\s+to"
_CORRECTION_AUX = r"am|are|is|was|were|do|does|did|can|will|would|could|should|may|might|must|have|has|had|be|been|being|not|never|just|now|[a-z]+ly"
_CORRECTION_OWNER = r"my|our|the|this|that|his|her|their|[a-z][a-z'-]*'s"
_CORRECTION_LINK = r"concerns?|concerned|is(?: not)? about|was(?: not)? about"
_CORRECTION_TARGETS = {
        "timing": r"\b(?:timing|sequence|order|when (?:you|we) (?:evaluate|assess|criticize))\b",
        "premise": r"\b(?:premise|assumption|evidence|truth|factual basis|underlying claim)\b",
        "scope": r"\b(?:scope|applicability|boundary|where (?:it|this) applies)\b",
}


def _correction_target_parts(focus: str) -> tuple[list[str], list[str]]:
    """Read coordinated/contrasted target noun phrases, not later topic words."""
    focus = focus.strip(" ,:-")
    if re.match(r"not only\b", focus):
        positive, negative = re.sub(r"^not only\s+", "", focus).replace("but also", "and"), ""
    elif re.match(r"not\b", focus):
        contrast = re.split(r"\s+but\s+(?:rather\s+)?", focus[3:].strip(), maxsplit=1)
        positive, negative = (contrast[1], contrast[0]) if len(contrast) == 2 else ("", contrast[0])
    else:
        contrast = re.split(r"\s*(?:[,—–]\s*)?\b(?:not|rather than|instead of)\s+", focus, maxsplit=1)
        positive, negative = contrast[0], contrast[1] if len(contrast) == 2 else ""

    def dimensions(value: str) -> list[str]:
        value = re.split(r":|\b(?:because|since|although|if)\b", value, maxsplit=1)[0]
        result = []
        for part in re.split(r"[,—–]|\b(?:and|or)\b", value):
            part = re.sub(r"^(?:(?:only|just|the|my|our|your|this|that|its|their|his|her)\s+)+", "", part.strip())
            result.extend(key for key, pattern in _CORRECTION_TARGETS.items() if re.match(pattern, part))
        return list(dict.fromkeys(result))
    return dimensions(positive), dimensions(negative)


def _correction_event(clause: str, inherited_mode: str, questioned: bool) -> dict[str, Any] | None:
    clause = re.sub(r"^(?:(?:actually|well|no|yes|to be clear|for clarity)\s*[:,]\s*|actually\s+)", "", clause.strip())
    nominal = re.search(rf"\b(?P<actor>{_CORRECTION_OWNER})\s+(?:correction|objection)\s+(?P<link>{_CORRECTION_LINK})\s+(?P<focus>.+)", clause)
    verb = re.search(rf"\b(?P<verb>{_CORRECTION_VERB})\b", clause)
    if nominal and (not verb or nominal.start() < verb.start()):
        actor_text, focus = nominal["actor"], nominal["focus"]
        root = not clause[:nominal.start()].strip()
        actor = "current_speaker" if actor_text in {"my", "our"} else "unexpressed" if actor_text in {"the", "this"} else "third_party"
        auxiliary, construction = nominal["link"], "nominal_correction"
        lexical_past = nominal["link"] == "concerned"
        current = root and actor in {"current_speaker", "unexpressed"}
    elif verb:
        lexical_past = verb["verb"].split()[0].endswith("ed")
        prefix, focus = clause[:verb.start()].strip(), clause[verb.end():].strip()
        agent = re.search(rf"\b(?P<actor>[a-z][a-z'-]*)\s+(?P<aux>(?:(?:{_CORRECTION_AUX})\s+)*)$", prefix + " ")
        directive = re.fullmatch(r"(?:please\s*)?(?:do not|never)?", prefix) is not None and verb["verb"] in {"correct", "revise", "object to"}
        if directive:
            actor_text, actor, auxiliary, root = "you", "addressee", prefix, True
            construction, current = "direct_correction_request", True
        elif agent:
            actor_text, auxiliary = agent["actor"], agent["aux"].strip()
            actor = "current_speaker" if actor_text in {"i", "we"} else "addressee" if actor_text == "you" else "third_party"
            before = prefix[:agent.start()].strip(" ,")
            fronted = re.fullmatch(r"(.+?)\s+(?:is|are)\s+what", before)
            cleft = re.fullmatch(r"it is\s+(.+?)(?:\s+that)?", before)
            pseudo = before == "what" and re.match(r"is\s+", focus)
            if fronted or cleft:
                focus = (fronted or cleft).group(1)
            elif pseudo:
                focus = re.sub(r"^is\s+", "", focus)
            root = not before or bool(fronted or cleft or pseudo)
            construction = "focus_fronting" if fronted or cleft or pseudo else "actor_predicate_object"
            current = root and actor == "current_speaker"
        else:
            actor_text, actor, auxiliary, root = "", "unresolved", "", False
            construction, current = "unresolved_correction_clause", False
    else:
        return None
    polarity = "negative" if re.search(r"\b(?:not(?!\s+only)|never)\b", auxiliary) else "positive"
    mode = inherited_mode or ("questioned" if questioned else "hypothetical" if re.search(r"\b(?:can|would|could|should|may|might|must|will)\b", auxiliary)
        else "past_or_completed" if lexical_past or re.search(r"\b(?:was|were|did|have|has|had)\b", auxiliary)
        else "reported_or_embedded" if not root or actor == "third_party" or (actor == "addressee" and construction != "direct_correction_request")
        else "requested" if construction == "direct_correction_request" else "asserted")
    positive, excluded = _correction_target_parts(focus)
    eligible = current and mode in {"asserted", "requested"}
    return {"actor": actor, "actor_surface": actor_text, "modality": mode, "polarity": polarity,
        "construction": construction, "candidate_targets": positive, "excluded_targets": excluded,
        "eligible_current_scope": eligible, "source_clause": clause}


def extract_correction_focus(text: str) -> dict[str, Any]:
    """Represent attributed correction scope without promoting reports to intent."""
    visible = re.sub(r"```[\s\S]*?```|~~~[\s\S]*?~~~", " ", str(text))
    visible = re.sub(r'''"[^"]*"|“[^”]*”|`[^`\n]*`|(?<!\w)'[^'\n]+'(?!\w)|‘[^’]*’''', ' ', visible)
    visible = " ".join(visible.casefold().replace("’", "'").split())
    suffixes = {"m": "am", "re": "are", "s": "is", "d": "would", "ll": "will", "ve": "have"}
    visible = re.sub(r"\b(i|we|you|he|she|it|they)'(m|re|s|d|ll|ve)\b", lambda m: m[1] + " " + suffixes[m[2]], visible)
    negations = {"don't": "do not", "doesn't": "does not", "didn't": "did not", "isn't": "is not", "aren't": "are not", "wasn't": "was not", "weren't": "were not", "won't": "will not", "wouldn't": "would not", "can't": "can not", "couldn't": "could not", "shouldn't": "should not"}
    visible = re.sub(r"\b(?:" + "|".join(map(re.escape, negations)) + r")\b", lambda m: negations[m[0]], visible)
    targets, excluded, events = [], [], []
    for sentence in re.findall(r"[^.!?;]+[.!?;]?", visible):
        first = re.search(rf"\b(?:{_CORRECTION_VERB}|correction|objection)\b", sentence)
        if not first:
            continue
        prefix = sentence[:first.start()]
        inherited = ("hypothetical" if re.search(r"\b(?:if|when|unless|suppose|imagine|hypothetically)\b", prefix) or re.search(r"\b(?:if|unless)\b", sentence)
            else "reported_or_embedded" if re.search(r"\b(?:says|said|reports|reported|claims|claimed|asks|asked|wonders|wondered)\b|\b(?:i|we|you|they)\s+(?:say|report|claim|ask|wonder)\b", prefix)
            else "uncertain" if re.search(r"\b(?:maybe|perhaps)\b", prefix) else "")
        # Split only coordinated correction predicates; contrasted noun phrases
        # remain together. Embedded report/conditional scope survives the split.
        parts = re.split(rf"\s+(?:and|but)\s+(?=(?:(?:[a-z][a-z'-]*\s+(?:(?:{_CORRECTION_AUX})\s+)*)?(?:{_CORRECTION_VERB})\b|(?:{_CORRECTION_OWNER})\s+(?:correction|objection)\s+(?:{_CORRECTION_LINK})\b))", sentence.rstrip(".!?;"))
        for clause in parts:
            event = _correction_event(clause, inherited, sentence.rstrip().endswith("?"))
            if event is None:
                continue
            events.append(event)
            if event["eligible_current_scope"]:
                excluded.extend(event["excluded_targets"])
                if event["polarity"] == "negative":
                    excluded.extend(event["candidate_targets"])
                else:
                    targets.extend(event["candidate_targets"])
    unique = list(dict.fromkeys(targets))
    target = unique[0] if len(unique) == 1 and unique[0] not in excluded else ""
    return {"status": "represented" if target else "competing_targets" if len(unique) > 1 else "not_represented",
        "version": "v2_attributed_correction_scope", "events": events,
        "target": target, "candidate_targets": unique, "excluded_targets": list(dict.fromkeys(excluded)),
        "source": "explicit_current_turn_correction", "scope": "this_correction_only",
        "target_establishes_truth": False, "other_premises_rejected": False}
