"""The short hint of names and terms the speech model listens for."""

PROMPT_ROOM = 600  # characters of words that fit (Whisper's prompt window is about 224 tokens)


def vocabulary_prompt(vocab: list[str]) -> str | None:
    """A natural code-switched sentence primes Whisper better than a bare list, and keeps its style."""
    if not vocab:
        return None
    terms = ""
    for v in vocab:
        if len(terms) + len(v) > PROMPT_ROOM:  # the rest does not fit (Claude still gets every word)
            break
        terms += (", " if terms else "") + v
    return f"Diskusi tim dalam bahasa Indonesia dan English. Nama dan istilah: {terms}."
