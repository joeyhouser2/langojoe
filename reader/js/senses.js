// Which dictionary sense fits this word here? Pure logic, no DOM.
// A token (or a part of a contraction) may carry:
//   k   index of the sense chosen for this context
//   kw  reasons: "feminine", "reflexive", "dative", "context", ...
//   c   a short gloss written for this context when no listed sense fits

const WHY = {
  masculine: "masculine noun",
  feminine: "feminine noun",
  neuter: "neuter noun",
  reflexive: "reflexive verb",
  dative: "takes the dative here",
  accusative: "takes the accusative here",
  genitive: "takes the genitive here",
  context: "fits the context",
};

export function sensesOf(entry) {
  if (!entry) return [];
  if (entry.senses && entry.senses.length) return entry.senses;
  return (entry.glosses || []).map((g) => ({ g, tags: [] }));
}

// { primary, contextual, others, why }
//   primary     the sense chosen for this context, or null
//   contextual  a context-specific gloss when no listed sense fits, or null
//   others      every other listed sense, in dictionary order
//   why         readable reasons for the choice
export function senseView(entry, part) {
  const all = sensesOf(entry);
  const reasons = (part.kw || []).filter((w) => w !== "context").map((w) => WHY[w]).filter(Boolean);
  if (part.c) {
    return { primary: null, contextual: part.c, others: all, why: ["no listed sense fits"] };
  }
  const valid = Number.isInteger(part.k) && part.k >= 0 && part.k < all.length;
  if (valid) {
    const fromContext = (part.kw || []).includes("context");
    const why = fromContext && reasons.length === 0 ? [WHY.context] : reasons;
    return { primary: all[part.k], contextual: null, others: all.filter((_, i) => i !== part.k), why };
  }
  return { primary: null, contextual: null, others: all, why: [] };
}

// One short definition to store on a review card.
export function summaryGloss(view) {
  if (view.primary) return view.primary.g;
  if (view.contextual) return view.contextual;
  return view.others.length ? view.others[0].g : "";
}

export function alsoGlosses(view, max = 2) {
  const rest = view.primary || view.contextual ? view.others : view.others.slice(1);
  return rest.slice(0, max).map((s) => s.g).join("; ");
}
