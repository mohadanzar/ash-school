/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: { sans: ["Inter", "system-ui", "sans-serif"], display: ["Fraunces", "Georgia", "serif"] },
      colors: {
        ink: { DEFAULT: "#1d2433", soft: "#5b6478", faint: "#8b93a5" },
        paper: "#f6f4ef",
        brand: {
          50: "rgb(var(--brand-50) / <alpha-value>)",
          100: "rgb(var(--brand-100) / <alpha-value>)",
          500: "rgb(var(--brand-500) / <alpha-value>)",
          600: "rgb(var(--brand-600) / <alpha-value>)",
          700: "rgb(var(--brand-700) / <alpha-value>)",
          900: "rgb(var(--brand-900) / <alpha-value>)",
        },
        accent: { 500: "rgb(var(--accent-500) / <alpha-value>)" },
        amber: { 500: "#e8a33d" },
      },
    },
  },
  plugins: [],
};
