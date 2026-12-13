"""Language preferences shared by the editor and proofreading pipeline."""

DEFAULT_PROOFREADING_LANGUAGE = "French"
INTERFACE_LANGUAGES = {"en": "English", "fr": "Français"}


def normalize_language(language: str) -> str:
    """Keep the user's language name or regional variant, including non-Latin names."""
    return language.strip() or DEFAULT_PROOFREADING_LANGUAGE


def is_french(language: str) -> bool:
    return normalize_language(language).casefold() in {"french", "français", "francais", "fr"}
