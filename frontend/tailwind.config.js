/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      fontFamily: {
        sans: [
          "Inter",
          "ui-sans-serif",
          "system-ui",
          "-apple-system",
          "Segoe UI",
          "Roboto",
          "sans-serif",
        ],
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "Consolas", "monospace"],
      },
      colors: {
        // NimbusOps "Sky & Cloud" light palette: sky surfaces, dark slate text.
        // ink = text/neutral ramp; light steps hold dark text values.
        ink: {
          950: "#FFFFFF",
          900: "#FFFFFF",
          850: "rgba(255, 255, 255, 0.92)",
          800: "#F1F5F9",
          700: "#E2E8F0",
          600: "#BAE6FD",
          500: "#64748B",
          400: "#475569",
          300: "#334155",
          200: "#1E293B",
          100: "#1E293B",
          50: "#0F172A",
        },
        surface: {
          0: "#0F172A",
          1: "#FFFFFF",
          2: "#FFFFFF",
          3: "#F8FAFC",
          muted: "#F1F5F9",
          elevated: "#FFFFFF",
          border: "#BAE6FD",
        },
        border: {
          subtle: "#E0F2FE",
          strong: "#BAE6FD",
        },
        signal: {
          ok: "#059669",
          warn: "#D97706",
          bad: "#DC2626",
          info: "#0284C7",
          revoked: "#7C3AED",
          pending: "#0284C7",
          good: "#059669",
        },
      },
      boxShadow: {
        cloud: "0 8px 24px rgba(14, 165, 233, 0.08)",
        "cloud-lg": "0 16px 40px rgba(14, 165, 233, 0.12)",
      },
    },
  },
  plugins: [],
};
