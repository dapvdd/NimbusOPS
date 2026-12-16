import React from "react";

export interface FieldProps {
  id: string;
  label: string;
  required?: boolean;
  error?: string;
  hint?: string;
  children?: React.ReactNode;
}

export function Field({
  id,
  label,
  required = false,
  error,
  hint,
  children,
}: FieldProps) {
  const hintId = hint ? `${id}-hint` : undefined;
  const errorId = error ? `${id}-error` : undefined;
  const describedBy = [errorId, hintId].filter(Boolean).join(" ") || undefined;

  // Wire hint/error to the control so screen readers announce them with
  // the field, merging any aria-describedby the caller already set.
  let control: React.ReactNode;
  if (React.isValidElement(children)) {
    const childProps = children.props as { "aria-describedby"?: string; "aria-invalid"?: boolean };
    const merged = [childProps["aria-describedby"], describedBy].filter(Boolean).join(" ") || undefined;
    control = React.cloneElement(children as React.ReactElement, {
      "aria-describedby": merged,
      "aria-invalid": error ? true : childProps["aria-invalid"],
    });
  } else if (children) {
    control = children;
  } else {
    control = (
      <input
        id={id}
        required={required}
        aria-describedby={describedBy}
        aria-invalid={error ? true : undefined}
        className="nimbus-control block w-full rounded-lg border border-border-strong bg-surface-1 p-2.5 text-sm text-ink-100 placeholder-ink-500 focus:border-signal-info focus:outline-none"
      />
    );
  }

  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="block text-sm font-medium text-ink-200">
        {label}
        {required && <span className="ml-1 text-red-700" aria-hidden="true">*</span>}
      </label>
      {control}
      {hint && (
        <p id={hintId} className="text-xs text-ink-400">
          {hint}
        </p>
      )}
      {error && (
        <p id={errorId} role="alert" className="text-xs text-red-700">
          {error}
        </p>
      )}
    </div>
  );
}
