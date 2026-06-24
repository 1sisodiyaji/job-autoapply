/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        cream: { DEFAULT: "#F5F0E8", dark: "#EDE6DA" },
        crextio: {
          yellow: "#F9D462",
          dark: "#1A1A1A",
          muted: "#8A8A8A",
        },
      },
      borderRadius: {
        "4xl": "2rem",
        "5xl": "2.5rem",
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "sans-serif"],
      },
      boxShadow: {
        soft: "0 4px 24px rgba(26, 26, 26, 0.06)",
        card: "0 8px 32px rgba(26, 26, 26, 0.08)",
      },
    },
  },
  plugins: [],
};
