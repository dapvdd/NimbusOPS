import React from "react";

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "danger" | "ghost";
  size?: "sm" | "md";
  loading?: boolean;
  disabledReason?: string;
  icon?: React.ReactNode;
}

const VARIANTS = {
  primary: "bg-sky-600 text-white font-semibold hover:bg-sky-700 border border-sky-600 focus-visible:outline-sky-500",
  secondary: "nimbus-quiet-button bg-surface-1 text-ink-100 hover:bg-sky-50 border border-border-strong",
  danger: "bg-signal-bad text-white font-semibold hover:bg-red-500 border border-signal-bad",
  ghost: "bg-transparent text-ink-200 hover:text-ink-100 hover:bg-sky-50 border border-transparent",
};

// U9b: a disabled button must still read as a button. 0.5 opacity faded the
// label and border with it; 0.75 keeps them legible while staying visibly
// inactive (cursor + no hover).
const DISABLED_BASE = "disabled:opacity-75 disabled:cursor-not-allowed";
const DISABLED_SECONDARY = `${DISABLED_BASE} disabled:bg-surface-2 disabled:text-ink-500 disabled:border-border-strong`;

const SIZES = {
  sm: "px-2.5 py-1 text-xs min-h-[32px]",
  md: "px-4 py-2 text-sm min-h-[40px]",
};

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  {
    children,
    variant = "primary",
    size = "md",
    loading = false,
    disabled = false,
    disabledReason,
    className = "",
    icon,
    ...props
  },
  ref
) {
  const isDisabled = disabled || loading;

  const buttonElement = (
    <button
      ref={ref}
      disabled={isDisabled}
      aria-busy={loading ? "true" : undefined}
      title={disabledReason || props.title}
      className={`inline-flex items-center justify-center gap-2 rounded-xl transition-colors focus-visible:outline-2 focus-visible:outline-sky-400 ${variant === "secondary" ? DISABLED_SECONDARY : DISABLED_BASE} ${VARIANTS[variant]} ${SIZES[size]} ${className}`}
      {...props}
    >
      {loading ? (
        <>
          <span className="inline-block h-4 w-4 animate-spin rounded-full border-2 border-current border-t-transparent" />
          <span>{children}</span>
        </>
      ) : (
        <>
          {icon && <span className="inline-flex shrink-0">{icon}</span>}
          {children}
        </>
      )}
    </button>
  );

  if (disabledReason && disabled) {
    return (
      <div className="inline-flex flex-col items-start gap-1">
        {buttonElement}
        <span className="text-xs text-ink-400" role="note">
          {disabledReason}
        </span>
      </div>
    );
  }

  return buttonElement;
});
