"""Common sampling settings for collection and replay."""

from serve import MODEL


def params(seed, thinking, greedy=False):
    return {
        "model": MODEL,
        "temperature": 0.0 if greedy else 1.0,
        "top_p": 0.9,
        "top_k": -1,
        "min_p": 0.0,
        "repetition_penalty": 1.0,
        "presence_penalty": 0.0,
        "frequency_penalty": 0.0,
        "seed": seed,
        "max_tokens": 2048,
        "stream": False,
        "n": 1,
        "chat_template_kwargs": {"enable_thinking": thinking},
    }
