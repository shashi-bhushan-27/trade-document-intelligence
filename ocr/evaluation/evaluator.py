from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher


def normalize_text(text: str) -> str:
    """
    Normalize OCR/reference text for comparison.

    This removes formatting differences caused by:
    - multiple spaces
    - newlines
    - tabs
    - leading/trailing whitespace

    Punctuation and symbols are preserved because they can
    be important in trade documents.
    """

    text = text.lower()

    # Convert all whitespace sequences into one space.
    text = re.sub(
        r"\s+",
        " ",
        text,
    )

    return text.strip()


def tokenize(text: str) -> list[str]:
    """
    Convert normalized text into word-level tokens.
    """

    normalized = normalize_text(text)

    if not normalized:
        return []

    return normalized.split()


def levenshtein_distance(
    reference: str,
    prediction: str,
) -> int:
    """
    Calculate character-level Levenshtein distance.

    Operations:
    - insertion
    - deletion
    - substitution
    """

    if reference == prediction:
        return 0

    if not reference:
        return len(prediction)

    if not prediction:
        return len(reference)

    # Use the shorter string as the DP column.
    if len(reference) < len(prediction):
        reference, prediction = prediction, reference

    previous_row = list(
        range(len(prediction) + 1)
    )

    for i, ref_char in enumerate(
        reference,
        start=1,
    ):
        current_row = [i]

        for j, pred_char in enumerate(
            prediction,
            start=1,
        ):
            insertion = (
                current_row[j - 1] + 1
            )

            deletion = (
                previous_row[j] + 1
            )

            substitution = (
                previous_row[j - 1]
                + (ref_char != pred_char)
            )

            current_row.append(
                min(
                    insertion,
                    deletion,
                    substitution,
                )
            )

        previous_row = current_row

    return previous_row[-1]


def word_levenshtein_distance(
    reference_words: list[str],
    prediction_words: list[str],
) -> int:
    """
    Calculate Levenshtein distance at word level.
    """

    if reference_words == prediction_words:
        return 0

    if not reference_words:
        return len(prediction_words)

    if not prediction_words:
        return len(reference_words)

    previous_row = list(
        range(len(prediction_words) + 1)
    )

    for i, ref_word in enumerate(
        reference_words,
        start=1,
    ):
        current_row = [i]

        for j, pred_word in enumerate(
            prediction_words,
            start=1,
        ):
            insertion = (
                current_row[j - 1] + 1
            )

            deletion = (
                previous_row[j] + 1
            )

            substitution = (
                previous_row[j - 1]
                + (ref_word != pred_word)
            )

            current_row.append(
                min(
                    insertion,
                    deletion,
                    substitution,
                )
            )

        previous_row = current_row

    return previous_row[-1]


def character_error_rate(
    reference: str,
    prediction: str,
) -> float:
    """
    Calculate Character Error Rate (CER).

    Lower is better.
    0.0 means an exact character-level match.
    """

    reference = normalize_text(reference)
    prediction = normalize_text(prediction)

    if not reference:
        return (
            0.0
            if not prediction
            else 1.0
        )

    distance = levenshtein_distance(
        reference,
        prediction,
    )

    return distance / len(reference)


def word_error_rate(
    reference: str,
    prediction: str,
) -> float:
    """
    Calculate Word Error Rate (WER).

    Lower is better.
    0.0 means an exact word sequence match.
    """

    reference_words = tokenize(reference)
    prediction_words = tokenize(prediction)

    if not reference_words:
        return (
            0.0
            if not prediction_words
            else 1.0
        )

    distance = word_levenshtein_distance(
        reference_words,
        prediction_words,
    )

    return distance / len(reference_words)


def normalized_similarity(
    reference: str,
    prediction: str,
) -> float:
    """
    Calculate sequence similarity.

    This metric is order-sensitive.

    Higher is better.
    """

    reference = normalize_text(reference)
    prediction = normalize_text(prediction)

    return SequenceMatcher(
        None,
        reference,
        prediction,
    ).ratio()


def content_precision_recall_f1(
    reference: str,
    prediction: str,
) -> dict[str, float]:
    """
    Calculate order-independent word-level
    precision, recall, and F1.

    This is useful for document OCR because OCR engines
    may detect the correct words but return them in a
    different layout/order.

    Duplicate words are counted using a Counter.
    """

    reference_tokens = tokenize(reference)
    prediction_tokens = tokenize(prediction)

    reference_counter = Counter(
        reference_tokens
    )

    prediction_counter = Counter(
        prediction_tokens
    )

    matched_tokens = sum(
        (
            reference_counter
            & prediction_counter
        ).values()
    )

    prediction_count = len(
        prediction_tokens
    )

    reference_count = len(
        reference_tokens
    )

    if prediction_count == 0:
        precision = 0.0
    else:
        precision = (
            matched_tokens
            / prediction_count
        )

    if reference_count == 0:
        recall = (
            1.0
            if prediction_count == 0
            else 0.0
        )
    else:
        recall = (
            matched_tokens
            / reference_count
        )

    if precision + recall == 0:
        f1 = 0.0
    else:
        f1 = (
            2 * precision * recall
            / (precision + recall)
        )

    return {
        "content_precision": precision,
        "content_recall": recall,
        "content_f1": f1,
    }


def evaluate_text(
    reference: str,
    prediction: str,
) -> dict[str, float]:
    """
    Calculate all OCR evaluation metrics.

    Returns:
        CER
        WER
        sequence similarity
        content precision
        content recall
        content F1
    """

    cer = character_error_rate(
        reference,
        prediction,
    )

    wer = word_error_rate(
        reference,
        prediction,
    )

    similarity = normalized_similarity(
        reference,
        prediction,
    )

    content_metrics = (
        content_precision_recall_f1(
            reference,
            prediction,
        )
    )

    return {
        "cer": round(cer, 4),
        "wer": round(wer, 4),
        "similarity": round(
            similarity,
            4,
        ),
        "content_precision": round(
            content_metrics[
                "content_precision"
            ],
            4,
        ),
        "content_recall": round(
            content_metrics[
                "content_recall"
            ],
            4,
        ),
        "content_f1": round(
            content_metrics[
                "content_f1"
            ],
            4,
        ),
    }