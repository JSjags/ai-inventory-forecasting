"use client";

import {
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
} from "react";

export interface CustomSelectOption {
  value: string;
  label: string;
  hint?: string;
  badge?: string;
}

interface CustomSelectProps {
  id: string;
  name?: string;
  value: string;
  options: CustomSelectOption[];
  placeholder?: string;
  disabled?: boolean;
  hasWarning?: boolean;
  hasError?: boolean;
  onChange: (nextValue: string) => void;
}

export function CustomSelect({
  id,
  name,
  value,
  options,
  placeholder = "Select an option...",
  disabled = false,
  hasWarning = false,
  hasError = false,
  onChange,
}: CustomSelectProps) {
  const listboxId = useId();
  const rootRef = useRef<HTMLDivElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const optionRefs = useRef<Array<HTMLButtonElement | null>>([]);

  const [open, setOpen] = useState(false);
  const [openUpward, setOpenUpward] = useState(false);
  const [activeIndex, setActiveIndex] = useState<number>(-1);

  const selectedIndex = useMemo(
    () => options.findIndex((opt) => opt.value === value),
    [options, value],
  );
  const selectedOption = selectedIndex >= 0 ? options[selectedIndex] : null;

  // Close on outside click.
  useEffect(() => {
    if (!open) {
      return;
    }
    function handlePointerDown(event: MouseEvent) {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", handlePointerDown);
    return () => document.removeEventListener("mousedown", handlePointerDown);
  }, [open]);

  // Keep active option visible inside scrollable listboxes.
  useEffect(() => {
    if (open && activeIndex >= 0) {
      optionRefs.current[activeIndex]?.scrollIntoView({ block: "nearest" });
    }
  }, [open, activeIndex]);

  function openMenu(initialIndex?: number) {
    if (disabled || options.length === 0) {
      return;
    }
    if (triggerRef.current) {
      const rect = triggerRef.current.getBoundingClientRect();
      const spaceBelow = window.innerHeight - rect.bottom;
      const estimatedHeight = Math.min(options.length * 54 + 16, 280);
      setOpenUpward(spaceBelow < estimatedHeight && rect.top > spaceBelow);
    }
    const nextIdx =
      initialIndex !== undefined
        ? initialIndex
        : selectedIndex >= 0
          ? selectedIndex
          : 0;
    setActiveIndex(nextIdx);
    setOpen(true);
  }

  function closeMenu(refocusTrigger = false) {
    setOpen(false);
    if (refocusTrigger) {
      triggerRef.current?.focus();
    }
  }

  function selectAt(index: number) {
    const opt = options[index];
    if (!opt) {
      return;
    }
    onChange(opt.value);
    closeMenu(true);
  }

  function handleTriggerKeyDown(event: KeyboardEvent<HTMLButtonElement>) {
    if (disabled) {
      return;
    }
    switch (event.key) {
      case "ArrowDown": {
        event.preventDefault();
        if (!open) {
          openMenu(selectedIndex >= 0 ? selectedIndex : 0);
        } else {
          setActiveIndex((prev) =>
            prev < options.length - 1 ? prev + 1 : 0,
          );
        }
        break;
      }
      case "ArrowUp": {
        event.preventDefault();
        if (!open) {
          openMenu(selectedIndex >= 0 ? selectedIndex : options.length - 1);
        } else {
          setActiveIndex((prev) =>
            prev > 0 ? prev - 1 : options.length - 1,
          );
        }
        break;
      }
      case "Home": {
        if (open) {
          event.preventDefault();
          setActiveIndex(0);
        }
        break;
      }
      case "End": {
        if (open) {
          event.preventDefault();
          setActiveIndex(options.length - 1);
        }
        break;
      }
      case "Enter":
      case " ": {
        event.preventDefault();
        if (!open) {
          openMenu();
        } else if (activeIndex >= 0) {
          selectAt(activeIndex);
        }
        break;
      }
      case "Escape": {
        if (open) {
          event.preventDefault();
          closeMenu(true);
        }
        break;
      }
      case "Tab": {
        if (open) {
          setOpen(false);
        }
        break;
      }
    }
  }

  const triggerClass = [
    "custom-select-trigger",
    open ? "custom-select-trigger--open" : "",
    hasWarning ? "input--check" : "",
    hasError ? "select--error" : "",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <div ref={rootRef} className="custom-select">
      {name ? <input type="hidden" name={name} value={value} /> : null}
      <button
        ref={triggerRef}
        id={id}
        type="button"
        role="combobox"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listboxId}
        aria-activedescendant={
          open && activeIndex >= 0
            ? `${listboxId}-opt-${String(activeIndex)}`
            : undefined
        }
        className={triggerClass}
        disabled={disabled}
        onClick={() => {
          if (open) {
            closeMenu(false);
          } else {
            openMenu();
          }
        }}
        onKeyDown={handleTriggerKeyDown}
      >
        <span
          className={
            selectedOption
              ? "custom-select-value"
              : "custom-select-value custom-select-placeholder"
          }
        >
          <span className="custom-select-value-label">
            {selectedOption ? selectedOption.label : placeholder}
          </span>
          {selectedOption?.badge ? (
            <span className="custom-select-value-badge font-mono">
              {selectedOption.badge}
            </span>
          ) : null}
        </span>

        <span
          className={
            open
              ? "custom-select-chevron custom-select-chevron--open"
              : "custom-select-chevron"
          }
          aria-hidden="true"
        >
          <svg
            width="16"
            height="16"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.6"
            strokeLinecap="square"
            strokeLinejoin="miter"
          >
            <polyline points="6 9 12 15 18 9" />
          </svg>
        </span>
      </button>

      {open ? (
        <div
          id={listboxId}
          role="listbox"
          className={
            openUpward
              ? "custom-select-menu custom-select-menu--up"
              : "custom-select-menu"
          }
        >
          {options.map((option, idx) => {
            const isSelected = option.value === value;
            const isActive = idx === activeIndex;
            const optClass = [
              "custom-select-option",
              isSelected ? "custom-select-option--selected" : "",
              isActive ? "custom-select-option--active" : "",
            ]
              .filter(Boolean)
              .join(" ");

            return (
              <button
                key={option.value}
                ref={(el) => {
                  optionRefs.current[idx] = el;
                }}
                id={`${listboxId}-opt-${String(idx)}`}
                type="button"
                role="option"
                aria-selected={isSelected}
                tabIndex={-1}
                className={optClass}
                onMouseEnter={() => setActiveIndex(idx)}
                onClick={() => selectAt(idx)}
              >
                <span className="custom-select-option-text">
                  <span className="custom-select-option-label">
                    {option.label}
                  </span>
                  {option.hint ? (
                    <span className="custom-select-option-hint">
                      {option.hint}
                    </span>
                  ) : null}
                </span>

                <span className="custom-select-option-right">
                  {option.badge ? (
                    <span className="custom-select-option-badge font-mono">
                      {option.badge}
                    </span>
                  ) : null}
                  {isSelected ? (
                    <span
                      className="custom-select-check"
                      aria-hidden="true"
                    >
                      ✓
                    </span>
                  ) : null}
                </span>
              </button>
            );
          })}
        </div>
      ) : null}
    </div>
  );
}
