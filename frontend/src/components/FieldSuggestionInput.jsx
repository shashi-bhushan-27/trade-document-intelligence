import {
  useEffect,
  useRef,
  useState,
} from "react";

import { suggestMasterValues } from "../services/api";

const SUGGEST_DEBOUNCE_MS = 250;

/*
  Editable field value with a dropdown of known-good values
  (from past reviewer corrections) that fuzzy-match what is
  typed, e.g. the correct GSTIN when OCR misread a character.

  The list renders in normal flow under the input rather than
  as a floating overlay: the fields table scrolls horizontally
  on narrow screens, which would clip an absolutely positioned
  dropdown.
*/
export default function FieldSuggestionInput({
  fieldKey,
  label,
  value,
  onChange,
}) {
  const [
    focused,
    setFocused,
  ] = useState(false);

  const [
    suggestions,
    setSuggestions,
  ] = useState([]);

  const [
    activeIndex,
    setActiveIndex,
  ] = useState(-1);

  const inputRef =
    useRef(null);

  const latestRequest =
    useRef(0);


  useEffect(() => {

    if (!focused) {
      return undefined;
    }

    const requestNumber =
      ++latestRequest.current;

    const timer =
      setTimeout(async () => {

        try {

          const results =
            await suggestMasterValues(
              fieldKey,
              value
            );

          if (
            requestNumber ===
            latestRequest.current
          ) {
            setSuggestions(
              results.filter(
                (item) =>
                  item.value !== value
              )
            );

            setActiveIndex(-1);
          }

        } catch {

          if (
            requestNumber ===
            latestRequest.current
          ) {
            setSuggestions([]);
          }
        }

      }, SUGGEST_DEBOUNCE_MS);


    return () =>
      clearTimeout(timer);

  }, [
    fieldKey,
    value,
    focused,
  ]);


  function choose(
    suggestion
  ) {
    onChange(
      suggestion.value
    );

    setSuggestions([]);

    inputRef.current?.blur();
  }


  const open =
    focused &&
    suggestions.length > 0;


  return (
    <div className="suggestion-field">

      <input
        ref={inputRef}
        className="field-input"
        value={value ?? ""}
        aria-label={label}
        aria-autocomplete="list"
        aria-expanded={open}
        onChange={(event) =>
          onChange(
            event.target.value
          )
        }
        onFocus={() =>
          setFocused(true)
        }
        onBlur={() =>
          setFocused(false)
        }
        onKeyDown={(event) => {
          if (!open) {
            return;
          }

          if (event.key === "ArrowDown") {
            event.preventDefault();
            setActiveIndex(
              (index) =>
                (index + 1) % suggestions.length
            );
          } else if (event.key === "ArrowUp") {
            event.preventDefault();
            setActiveIndex(
              (index) =>
                index <= 0
                  ? suggestions.length - 1
                  : index - 1
            );
          } else if (
            event.key === "Enter" &&
            activeIndex >= 0
          ) {
            event.preventDefault();
            choose(
              suggestions[activeIndex]
            );
          } else if (event.key === "Escape") {
            setSuggestions([]);
          }
        }}
      />


      {open && (
        <ul
          className="suggestion-list"
          role="listbox"
        >

          <li className="suggestion-heading">
            Known values
          </li>

          {suggestions.map(
            (suggestion, index) => (
              <li
                key={
                  suggestion.value
                }
              >
                <button
                  type="button"
                  role="option"
                  tabIndex={-1}
                  aria-selected={
                    index === activeIndex
                  }
                  className={
                    index === activeIndex
                      ? "suggestion-option active"
                      : "suggestion-option"
                  }
                  onMouseDown={(event) => {
                    // Keep the input from blurring (and the list
                    // unmounting) before the click registers.
                    event.preventDefault();
                    choose(suggestion);
                  }}
                >
                  <span className="suggestion-value">
                    {suggestion.value}
                  </span>

                  {suggestion.entity_name && (
                    <span className="suggestion-entity">
                      {suggestion.entity_name}
                    </span>
                  )}

                  <span className="suggestion-score">
                    {Math.round(
                      suggestion.score
                    )}% match
                  </span>
                </button>
              </li>
            )
          )}

        </ul>
      )}

    </div>
  );
}
