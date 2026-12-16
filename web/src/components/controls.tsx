/** Streamlit-equivalent form controls. */

import { ReactNode, useEffect, useRef, useState } from "react";

/* ── Searchable selectbox (st.selectbox) ───────────────────────────────── */

export interface SelectOption {
  value: string;
  label?: string;
}

export function SelectBox({
  label,
  options,
  value,
  onChange,
  placeholder = "Type to search…",
  disabled = false,
}: {
  label?: string;
  options: (string | SelectOption)[];
  value: string | null;
  onChange: (value: string) => void;
  placeholder?: string;
  disabled?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const wrapRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const normalized: SelectOption[] = options.map((opt) =>
    typeof opt === "string" ? { value: opt } : opt,
  );
  const selected = normalized.find((o) => o.value === value) ?? null;

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    inputRef.current?.focus();
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const filtered = normalized.filter((o) =>
    (o.label ?? o.value).toLowerCase().includes(query.trim().toLowerCase()),
  );

  const displayLabel = (opt: SelectOption) => opt.label ?? opt.value;

  return (
    <div className="widget" ref={wrapRef}>
      {label && <label className="widget-label">{label}</label>}
      <div
        className={`select-control${open ? " focused" : ""}`}
        onClick={() => {
          if (disabled) return;
          setOpen((v) => !v);
          setQuery("");
        }}
      >
        <span className={selected ? "" : "placeholder"}>
          {selected ? displayLabel(selected) : placeholder}
        </span>
        <span className="chevron">▼</span>
      </div>
      {open && (
        <div className="select-panel">
          <input
            ref={inputRef}
            value={query}
            placeholder={placeholder}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && filtered.length > 0) {
                onChange(filtered[0].value);
                setOpen(false);
              }
            }}
          />
          <div className="select-options">
            {filtered.length === 0 && <div className="select-empty">No options match “{query}”</div>}
            {filtered.map((opt) => (
              <div
                key={opt.value}
                className={`select-option${opt.value === value ? " selected" : ""}`}
                onClick={() => {
                  onChange(opt.value);
                  setOpen(false);
                }}
              >
                {displayLabel(opt)}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

/* ── Radio (st.radio) ───────────────────────────────────────────────────── */

export function Radio({
  label,
  options,
  value,
  onChange,
  horizontal = false,
}: {
  label?: string;
  options: (string | number)[];
  value: string | number;
  onChange: (value: string) => void;
  horizontal?: boolean;
}) {
  return (
    <div className="widget">
      {label && <label className="widget-label">{label}</label>}
      <div className={`radio-group${horizontal ? " horizontal" : ""}`} role="radiogroup">
        {options.map((opt) => {
          const str = String(opt);
          return (
            <div
              key={str}
              className={`radio-option${String(value) === str ? " selected" : ""}`}
              role="radio"
              aria-checked={String(value) === str}
              onClick={() => onChange(str)}
            >
              <span className="radio-circle" />
              <span>{str}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

/* ── Checkbox (st.checkbox) ─────────────────────────────────────────────── */

export function Checkbox({
  label,
  checked,
  onChange,
}: {
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  return (
    <div className="widget">
      <div
        className={`checkbox-option${checked ? " checked" : ""}`}
        role="checkbox"
        aria-checked={checked}
        onClick={() => onChange(!checked)}
      >
        <span className="checkbox-box">{checked ? "✓" : ""}</span>
        <span>{label}</span>
      </div>
    </div>
  );
}

/* ── Text input (st.text_input) ─────────────────────────────────────────── */

export function TextInput({
  label,
  value,
  onChange,
  placeholder,
  disabled = false,
}: {
  label?: string;
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  disabled?: boolean;
}) {
  const [focused, setFocused] = useState(false);
  return (
    <div className="widget">
      {label && <label className="widget-label">{label}</label>}
      <input
        className={`control${focused ? " focused" : ""}`}
        value={value}
        placeholder={placeholder}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
      />
    </div>
  );
}

/* ── Text area (st.text_area) ───────────────────────────────────────────── */

export function TextArea({
  label,
  value,
  onChange,
}: {
  label?: string;
  value: string;
  onChange: (value: string) => void;
}) {
  const [focused, setFocused] = useState(false);
  return (
    <div className="widget">
      {label && <label className="widget-label">{label}</label>}
      <textarea
        className={`control${focused ? " focused" : ""}`}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
      />
    </div>
  );
}

/* ── Number input (st.number_input) ─────────────────────────────────────── */

export function NumberInput({
  label,
  value,
  onChange,
  min,
  max,
  step = 1,
  disabled = false,
}: {
  label?: string;
  value: number;
  onChange: (value: number) => void;
  min?: number;
  max?: number;
  step?: number;
  disabled?: boolean;
}) {
  const [focused, setFocused] = useState(false);
  const clamp = (n: number) => {
    let v = n;
    if (min !== undefined) v = Math.max(min, v);
    if (max !== undefined) v = Math.min(max, v);
    return v;
  };
  const nudge = (dir: 1 | -1) => onChange(clamp(value + dir * step));
  return (
    <div className="widget">
      {label && <label className="widget-label">{label}</label>}
      <div className={`number-wrap${focused ? " focused" : ""}`}>
        <input
          type="number"
          value={Number.isFinite(value) ? value : ""}
          disabled={disabled}
          min={min}
          max={max}
          step={step}
          onChange={(e) => {
            const parsed = parseFloat(e.target.value);
            if (!Number.isNaN(parsed)) onChange(clamp(parsed));
          }}
          onFocus={() => setFocused(true)}
          onBlur={() => setFocused(false)}
        />
        <div className="step-btns">
          <button type="button" className="step-btn" disabled={disabled} onClick={() => nudge(1)}>
            ▲
          </button>
          <button type="button" className="step-btn" disabled={disabled} onClick={() => nudge(-1)}>
            ▼
          </button>
        </div>
      </div>
    </div>
  );
}

/* ── Slider (st.slider) ─────────────────────────────────────────────────── */

export function Slider({
  label,
  value,
  onChange,
  min,
  max,
  step = 1,
  format,
}: {
  label?: string;
  value: number;
  onChange: (value: number) => void;
  min: number;
  max: number;
  step?: number;
  format?: (value: number) => string;
}) {
  const pct = ((value - min) / (max - min)) * 100;
  const display = format ? format(value) : String(value);
  return (
    <div className="widget">
      {label !== undefined && <label className="widget-label">{label}</label>}
      <div className="slider-wrap">
        <div className="slider-value-row">
          <span className="slider-value" style={{ left: `${pct}%` }}>
            {display}
          </span>
        </div>
        <div
          className="slider-track"
          style={{
            background: `linear-gradient(to right, rgba(151,166,195,0.25) 0%, var(--primary) ${pct}%, var(--primary) ${pct}%, rgba(151,166,195,0.25) ${pct}%)`,
          }}
        >
          <input
            type="range"
            min={min}
            max={max}
            step={step}
            value={value}
            onChange={(e) => onChange(parseFloat(e.target.value))}
          />
          <div className="slider-thumb" style={{ left: `${pct}%` }} />
        </div>
        <div className="slider-bounds">
          <span>{format ? format(min) : min}</span>
          <span>{format ? format(max) : max}</span>
        </div>
      </div>
    </div>
  );
}

/* ── Multiselect (st.multiselect) ───────────────────────────────────────── */

export function MultiSelect({
  label,
  options,
  value,
  onChange,
}: {
  label?: string;
  options: string[];
  value: string[];
  onChange: (value: string[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const wrapRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open]);

  const toggle = (opt: string) => {
    onChange(value.includes(opt) ? value.filter((v) => v !== opt) : [...value, opt]);
  };

  return (
    <div className="widget" ref={wrapRef} style={{ position: "relative" }}>
      {label && <label className="widget-label">{label}</label>}
      <div
        className={`multiselect-control${open ? " focused" : ""}`}
        onClick={() => setOpen((v) => !v)}
      >
        {value.length === 0 && <span className="ms-placeholder">Choose…</span>}
        {value.map((v) => (
          <span className="ms-tag" key={v}>
            {v}
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                toggle(v);
              }}
            >
              ✕
            </button>
          </span>
        ))}
      </div>
      {open && (
        <div className="select-panel">
          <div className="select-options">
            {options.map((opt) => (
              <div className="ms-option" key={opt} onClick={() => toggle(opt)}>
                <span className={`checkbox-box${value.includes(opt) ? " checked" : ""}`}
                  style={value.includes(opt) ? { background: "var(--primary)", borderColor: "var(--primary)" } : undefined}
                >
                  {value.includes(opt) ? "✓" : ""}
                </span>
                <span>{opt}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

/* ── Button (st.button / st.form_submit_button) ─────────────────────────── */

export function Button({
  children,
  onClick,
  disabled = false,
  primary = false,
  type = "button",
}: {
  children: ReactNode;
  onClick?: () => void;
  disabled?: boolean;
  primary?: boolean;
  type?: "button" | "submit";
}) {
  return (
    <button type={type} className={`st-button${primary ? " primary" : ""}`} disabled={disabled} onClick={onClick}>
      {children}
    </button>
  );
}