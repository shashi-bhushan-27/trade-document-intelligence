import {
  useEffect,
  useRef,
  useState,
} from "react";

import { suggestItems } from "../services/api";

const SUGGEST_DEBOUNCE_MS = 250;

// Below this match, a close known item is probably what was meant
// (an OCR misreading like "main" for maize); above it the text is
// just worded differently ("Soyabeen oil crude").
const LIKELY_MISREAD_BELOW = 90;

const SOURCE_LABELS = {
  confirmed: "Confirmed before",
  major: "Common item",
  hsn: "GST HSN",
  sac: "GST SAC",
};

function sameText(a, b) {
  return String(a ?? "").trim().toLowerCase() === String(b ?? "").trim().toLowerCase();
}


/*
  A line item's description, with a dropdown of known items similar
  to it - each with its HSN code. Choosing one sets the description
  and the HSN code together. Out of focus, a likely misreading gets a
  one-click "Did you mean ...?" hint.

  Like FieldSuggestionInput, the list renders in normal flow: the
  items table scrolls horizontally and would clip an overlay.
*/
export default function ItemSuggestionInput({
  value,
  hsnCode,
  label,
  onChange,
  onHsnChange,
}) {
  const [focused, setFocused] = useState(false);
  const [suggestions, setSuggestions] = useState([]);
  const [activeIndex, setActiveIndex] = useState(-1);

  const inputRef = useRef(null);
  const latestRequest = useRef(0);


  // Fetched out of focus too, for the hint.
  useEffect(() => {
    const requestNumber = ++latestRequest.current;

    const timer = setTimeout(async () => {
      try {
        const results = await suggestItems(value, hsnCode);

        if (requestNumber === latestRequest.current) {
          setSuggestions(results);
          setActiveIndex(-1);
        }
      } catch {
        if (requestNumber === latestRequest.current) {
          setSuggestions([]);
        }
      }
    }, SUGGEST_DEBOUNCE_MS);

    return () => clearTimeout(timer);
  }, [value, hsnCode]);


  function choose(suggestion) {
    onChange(suggestion.name);

    if (suggestion.hsn_code) {
      onHsnChange(suggestion.hsn_code);
    }

    inputRef.current?.blur();
  }


  const options = suggestions.filter(
    (suggestion) =>
      !(sameText(suggestion.name, value) && sameText(suggestion.hsn_code, hsnCode))
  );

  const open = focused && options.length > 0;

  const top = suggestions[0];
  const trustedTop = top && (top.source === "confirmed" || top.source === "major");

  // "misread": offer the item itself; "hsn": the name is right but
  // no HSN code was printed/read.
  let hint = null;

  if (!focused && trustedTop && String(value ?? "").trim()) {
    if (!sameText(top.name, value) && top.score < LIKELY_MISREAD_BELOW) {
      hint = {
        kind: "misread",
        text: `Did you mean ${top.name}${top.hsn_code ? ` (HSN ${top.hsn_code})` : ""}?`,
      };
    } else if (!String(hsnCode ?? "").trim() && top.hsn_code) {
      hint = {
        kind: "hsn",
        text: `HSN for ${top.name}: ${top.hsn_code}`,
      };
    }
  }


  return (
    <div className="suggestion-field item-suggestion-field">

      <input
        ref={inputRef}
        className="field-input compact"
        value={value ?? ""}
        aria-label={label}
        aria-autocomplete="list"
        aria-expanded={open}
        onChange={(event) => onChange(event.target.value)}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        onKeyDown={(event) => {
          if (!open) {
            return;
          }

          if (event.key === "ArrowDown") {
            event.preventDefault();
            setActiveIndex((index) => (index + 1) % options.length);
          } else if (event.key === "ArrowUp") {
            event.preventDefault();
            setActiveIndex((index) => (index <= 0 ? options.length - 1 : index - 1));
          } else if (event.key === "Enter" && activeIndex >= 0) {
            event.preventDefault();
            choose(options[activeIndex]);
          } else if (event.key === "Escape") {
            inputRef.current?.blur();
          }
        }}
      />


      {hint && (
        <button
          type="button"
          className="suggestion-hint"
          onClick={() =>
            hint.kind === "misread"
              ? choose(top)
              : onHsnChange(top.hsn_code)
          }
        >
          {hint.text}
        </button>
      )}


      {open && (
        <ul className="suggestion-list" role="listbox">

          <li className="suggestion-heading">
            Known items · choosing one fills the HSN code
          </li>

          {options.map((suggestion, index) => (
            <li key={`${suggestion.source}-${suggestion.name}-${suggestion.hsn_code}`}>
              <button
                type="button"
                role="option"
                tabIndex={-1}
                aria-selected={index === activeIndex}
                className={index === activeIndex ? "suggestion-option active" : "suggestion-option"}
                title={suggestion.description !== suggestion.name ? suggestion.description : undefined}
                onMouseDown={(event) => {
                  // Keep the input from blurring (and the list
                  // unmounting) before the click registers.
                  event.preventDefault();
                  choose(suggestion);
                }}
              >
                <span className="suggestion-value">
                  {suggestion.name}
                </span>

                {suggestion.hsn_code && (
                  <span className="suggestion-code">
                    HSN {suggestion.hsn_code}
                  </span>
                )}

                <span className={`suggestion-source ${suggestion.source}`}>
                  {SOURCE_LABELS[suggestion.source] || suggestion.source}
                </span>

                {String(value ?? "").trim() && suggestion.score > 0 && (
                  <span className="suggestion-score">
                    {Math.round(suggestion.score)}% match
                  </span>
                )}
              </button>
            </li>
          ))}

        </ul>
      )}

    </div>
  );
}
