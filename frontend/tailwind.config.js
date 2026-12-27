/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        brand: {
          primary: '#2563EB',
          navy: '#102A56',
          secondary: '#60A5FA',
          bg: '#F5F8FF',
          card: '#FFFFFF',
          border: '#E5EAF3',
          text: '#14213D',
          muted: '#64748B',
          success: '#16A34A',
          warning: '#D97706',
          critical: '#DC2626',
        },
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'sans-serif'],
        display: ['"Plus Jakarta Sans"', 'Inter', 'system-ui', 'sans-serif'],
      },
      boxShadow: {
        card: '0 1px 3px rgba(16, 42, 86, 0.04), 0 1px 2px rgba(16, 42, 86, 0.03)',
        elevated: '0 8px 24px -4px rgba(16, 42, 86, 0.08)',
      },
    },
  },
  plugins: [],
};
