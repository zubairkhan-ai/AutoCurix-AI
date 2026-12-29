from dataclasses import dataclass, field
from uuid import uuid4

@dataclass
class TaskState:
    objective: str
    task_id: str = field(default_factory=lambda: str(uuid4()))
    status: str = 'pending'
    events: list = field(default_factory=list)
    def __post_init__(self):
        if not self.objective.strip():
            raise ValueError('Objective cannot be empty')
    def transition(self, status):
        allowed = {'pending': {'running'}, 'running': {'succeeded', 'failed'}, 'succeeded': set(), 'failed': set()}
        if status not in allowed[self.status]:
            raise ValueError('Invalid transition')
        self.events.append({'from': self.status, 'to': status})
        self.status = status
