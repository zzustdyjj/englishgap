"""Frozen prompt selected by the independent 2026-11-14 comparison."""
QUESTION={'type': 'choice',
 'instructions': 'Decide whether the latest user turn is ready for a response. FIRST concatenate '
                 'ALL current_user_segments in order into ONE utterance. Earlier fragments may be '
                 'incomplete but completed by later fragments. Evaluate the combined meaning, '
                 'never individual fragments separately. previous_dialogue is background only. A '
                 'translation request is complete even with hesitations or awkward grammar. A '
                 'dangling verb missing its complement is not complete. For example, "I only ate" '
                 'is unfinished; "I only ate bread" is complete. ["She is looking for", "her '
                 'keys"] is complete. Explicitly asking to wait blocks a response until the latest '
                 'words release that request.',
 'criteria': {'reply': 'The combined turn now gives an answerable request or a complete message, '
                       'without inventing missing content.',
              'wait': 'The combined turn still lacks its essential continuation, or the latest '
                      'instruction is to keep waiting.'}}
