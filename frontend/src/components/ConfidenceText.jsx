/*
  Text as OCR read it, with doubtful characters highlighted.

  charConfidences is aligned 1:1 with text (null for layout
  whitespace that wasn't read from the page). Runs of confidently
  read characters are rendered as plain text; each doubtful
  character gets its own highlighted span with its confidence as
  a tooltip, so a reviewer can see exactly which character to check.
*/

import { DOUBTFUL_CHAR_CONFIDENCE } from "../utils/review";

export default function ConfidenceText({
  text = "",
  charConfidences = null,
}) {
  if (!charConfidences || charConfidences.length !== text.length) {
    return text;
  }

  const parts = [];
  let run = "";

  for (let index = 0; index < text.length; index += 1) {
    const confidence = charConfidences[index];
    // Word gaps are scored too, but a highlighted space is invisible
    // and rarely changes a value, so only visible characters count.
    const doubtful =
      confidence !== null &&
      confidence !== undefined &&
      confidence < DOUBTFUL_CHAR_CONFIDENCE &&
      !/\s/.test(text[index]);

    if (!doubtful) {
      run += text[index];
      continue;
    }

    if (run) {
      parts.push(run);
      run = "";
    }

    parts.push(
      <mark
        key={index}
        className="ocr-char-doubtful"
        title={`Read as "${text[index]}" with ${Math.round(confidence * 100)}% confidence`}
      >
        {text[index]}
      </mark>
    );
  }

  if (run) {
    parts.push(run);
  }

  return parts;
}
