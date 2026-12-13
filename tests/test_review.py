import pytest

from tahsin.review import ReviewDocument, ReviewError


def test_sentence_ranges_keep_separators_and_previous_line_context():
    text = "  À revoir, p. 12…\u00a0Puis « vraiment ?\u00a0»\r\n\n  مرحبًا  "
    document = ReviewDocument(text)
    first, second, third = document.sentences

    assert [sentence.text for sentence in document.sentences] == [
        "À revoir, p. 12…", "Puis « vraiment ?\u00a0»", "مرحبًا"
    ]
    assert [sentence.line for sentence in document.sentences] == [1, 1, 3]
    assert all(text[sentence.start : sentence.end] == sentence.text for sentence in document.sentences)
    assert first.eligible and second.eligible and not third.eligible
    assert document.prepare(1).previous == first.text
    assert document.prepare(2).previous is None
    assert document.text == text


def test_unicode_latin_letters_can_be_checked():
    document = ReviewDocument("É. Œ. مَرْحَبًا. 123.")
    assert [sentence.eligible for sentence in document.sentences] == [True, True, False, False]


def test_any_writing_system_can_be_checked_while_arabic_stays_protected():
    document = ReviewDocument("Привет. Γεια. שלום. 你好。हैलो। مرحبا؟ 123. 😀!", language="Ελληνικά")
    assert [sentence.eligible for sentence in document.sentences] == [
        True, True, True, True, True, False, False, False
    ]


def test_unspaced_sentence_boundaries_preserve_offsets_and_context():
    text = "  「本当？」はい。你好！再见。\r\nनमस्ते।फिर मिलेंगे।"
    document = ReviewDocument(text, language="Japanese")
    assert [sentence.text for sentence in document.sentences] == [
        "「本当？」", "はい。", "你好！", "再见。", "नमस्ते।", "फिर मिलेंगे।"
    ]
    assert all(text[s.start : s.end] == s.text for s in document.sentences)
    assert document.prepare(1).previous == "「本当？」"
    assert document.prepare(4).previous is None


def test_titles_and_abbreviations_follow_the_proofreading_language():
    english = ReviewDocument("Mr. Lee met Dr. Bell. Mrs. Lee left.", language="English")
    assert [s.text for s in english.sentences] == ["Mr. Lee met Dr. Bell.", "Mrs. Lee left."]
    french = ReviewDocument("M. Dupont arrive. Mme. Durand part.")
    assert [s.text for s in french.sentences] == ["M. Dupont arrive.", "Mme. Durand part."]


def test_arabic_protection_is_independent_of_language_and_applies_to_context():
    document = ReviewDocument("مرحبا. Привет بك.", language="Arabic")
    assert not document.sentences[0].eligible
    assert document.sentences[1].eligible
    prepared = document.prepare(1)
    assert prepared.previous == "[[TAHSIN_ARABIC_PREVIOUS_1]]."
    assert prepared.text == "Привет [[TAHSIN_ARABIC_1]]."
    with pytest.raises(ReviewError):
        document.set_suggestions(1, prepared, "Привет مرحبا [[TAHSIN_ARABIC_1]].")


def test_unprotected_arabic_can_be_reviewed_and_edited_but_markers_are_rejected():
    document = ReviewDocument("كيف حالك؟ انا بخير. ١٢٣.", language="العربية", protect_arabic=False)
    assert [s.eligible for s in document.sentences] == [True, True, False]
    prepared = document.prepare(1)
    assert prepared.previous == "كيف حالك؟"
    assert prepared.text == "انا بخير."
    with pytest.raises(ReviewError):
        document.set_suggestions(1, prepared, "أنا [[TAHSIN_ARABIC_1]].")
    document.set_suggestions(1, prepared, "أنا بخير.")
    document.accept(1)
    assert document.text == "كيف حالك؟ أنا بخير. ١٢٣."


def test_mixed_text_preserves_arabic_marks_joiners_and_spacing():
    arabic = "مَرْحَبًا\u200d\u00a0بِكُمْ\ufd3e۱۲۳\ufd3f"
    source = f"je parlé {arabic} et je finit.  Puis."
    document = ReviewDocument(source)
    prepared = document.prepare(0)
    assert prepared.text == "je parlé [[TAHSIN_ARABIC_1]] et je finit."
    assert arabic not in document.prepare(1).previous

    corrected = "Je parle [[TAHSIN_ARABIC_1]] et je finis."
    patches = document.set_suggestions(0, prepared, corrected)
    arabic_start = source.index(arabic)
    arabic_end = arabic_start + len(arabic)
    assert all(patch.end <= arabic_start or patch.start >= arabic_end for patch in patches)

    document.accept(0)
    assert document.text == f"Je parle {arabic} et je finis.  Puis."


