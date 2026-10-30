import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    // Docker bind mounts on Windows do not emit file events.
    watch: { usePolling: true },
  },
});
