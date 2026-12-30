"""How the AI translates an example sentence into English, and the check on what it gives.

Shared by every AI feature that translates an example: the word form filled
from a text (`examples.word_form_prompt`) and the translate button
(`examples.translation_prompt`). A fix here improves both.
"""

from core.language import Language
from examples.answers import in_its_script
from words.schemas import MAX_EXAMPLE_LENGTH

# Part of a system prompt with the sentence to translate. Each prompt adds how to
# translate the word being learned: in the sense of the definition the model
# wrote (word form), or of the dictionary's (translate button).
TRANSLATION_RULES = (
    "Translate the sentence into natural English. Keep its meaning and tone, add nothing and leave nothing out. "
    "Keep swearing and slang as strong as they are."
)


def clean_translation(text: object) -> str | None:
    """The AI's English translation with its spaces collapsed, or None if it isn't usable.

    Usable: a non-empty string of at most `MAX_EXAMPLE_LENGTH` characters (an
    example's translation is saved with it), in Latin script without Hangul.
    """
    if not isinstance(text, str):
        return None
    text = " ".join(text.split())
    if not text or len(text) > MAX_EXAMPLE_LENGTH or not in_its_script(text, Language.EN):
        return None
    return text
