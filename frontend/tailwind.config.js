/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        profit: "#22c55e",
        loss: "#ef4444",
        surface: "#1e1e2e",
        "surface-alt": "#252536",
        border: "#313145",
      },
    },
  },
  plugins: [],
};
