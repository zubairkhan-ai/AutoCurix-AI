from dataclasses import dataclass
from pathlib import Path
import os

@dataclass(frozen=True)
class Config:
    workspace: Path
    model: str = 'qwen2.5:3b'
    max_retries: int = 3
    timeout: int = 300
    dataset_max_bytes: int = 20_000_000
    def __post_init__(self):
        if not self.model.strip() or self.max_retries < 0 or self.timeout <= 0 or self.dataset_max_bytes <= 0:
            raise ValueError('Invalid configuration')
    @classmethod
    def from_env(cls):
        return cls(Path(os.getenv('PHOENIX_WORKSPACE', 'workspace')).resolve(), os.getenv('PHOENIX_MODEL', 'qwen2.5:3b'), int(os.getenv('PHOENIX_MAX_RETRIES', '3')), int(os.getenv('PHOENIX_TIMEOUT', '300')), int(os.getenv('PHOENIX_DATASET_MAX_BYTES', '20000000')))
    def initialize(self):
        for name in ('datasets', 'artifacts', 'logs', 'memory'):
            (self.workspace / name).mkdir(parents=True, exist_ok=True)
    def dataset_path(self, name):
        root = (self.workspace / 'datasets').resolve()
        path = (root / name).resolve()
        if not path.is_relative_to(root) or path.suffix.lower() != '.csv':
            raise ValueError('Dataset must be a CSV inside datasets')
        return path
