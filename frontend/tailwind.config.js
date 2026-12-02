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
          950: "#EAF3FB",
          900: "#F5FAFE",
          850: "rgba(245, 250, 254, 0.94)",
          800: "#E2E8F0",
          700: "#CBD5E1",
          600: "#7DD3FC",
          500: "#334155",
          400: "#1E293B",
          300: "#0F172A",
          200: "#020617",
          100: "#020617",
          50: "#020617",
        },
        surface: {
          0: "#0F172A",
          1: "#F5FAFE",
          2: "#EAF3FB",
          3: "#E4EFF8",
          muted: "#DCEAF5",
          elevated: "#F5FAFE",
          border: "#7DD3FC",
        },
        border: {
          subtle: "#BAE6FD",
          strong: "#7DD3FC",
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
