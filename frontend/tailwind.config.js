/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: { sans: ["Inter", "system-ui", "sans-serif"], display: ["Fraunces", "Georgia", "serif"] },
      colors: {
        ink: { DEFAULT: "#1d2433", soft: "#5b6478", faint: "#8b93a5" },
        paper: "#f6f4ef",
        brand: { 50: "#eef6f3", 100: "#d5ebe3", 500: "#2f8f78", 600: "#237a65", 700: "#1c6250", 900: "#123d33" },
        amber: { 500: "#e8a33d" },
      },
    },
  },
  plugins: [],
};
