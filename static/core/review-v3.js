"use strict";
// 复习排期 v3（2026-11-23）：先当天、后隔天。只有一个「还不熟」，不点就算记得。
//
// 按天的台阶：明天 → 3 天 → 7 天 → 15 天 → 30 天 → 90 天 → 毕业。level = 当前所在台阶（0..5）。
//   新卡第一次就想起来 → level 1（3 天后；卡来自前一天的对话，已经隔了一天）
//   到期复习想起来     → 进一级；level 5 再想起来 → 毕业，不再出现
//   点了「还不熟」     → 当天重练（隔开 4 张、约 1 分钟 → 约 10 分钟，想起来两次就放走），按天退两级（新卡从明天开始）
// 今天的队列在凌晨 4 点后第一次打开时排好：到期的旧卡在前，新卡每天最多 NEW_PER_DAY 张。
// 状态整个存在 progress 里（本机 + 服务器各一份，用较新的），纯函数，不碰界面，node 里能测。
const ReviewV3 = (() => {
  const LADDER = [1, 3, 7, 15, 30, 90];
  const TOP = LADDER.length - 1;
  const NEW_PER_DAY = 20;
  const GAP_CARDS = 4;             // 「还不熟」的卡至少隔开几张再出
  const STEP_MS = [60e3, 600e3];   // 当天重练：约 1 分钟、约 10 分钟
  const AHEAD_MS = 20 * 60e3;      // 别的都翻完了：20 分钟内到时间的直接提前出
  const DAY = 86_400_000;

  const addDays = (day, n) => new Date(Date.parse(day) + n * DAY).toISOString().slice(0, 10);
  const daysBetween = (a, b) => Math.round((Date.parse(b) - Date.parse(a)) / DAY);

  function create() { return { version: 3, cards: {}, today: null }; }

  // 从 v2（第 1、3、7、15、30 天，之后每 30 天）换过来：复习过的卡保留进度，没复习过的当新卡
  function migrate(old, deck) {
    const state = create();
    const reviewed = new Set(Object.keys(old?.reviews || {}).map(Number));
    for (const item of old?.batch?.items || []) if (item.revealedOn) reviewed.add(item.id);
    for (const card of deck) {
      const reps = (card.reviewCount || 0) + (old?.reviews?.[card.id] || 0);
      const plan = old?.plans?.[card.id];
      if (!reps && !reviewed.has(card.id)) continue;
      const level = plan ? Math.min(plan.stage ?? 0, 4) : 0;
      const due = plan ? (plan.rescue && plan.rescue < plan.regular ? plan.rescue : plan.regular) : null;
      state.cards[card.id] = { level, due: due || card.priorReview?.due || null, reps: Math.max(1, reps), lapses: 0, last: card.priorReview?.last || null };
    }
    return state;
  }

  const isNew = (state, id) => !state.cards[id];
  const graduated = (state, card) => card.solved || state.cards[card.id]?.grad;

  // 今天的队列：到期的旧卡（按学的日子，早的在前），再加新卡（最近学的在前，最多 NEW_PER_DAY 张）
  function plan(state, deck, today) {
    const live = deck.filter(card => !card.reviewDuplicateOf && !graduated(state, card));
    if (state.today?.day !== today) state.today = { day: today, entries: [], newIn: 0 };
    const t = state.today, queued = new Set(t.entries.map(e => e.id));
    const byDay = (a, b) => a.learnedOn.localeCompare(b.learnedOn) || a.id - b.id;
    const due = live.filter(card => !queued.has(card.id) && !isNew(state, card.id) && state.cards[card.id].due && state.cards[card.id].due <= today).sort(byDay);
    const fresh = live.filter(card => !queued.has(card.id) && isNew(state, card.id) && card.learnedOn < today)
      .sort((a, b) => -byDay(a, b)).slice(0, Math.max(0, NEW_PER_DAY - t.newIn)).sort(byDay);
    t.entries.push(...due.map(card => ({ id: card.id, kind: "review", res: null })),
      ...fresh.map(card => ({ id: card.id, kind: "new", res: null })));
    t.newIn += fresh.length;
    return t.entries;
  }

  // 看完一张（翻过答案、往下走）：没点「还不熟」就是记得
  function pass(state, index, today, now) {
    const e = state.today.entries[index];
    if (!e || e.res) return null;
    e.res = "ok";
    if (e.kind === "again") { // 当天重练：第一步过了 → 约 10 分钟后再来一次；第二步过了 → 今天放走
      if (e.step === 0) state.today.entries.push({ id: e.id, kind: "again", step: 1, at: now + STEP_MS[1], res: null });
      return { id: e.id, kind: "again", rating: "ok", text: e.step === 0 ? "10 分钟后再来一次" : "今天就到这，" + dueText(state.cards[e.id].due, today) };
    }
    const c = state.cards[e.id] || (state.cards[e.id] = { level: 0, due: null, reps: 0, lapses: 0, last: null });
    e.before = { ...c };
    const levelBefore = e.kind === "new" ? null : c.level, elapsed = c.last ? daysBetween(c.last, today) : null;
    c.reps += 1; c.last = today;
    if (e.kind === "review" && c.level >= TOP) {
      c.grad = true; c.due = null;
      return { id: e.id, kind: e.kind, rating: "grad", levelBefore, levelAfter: null, elapsedDays: elapsed, due: null, text: "毕业了 🎓 以后不再出现" };
    }
    c.level = e.kind === "new" ? 1 : c.level + 1;
    c.due = addDays(today, LADDER[c.level]);
    return { id: e.id, kind: e.kind, rating: "ok", levelBefore, levelAfter: c.level, elapsedDays: elapsed, due: c.due, text: dueText(c.due, today) };
  }

  // 点了「还不熟」：当天隔开几张、约 1 分钟后再来；按天退两级（只在今天第一次忘的时候退）
  function again(state, index, today, now) {
    const t = state.today, e = t.entries[index];
    if (!e || e.res === "again") return null;
    if (e.res === "ok" && e.before) state.cards[e.id] = { ...e.before }; // 刚才划过去算了记得，回来改成还不熟
    e.res = "again";
    t.entries.splice(Math.min(t.entries.length, index + 1 + GAP_CARDS), 0, { id: e.id, kind: "again", step: 0, at: now + STEP_MS[0], res: null });
    if (e.kind === "again") return { id: e.id, kind: "again", rating: "again", text: "一会儿再来" };
    const c = state.cards[e.id] || (state.cards[e.id] = { level: 0, due: null, reps: 0, lapses: 0, last: null });
    if (!e.before) e.before = { ...c };
    const levelBefore = e.kind === "new" ? null : c.level, elapsed = c.last ? daysBetween(c.last, today) : null;
    c.level = e.kind === "new" ? 0 : Math.max(0, c.level - 2);
    c.reps += 1; c.lapses += e.kind === "new" ? 0 : 1; c.last = today;
    c.due = addDays(today, LADDER[c.level]);
    return { id: e.id, kind: e.kind, rating: "again", levelBefore, levelAfter: c.level, elapsedDays: elapsed, due: c.due, text: "一会儿再来" };
  }

  // 「我已经会了」：直接毕业
  function known(state, id, today) {
    const c = state.cards[id] || (state.cards[id] = { level: TOP, due: null, reps: 0, lapses: 0, last: null });
    const levelBefore = c.level;
    c.grad = true; c.due = null; c.last = today;
    for (const e of state.today?.entries || []) if (e.id === id && !e.res) e.res = "known";
    return { id, kind: "known", rating: "grad", levelBefore, levelAfter: null, elapsedDays: null, due: null };
  }

  // 下一张：从 index 往后第一张没看完、而且到时间了的；都没到时间的话，20 分钟内的提前出；再往前找没看的
  function next(state, index, now) {
    const es = state.today?.entries || [];
    const open = i => es[i] && !es[i].res;
    const ready = i => open(i) && !(es[i].at > now);
    for (let i = index + 1; i < es.length; i++) if (ready(i)) return i;
    for (let i = 0; i <= index && i < es.length; i++) if (ready(i)) return i;
    let soon = -1;
    es.forEach((e, i) => { if (open(i) && e.at - now <= AHEAD_MS && (soon < 0 || e.at < es[soon].at)) soon = i; });
    return soon;
  }

  function dueText(due, today) {
    if (!due) return "";
    const n = daysBetween(today, due);
    return n <= 0 ? "今天再见" : n === 1 ? "明天见" : `${n} 天后见`;
  }

  // 收尾页用：明天、这周还有多少张
  function outlook(state, deck, today) {
    const live = deck.filter(card => !card.reviewDuplicateOf && !graduated(state, card));
    const dueBy = day => live.filter(card => state.cards[card.id]?.due && state.cards[card.id].due <= day).length;
    const fresh = live.filter(card => isNew(state, card.id)).length;
    return { tomorrow: dueBy(addDays(today, 1)) + Math.min(NEW_PER_DAY, fresh), week: dueBy(addDays(today, 7)), fresh };
  }

  return { LADDER, NEW_PER_DAY, create, migrate, plan, pass, again, known, next, outlook, dueText, addDays, daysBetween };
})();
if (typeof module !== "undefined") module.exports = ReviewV3;
