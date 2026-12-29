import os
import pytest
from phoenix.config import Config
from phoenix.llm import OllamaClient

@pytest.mark.skipif(os.getenv('PHOENIX_LIVE_TEST') != '1', reason='Requires running local Ollama and installed model')
def test_live_ollama():
    assert OllamaClient(Config.from_env()).smoke_test() == {'answer':4}
