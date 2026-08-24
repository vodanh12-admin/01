from app.ai.token_counter import TokenCounter


def test_estimate_empty():
    tc = TokenCounter()
    assert tc.estimate("") == 0
    assert tc.estimate(None) == 0  # type: ignore[arg-type]


def test_estimate_text():
    tc = TokenCounter(chars_per_token=4)
    assert tc.estimate("abcd") == 1
    assert tc.estimate("abcdefgh") == 2


def test_estimate_history():
    tc = TokenCounter(chars_per_token=4)
    history = [{"text": "abcd"}, {"text": "efgh"}]
    assert tc.estimate_history(history) == 2
