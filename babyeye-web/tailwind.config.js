/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,jsx}",
  ],
  theme: {
    extend: {
      colors: {
        appBg: "#F5F7FA",
        cardBg: "#FFFFFF",
        cardBorder: "#E2E8F0",
        primary: "#2563EB",
        softBlue: "#1D4ED8",
        softPurple: "#7C3AED",
      },
      boxShadow: {
        card: "0 8px 28px rgba(15, 23, 42, 0.06)",
      },
    },
  },
  plugins: [],
}