"use strict";

const GapReview = (() => {
  const curve = [1, 3, 7, 15, 30];
  const maintenanceInterval = 30;
  const maxLearningDates = 6;
  const intervals = [...curve.map((day, index) => day - (curve[index - 1] || 0)), maintenanceInterval];
  const maintenance = intervals.length - 1;
  const dayMs = 86_400_000;

  function addDays(day, distance) {
    return new Date(Date.parse(day) + distance * dayMs).toISOString().slice(0, 10);
  }

  function createState(today) {
    return {version: 2, startedOn: today, plans: {}, batch: null};
  }

  function complete(batch) {
    return Boolean(batch && batch.items.every(item => item.revealedOn));
  }

  function planFromHistory(previous) {
    if (!previous?.last || !previous?.due) return null;
    const distance = (Date.parse(previous.due) - Date.parse(previous.last)) / dayMs;
    const stage = previous.stable ? maintenance : intervals.reduce((closest, days, index) =>
      Math.abs(days - distance) < Math.abs(intervals[closest] - distance) ? index : closest, 0);
    return {stage, regular: previous.due, rescue: null};
  }

  function initialPlan(card, earliest) {
    const previous = planFromHistory(card.priorReview);
    if (previous && previous.regular >= earliest) return previous;
    const age = (Date.parse(earliest) - Date.parse(card.learnedOn)) / dayMs;
    const stage = curve.findIndex((day, index) => day >= age && index >= (previous?.stage ?? 0));
    if (stage >= 0) return {stage, regular: addDays(card.learnedOn, curve[stage]), rescue: null};
    const elapsedMaintenance = Math.max(1, Math.ceil((age - curve.at(-1)) / maintenanceInterval));
    const offset = curve.at(-1) + elapsedMaintenance * maintenanceInterval;
    return {stage: maintenance, regular: addDays(card.learnedOn, offset), rescue: null};
  }

  function nextDue(plan) {
    return plan.rescue && plan.rescue < plan.regular ? plan.rescue : plan.regular;
  }

  function isDue(plan, today) {
    return Boolean(plan && nextDue(plan) <= today);
  }

  function displayedDates(state, today) {
    if (state.reviewWindow?.day === today) return new Set(state.reviewWindow.dates);
    const batch = state.batch;
    const carried = batch && (batch.day === today || !complete(batch) ||
      batch.items.some(item => item.revealedOn === today));
    return new Set(carried ? batch.items.map(item => item.learnedOn) : []);
  }

  function canAdvance(state, cards, today) {
    if (state.batch && !complete(state.batch)) return false;
    const seen = displayedDates(state, today);
    return cards.some(card => card.reviewReady && !card.reviewDuplicateOf &&
      (seen.has(card.learnedOn) || seen.size < maxLearningDates) &&
      isDue(state.plans[card.id] || initialPlan(card, today), today));
  }

  function byLearningDay(a, b) {
    return b.learnedOn.localeCompare(a.learnedOn) || a.id - b.id;
  }

  function dueItems(state, ready, today) {
    return ready.filter(card => isDue(state.plans[card.id], today))
      .sort(byLearningDay)
      .map(card => ({
        id: card.id, learnedOn: card.learnedOn, before: {...state.plans[card.id]},
        revealedOn: null, rating: null,
      }));
  }

  function mergeDuplicateReviews(state, cards) {
    const ready = new Map(cards.map(card => [card.id, card]));
    for (const duplicate of cards) {
      const primary = ready.get(duplicate.reviewDuplicateOf);
      const plan = state.plans[duplicate.id];
      if (!primary || !plan) continue;

      const items = state.batch?.items || [];
      const from = items.find(item => item.id === duplicate.id);
      const target = items.find(item => item.id === primary.id);
      const fromIsNewer = from?.revealedOn && (!target?.revealedOn || from.revealedOn > target.revealedOn ||
        (from.revealedOn === target.revealedOn && from.rating && !target.rating));
      const baseline = initialPlan(primary, state.startedOn);
      const primaryPlan = state.plans[primary.id];
      const primaryUntouched = !primaryPlan || (!primaryPlan.rescue && primaryPlan.stage === baseline.stage &&
        primaryPlan.regular === baseline.regular);
      const duplicateBaseline = initialPlan(duplicate, state.startedOn);
      const duplicateWasPracticed = plan.rescue || plan.stage !== duplicateBaseline.stage ||
        plan.regular !== duplicateBaseline.regular;
      const keepDuplicateProgress = fromIsNewer || (!target?.revealedOn && primaryUntouched && duplicateWasPracticed);
      if (keepDuplicateProgress) state.plans[primary.id] = plan;

      if (state.batch && from) {
        if (!target || fromIsNewer) {
          if (target) items.splice(items.indexOf(target), 1);
          from.id = primary.id;
          from.learnedOn = primary.learnedOn;
          if (!from.revealedOn) from.before = {...(state.plans[primary.id] || initialPlan(primary, state.batch.day))};
        } else {
          items.splice(items.indexOf(from), 1);
        }
      }
      delete state.plans[duplicate.id];
    }
  }

  function migrateOldBatch(state, ready, today) {
    if (state.version !== 1) return;
    state.version = 2;
    delete state.enrolledOn;
    const revised = new Set();
    const reviewed = new Set((state.batch?.items || []).filter(item => item.revealedOn).map(item => item.id));
    for (const card of ready) {
      if (reviewed.has(card.id)) continue;
      const plan = state.plans[card.id];
      const imported = planFromHistory(card.priorReview);
      const oldUnreviewed = plan && !plan.rescue && (imported
        ? imported.regular < state.startedOn && plan.regular === imported.regular && plan.stage === imported.stage
        : card.learnedOn < state.startedOn && plan.stage === 0);
      if (!plan || oldUnreviewed) {
        state.plans[card.id] = initialPlan(card, today);
        revised.add(card.id);
      }
    }
    if (!reviewed.size) {
      state.batch = null;
      return;
    }
    // Keep real progress. Untouched cards admitted by the old rules are
    // eligible for this batch only when the corrected date is already due.
    const retained = state.batch.items.filter(item => !revised.has(item.id) || isDue(state.plans[item.id], today));
    for (const item of retained) if (revised.has(item.id)) item.before = {...state.plans[item.id]};
    if (state.batch.day === today) {
      const ids = new Set(retained.map(item => item.id));
      retained.push(...dueItems(state, ready, today).filter(item => !ids.has(item.id)));
    }
    state.batch.items = retained.sort(byLearningDay);
  }

  function prepare(state, cards, today, advance = false) {
    const candidates = cards.filter(card => card.reviewReady);
    migrateOldBatch(state, candidates, today);
    mergeDuplicateReviews(state, candidates);
    const ready = candidates.filter(card => !card.reviewDuplicateOf);
    for (const card of ready) {
      if (!state.plans[card.id]) state.plans[card.id] = initialPlan(card, today);
    }
    const ids = new Set(ready.map(card => card.id));
    if (state.batch) {
      const saved = state.batch.items.filter(item => ids.has(item.id));
      const dates = new Set([...saved.filter(item => item.revealedOn), ...saved].map(item => item.learnedOn));
      const keptDates = new Set([...dates].slice(0, maxLearningDates));
      state.batch.items = saved.filter(item => keptDates.has(item.learnedOn)).sort(byLearningDay);
      if (!state.batch.items.length) state.batch = null;
    }
    const seen = displayedDates(state, today);
    state.reviewWindow = {day: today, dates: [...seen]};
    if (state.batch && (!complete(state.batch) || (!advance && today <= state.batch.day))) return state.batch;

    const due = dueItems(state, ready, today).sort((a, b) => nextDue(a.before).localeCompare(nextDue(b.before)) ||
      a.learnedOn.localeCompare(b.learnedOn));
    const items = due.filter(item => {
      if (!seen.has(item.learnedOn) && seen.size >= maxLearningDates) return false;
      seen.add(item.learnedOn);
      return true;
    }).sort(byLearningDay);
    if (!items.length && state.batch?.day === today) return state.batch;
    state.reviewWindow.dates = [...seen];
    state.batch = items.length ? {day: today, items} : null;
    return state.batch;
  }

  function reschedule(before, reviewedOn, rating) {
    let stage = before.stage;
    let regular = before.regular;
    // An overdue rescue and its ordinary review count as one ordinary review.
    if (regular <= reviewedOn) {
      stage = Math.min(stage + 1, maintenance);
      let delay = intervals[stage];
      if (rating === "remember") {
        stage = Math.min(stage + 1, maintenance);
        delay += intervals[stage];
      }
      regular = addDays(reviewedOn, delay);
    }
    const tomorrow = addDays(reviewedOn, 1);
    return {stage, regular, rescue: rating === "forgot" && tomorrow < regular ? tomorrow : null};
  }

  function reveal(state, id, today) {
    const item = state.batch?.items.find(entry => entry.id === id);
    if (!item || item.revealedOn) return false;
    item.revealedOn = today;
    state.plans[id] = reschedule(item.before, today, null);
    return true;
  }

  function rate(state, id, rating) {
    const item = state.batch?.items.find(entry => entry.id === id);
    if (!item?.revealedOn || !["remember", "forgot"].includes(rating) || item.rating === rating) return false;
    item.rating = rating;
    state.plans[id] = reschedule(item.before, item.revealedOn, rating);
    return true;
  }

  return {createState, prepare, reveal, rate, complete, canAdvance, addDays};
})();

if (typeof module !== "undefined" && module.exports) module.exports = GapReview;