@pytest.mark.parametrize(
    "corrected",
    [
        "Salut oui [[TAHSIN_ARABIC_2]] encore.",
        "Salut [[TAHSIN_ARABIC_1]] oui [[TAHSIN_ARABIC_3]] encore.",
        "Salut [[TAHSIN_ARABIC_2]] oui [[TAHSIN_ARABIC_1]] encore.",
        "Salut [[TAHSIN_ARABIC_1]] [[TAHSIN_ARABIC_1]] oui [[TAHSIN_ARABIC_2]] encore.",
        "Salut [[TAHSIN_ARABIC_1]] آخر oui [[TAHSIN_ARABIC_2]] encore.",
        "Salut [[TAHSIN_ARABIC_1]] oui [[TAHSIN_ARABIC_2]]\nencore.",
    ],
)
def test_invalid_responses_never_expose_unsafe_suggestions(corrected):
    document = ReviewDocument("Salut مرحبا oui العربية encore.")
    prepared = document.prepare(0)
    with pytest.raises(ReviewError):
        document.set_suggestions(0, prepared, corrected)
    assert document.sentences[0].patches == ()


def test_existing_marker_text_is_distinct_from_generated_markers():
    document = ReviewDocument("Il écrit [[TAHSIN_ARABIC_1]] puis مرحبا.")
    prepared = document.prepare(0)
    assert "[[TAHSIN_ARABIC_1]]" in prepared.text
    assert "[[TAHSIN_ARABIC__1]]" in prepared.text
    assert document.set_suggestions(0, prepared, prepared.text) == ()


def test_apply_individual_edits_out_of_order_then_accept_remaining_edits():
    document = ReviewDocument("😀 il vaa vite!\n\u00a0le chat dormx.")
    first, second = document.sentences
    document.set_suggestions(0, document.prepare(0), "😀 Il va vite !")
    document.set_suggestions(1, document.prepare(1), "Le chat dort.")

    insertion = next(patch for patch in first.patches if patch.kind == "insert")
    document.accept(0, insertion)
    deletion = next(patch for patch in first.patches if patch.kind == "delete")
    document.accept(0, deletion)

    original = document.text
    absolute_edits = document.accept(1)
    assert absolute_edits[0].start > absolute_edits[-1].start
    for edit in absolute_edits:
        assert original[edit.start : edit.end] == edit.original
        original = original[: edit.start] + edit.replacement + original[edit.end :]

    assert second.text == "Le chat dort."
    assert original == document.text == "😀 il va vite !\n\u00a0Le chat dort."
    document.accept(0)
    assert document.text == "😀 Il va vite !\n\u00a0Le chat dort."


def test_later_ranges_and_context_update_after_edit_started_after_them():
    document = ReviewDocument("Il vaa! Un example.")
    prepared_second = document.prepare(1)
    document.set_suggestions(0, document.prepare(0), "Il va !")
    document.accept(0)

    assert document.prepare(1).previous == "Il va !"
    document.set_suggestions(1, prepared_second, "Un exemple.")
    document.accept(1)
    assert document.text == "Il va ! Un exemple."


def test_stale_results_cannot_replace_current_suggestions():
    document = ReviewDocument("un exemple.")
    prepared = document.prepare(0)
    another_document = ReviewDocument(document.text)
    with pytest.raises(ReviewError):
        another_document.set_suggestions(0, prepared, "Un exemple.")

    document.set_suggestions(0, prepared, "Un exemple.")
    document.accept(0)
    with pytest.raises(ReviewError):
        document.set_suggestions(0, prepared, "Un exemple du jour.")


def test_long_repetitive_sentences_keep_local_edits_and_bound_large_diffs():
    repeated = "a" * 20_000
    original = f"x{repeated}b{repeated}x"
    document = ReviewDocument(original)
    prepared = document.prepare(0)
    assert document.set_suggestions(0, prepared, original) == ()

    local = f"x{repeated}c{repeated}x"
    patch, = document.set_suggestions(0, prepared, local)
    assert (patch.start, patch.end, patch.original, patch.replacement) == (20_001, 20_002, "b", "c")

    wide = f"y{repeated}b{repeated}y"
    patch, = document.set_suggestions(0, prepared, wide)
    assert (patch.original, patch.replacement) == (original, wide)
    document.accept(0)
    assert document.text == wide
