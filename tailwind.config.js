/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./templates/**/*.html",
    "./static/src/**/*.js",
    "./static/js/**/*.js",
  ],
  theme: {
    extend: {
      colors: {
        brand: {
          red: "#F33535",
          "red-dark": "#D42222",
          ice: "#D8E9F0",
          slate: "#33425B",
          "slate-dark": "#253145",
          charcoal: "#29252C",
          white: "#FFFFFF",
        },
      },
      fontFamily: {
        sans: ["Segoe UI", "system-ui", "-apple-system", "Roboto", "Arial", "sans-serif"],
      },
    },
  },
  plugins: [],
};
