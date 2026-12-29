"""Minimal local Ollama HTTP client, with no external dependencies."""
import json
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError
from .config import Config

class LLMError(RuntimeError):
    pass

class OllamaClient:
    def __init__(self, config: Config):
        self.config = config

    def _request(self, path, payload=None):
        request = Request('http://127.0.0.1:11434' + path,
                          data=None if payload is None else json.dumps(payload).encode(),
                          headers={'Content-Type': 'application/json'})
        try:
            with urlopen(request, timeout=self.config.timeout) as response:
                result = json.load(response)
        except HTTPError as exc:
            raise LLMError(f'Ollama HTTP error {exc.code}') from exc
        except (TimeoutError, URLError, OSError) as exc:
            raise LLMError(f'Ollama connection or timeout: {exc}') from exc
        except (ValueError, UnicodeError) as exc:
            raise LLMError('Invalid Ollama JSON response') from exc
        if not isinstance(result, dict) or 'error' in result:
            raise LLMError('Invalid or unsuccessful Ollama response')
        return result

    def models(self):
        models = self._request('/api/tags').get('models')
        if not isinstance(models, list) or any(not isinstance(m, dict) or not isinstance(m.get('name'), str) for m in models):
            raise LLMError('Invalid model list')
        return [m['name'] for m in models]

    def generate(self, prompt, schema=None):
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError('Prompt cannot be empty')
        payload = {'model': self.config.model, 'prompt': prompt, 'stream': False, 'options': {'temperature': 0}}
        if schema is not None:
            payload['format'] = schema
        result = self._request('/api/generate', payload)
        text = result.get('response')
        if result.get('done') is not True or not isinstance(text, str) or not text.strip():
            raise LLMError('Incomplete or empty model response')
        return text

    def smoke_test(self):
        if self.config.model not in self.models():
            raise LLMError(f'Model not installed: {self.config.model}')
        schema = {'type': 'object', 'properties': {'answer': {'type': 'integer'}}, 'required': ['answer'], 'additionalProperties': False}
        try:
            result = json.loads(self.generate('What is 2 + 2? Return JSON with integer answer.', schema))
        except ValueError as exc:
            raise LLMError('Model returned invalid structured JSON') from exc
        if not isinstance(result, dict) or set(result) != {'answer'} or type(result['answer']) is not int or result['answer'] != 4:
            raise LLMError('Structured response failed validation')
        return result

    def stream_chat(self, messages):
        body = dict(model=self.config.model, messages=messages, stream=True,
                    options=dict(num_ctx=8192, num_predict=1600))
        req = Request('http://127.0.0.1:11434/api/chat', json.dumps(body).encode(),
                      {'Content-Type':'application/json'})
        with urlopen(req, timeout=self.config.timeout) as stream:
            for line in stream:
                if not line.strip():
                    continue
                row=json.loads(line)
                if 'error' in row:
                    raise LLMError('Chat failed')
                part=row.get('message',{}).get('content','')
                if part:
                    yield part
                if row.get('done') is True:
                    return
        raise LLMError('Interrupted response')
