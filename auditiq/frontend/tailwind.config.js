/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        brand: {
          50: "#eef4ff",
          100: "#d9e6ff",
          500: "#3a5fcc",
          600: "#2d4cab",
          700: "#243d8a",
          900: "#162456",
        },
      },
    },
  },
  plugins: [],
};
