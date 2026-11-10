"""A small execution state machine. Only actual playback acknowledgements advance it."""
class ExecutionState:
    def __init__(self, plan):
        self.plan = plan
        self.revision = 0
        self.status = 'ready'
        self.index = 0
        self.commands = []
        for step in plan.draft.steps:
            for _ in range(step.repeat):
                ids = plan.sentence_ids if step.kind == 'replay' else [None]
                for sid in ids:
                    self.commands.append({**step.model_dump(), 'sentence_id':sid,
                                          'rate_explicit':'rate' in step.model_fields_set,
                                          'step_id':str(len(self.commands))})

    def next_command(self):
        if self.status in {'cancelled','interrupted','failed','completed'}:
            return None
        if self.index >= len(self.commands):
            self.status = 'completed'
            return None
        cmd = self.commands[self.index]
        self.status = 'waiting' if cmd['kind'] == 'wait' else 'running'
        return {**cmd, 'plan_id':self.plan.id, 'revision':self.revision}

    def ack(self, step_id, revision, status):
        if (self.status != 'running' or revision != self.revision or self.index >= len(self.commands)
                or step_id != self.commands[self.index]['step_id'] or status not in {'ended','failed'}):
            return False
        if status == 'failed':
            self.status = 'failed'
        else:
            self.index += 1
            self.status = 'ready'
        return True

    def cancel(self):
        self.revision += 1
        self.status = 'cancelled'
