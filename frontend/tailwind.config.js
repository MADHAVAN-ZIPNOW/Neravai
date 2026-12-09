/**
 * Microsoft Fluent design for the whole app. The usual Tailwind colour NAMES stay (so every page keeps working), but
 * each name now holds the matching Fluent 2 ramp: slate/gray = Fluent neutrals, blue/sky = brand blue (#0f6cbd at 700),
 * green/emerald/lime = success, red/rose = danger, amber/yellow = warning, plus Fluent's purple, orange, teal, indigo and
 * magenta. To change the app's look, change these ramps, not the pages.
 */
const ramp = (r) => ({ 50: r[0], 100: r[1], 200: r[2], 300: r[3], 400: r[4], 500: r[5], 600: r[6], 700: r[7], 800: r[8], 900: r[9], 950: r[10] });

const neutral = ramp(['#faf9f8', '#f3f2f1', '#edebe9', '#e1dfdd', '#c8c6c4', '#a19f9d', '#605e5c', '#484644', '#323130', '#201f1e', '#11100f']);
const brand = ramp(['#ebf3fc', '#cfe4fa', '#b4d6fa', '#96c6fa', '#62abf5', '#2886de', '#1279d6', '#0f6cbd', '#115ea3', '#0f548c', '#0c3b5e']);
const success = ramp(['#f1faf1', '#dff6dd', '#c4e9c4', '#9fd89f', '#54b054', '#13a10e', '#11910d', '#107c10', '#0e700e', '#0b5a08', '#052505']);
const danger = ramp(['#fdf3f4', '#fde7e9', '#f6d1d5', '#eeacb2', '#e37d80', '#d13438', '#c50f1f', '#b10e1c', '#a4262c', '#750b1c', '#3b0509']);
const warning = ramp(['#fffcf0', '#fff4ce', '#fde8a3', '#fcd770', '#f7c948', '#eaa300', '#c98b00', '#a86e00', '#835b00', '#6b4a00', '#3d2a00']);
const purple = ramp(['#f9f6fc', '#efe9f7', '#dccff0', '#c6b1de', '#9b7bc4', '#7a4fb0', '#6b3fa0', '#5c2e91', '#4b2577', '#3a1c5c', '#1e0e30']);
const orange = ramp(['#fff9f5', '#fdefe7', '#fdcfb4', '#f9ac85', '#f38d58', '#e9762e', '#da6420', '#ca5010', '#a83f0d', '#7f300a', '#3f1805']);
const teal = ramp(['#f0fafa', '#dbf2f2', '#c8e8e9', '#9bd5d7', '#5ab4b7', '#239196', '#038387', '#037377', '#026d70', '#025558', '#012a2c']);
const indigo = ramp(['#f2f2fb', '#e1e1f7', '#c9cbf1', '#a7a9e6', '#8486d6', '#6466c4', '#5759bb', '#4f52b2', '#3d3f8a', '#2e306a', '#171835']);
const magenta = ramp(['#faf0fb', '#f5e1f7', '#f1d0f4', '#e3a8e8', '#cd6ed6', '#b33fbf', '#a01ba6', '#881798', '#6d1279', '#530e5c', '#29072e']);

/** @type {import('tailwindcss').Config} */
export default {
  darkMode: 'class',
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Segoe UI Variable Text"', '"Segoe UI"', '-apple-system', 'BlinkMacSystemFont', 'Roboto', '"Helvetica Neue"', 'sans-serif'],
      },
      colors: {
        slate: neutral, gray: neutral, zinc: neutral, stone: neutral, neutral,
        blue: brand, sky: brand,
        green: success, emerald: success, lime: success,
        red: danger, rose: danger,
        amber: warning, yellow: warning,
        violet: purple, purple,
        orange,
        cyan: teal, teal,
        indigo,
        fuchsia: magenta, pink: magenta,
      },
      boxShadow: {
        sm: '0 1px 2px rgba(0,0,0,0.12), 0 0 2px rgba(0,0,0,0.10)',
        DEFAULT: '0 2px 4px rgba(0,0,0,0.12), 0 0 2px rgba(0,0,0,0.10)',
        md: '0 4px 8px rgba(0,0,0,0.12), 0 0 2px rgba(0,0,0,0.10)',
        lg: '0 8px 16px rgba(0,0,0,0.14), 0 0 2px rgba(0,0,0,0.12)',
        xl: '0 14px 28px rgba(0,0,0,0.20), 0 0 8px rgba(0,0,0,0.12)',
      },
    },
  },
  plugins: [],
};
