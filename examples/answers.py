"""Checks shared by every AI answer: the JSON object in it, and the script it's written in.

Used by example generation (`examples.prompt`), word forms
(`examples.word_form_prompt`) and translations (`examples.translation`). Each
feature adds its own checks on top.
"""

import json
import re

from core.language import Language

_HANGUL = re.compile(r"[가-힣]")
_LATIN = re.compile(r"[a-zA-ZÀ-ÿ]")


def json_object(content: str) -> dict | None:
    """The JSON object in a model's answer, or None if there's none.

    Gemma has no JSON mode, so the object may come with text around it, like a
    Markdown fence: that is ignored.
    """
    found = re.search(r"\{.*\}", content, re.DOTALL)
    if found is None:
        return None
    try:
        data = json.loads(found.group())
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def in_its_script(text: str, language: Language) -> bool:
    """Korean text has Hangul; English and Spanish text has Latin letters and no Hangul.

    Catches answers in the wrong language, such as an English sentence with a
    Korean "translation".
    """
    if language == Language.KO:
        return bool(_HANGUL.search(text))
    return bool(_LATIN.search(text)) and not _HANGUL.search(text)
