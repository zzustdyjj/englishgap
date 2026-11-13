"""Opt-in second experiment. No runtime imports, audio, database or account changes.

Questions separate unfinished content from willingness to receive a response.
Relation uncertainty is retained as unknown rather than used as a blanket veto.
"""
from .turn_intent import IntentDecision, IntentPolicy, IntentSnapshot, JudgeScores, RELATIONS


QUESTION_VERSION = 'jev-turn-v2.1'
POLICY_VERSION = 'jev-policy-v2-reviewed'
QUESTIONS = {
    'complete': (
        'Considering the latest user purpose and the previous tutor question, is there enough '
        'expressed meaning to respond to that purpose without inventing the missing rest of the user thought? '
        'A question asking for an explanation, a request for a hint, a finished account of an event, '
        'or a contextually relevant short answer is sufficient. Incorrect English grammar does not '
        'make meaning insufficient. A clause introducing a reason without that reason, a cut-off '
        'phrase, or an announced repair without its replacement is insufficient. Evaluate the '
        'combined segments, not just the last fragment; a newer question can replace an abandoned thought.'
    ),
    'yielding': (
        'Is it appropriate for the tutor to take a conversational turn now? A completed answer to '
        'the tutor, a completed report, or a direct question normally invites a response WITHOUT '
        'needing an explicit permission phrase. A brief yes/no/acknowledgment counts as an answer '
        'when the previous question calls for it. Bare hesitation, a still-unfinished thought, '
        'an uncompleted self-correction, or an effective request to keep waiting does NOT invite '
        'a response. Use the latest effective request, not a superseded waiting instruction. '
        'Do not infer that a sentence is finished from ASR punctuation or silence alone.'
    ),
    'hold': (
        'Does the user currently explicitly require the tutor NOT to respond yet? '
        'Examples of the intent are wanting more thinking time or saying they have not finished. '
        'A previous wait remains active unless the latest speech releases it or requests help now. '
        'A quoted phrase being translated/explained is not a command. Negated waiting and a '
        'new request to explain, give a hint, or go ahead release the old wait. '
        'Mere uncertainty about an answer or a brief affirmative answer is not a wait command.'
    ),
    'help': (
        'Does the latest effective user request explicitly ask for help now, such as explaining '
        'something, supplying a missing expression, giving a hint, or taking over speaking? '
        'A direct learning question is help. Thinking sounds alone are not help. Exclude quoted '
        'requests and negated requests. Judge what is requested NOW rather than an earlier request.'
    ),
    'unfinished': (
        'Is the user CURRENTLY still in the middle of expressing their thought, with an unresolved '
        'dependency or announced continuation that the user has yet to supply? Inspect the actual '
        'ending across all segments: an introduced reason without its content, a verb phrase '
        'that still needs its intended complement, a cut-off list item, or a repair without its '
        'replacement are strong evidence. A trailing ASR period does not complete them. '
        'A supplied complement completes the earlier fragment. Do not demand a full grammatical '
        'sentence from a contextual short answer or penalize learner grammar. A clearly abandoned '
        'thought followed by a new complete question has no remaining dependency for the new request. '
        'A request for a missing word is already a complete request, not unfinished speech.'
    ),
}

# Preserve the first diagnostic template rather than silently rewriting provenance.
INITIAL_QUESTIONS = QUESTIONS
QUESTIONS = {**INITIAL_QUESTIONS,
    'complete': (
        'Does the latest ACTIVE user intent already give enough information for a relevant tutor '
        'response? A direct question, a hint request, or permission to answer now is itself a '
        'complete intent, even if an earlier story or exercise is unfinished. A short answer is '
        'complete when it answers the last tutor question. For a narrative inspect its LAST '
        'clause: earlier complete clauses do not finish an unresolved ending. Do not mistake '
        'learner grammar errors for missing intent. ASR periods are not evidence of completeness.'
    ),
    'yielding': (
        'Is the user currently inviting the tutor to respond? A direct question, request for '
        'a missing expression, or instruction to go ahead invites a response even if it changes '
        'the task. A contextually relevant short answer or finished narration also invites a '
        'response by default, without an explicit handoff phrase. Evaluate the newest effective '
        'intent; later permission supersedes earlier waiting. A still-open clause, hesitation '
        'without a question, self-repair awaiting a replacement, or active wait instruction '
        'does not invite a response. Ignore punctuation inserted by ASR.'
    ),
    'unfinished': (
        'Inspect the ending of the latest ACTIVE user expression. Is it still waiting for the '
        'speaker to supply a missing complement or an explicitly announced continuation? '
        'Judge the last clause, not whether earlier clauses convey something. Distinguish '
        'intransitive endings such as "I was walking" from transitive endings such as '
        '"I was carrying" or "They were enjoying", which leave WHAT unspecified. '
        'Likewise a dangling preposition, reason, conditional outcome, or repair can be open. '
        'Evaluate the entire ordered sequence: a later complement closes the dependency. '
        'A full stop inserted by ASR does not supply a complement. Do not require full grammar '
        'from a short contextual answer. A direct request for help or permission to answer is '
        'already complete AS A REQUEST and supersedes an unfinished earlier narrative. '
        'Quoted unfinished phrases inside a complete question are not unfinished user speech.'
    ),
}


def decide_v2(snapshot: IntentSnapshot, scores: JudgeScores | None, policy: IntentPolicy) -> IntentDecision:
    def result(action, reason, relation=None):
        return IntentDecision(snapshot.key, action, reason, policy.version, relation)

    if not snapshot.ready or not snapshot.within_budget or snapshot.playback_state == 'playing':
        return result('uncertain', 'input_not_ready')
    if scores is None:
        return result('uncertain', 'judge_unavailable')
    if scores.question_version != QUESTION_VERSION:
        return result('uncertain', 'question_version_mismatch')
    if scores.hold >= policy.high:
        if scores.yielding >= policy.high or scores.help >= policy.high:
            return result('uncertain', 'conflicting_control')
        return result('hold', 'explicit_wait')
    if scores.hold > policy.low:
        return result('uncertain', 'wait_unclear')

    # An unknown relation may be resolved later; never claim an uncertain merge.
    relation = scores.relation
    if relation is not None and scores.relation_probabilities[RELATIONS.index(relation)] < policy.high:
        relation = None
    if scores.unfinished >= policy.high:
        if scores.help >= policy.high:
            return result('uncertain', 'conflicting_unfinished_help', relation)
        return result('continue', 'unfinished_content', relation)
    if scores.yielding <= policy.low:
        return result('continue', 'retains_floor', relation)
    if scores.unfinished > policy.low:
        return result('uncertain', 'unfinished_unclear', relation)
    if scores.help >= policy.high and scores.yielding > policy.low:
        return result('help', 'explicit_help', relation)
    if scores.complete >= policy.high and scores.yielding >= policy.high:
        return result('yield', 'ready_and_handed_over', relation)
    return result('uncertain', 'ambiguous_boundary', relation)
