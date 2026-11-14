import react from '@vitejs/plugin-react';
import { defineConfig, type ProxyOptions } from 'vite';

const apiProxy: Record<string, ProxyOptions> = {
  '/api': {
    target: process.env.API_PROXY_TARGET ?? 'http://api:8000',
    changeOrigin: true,
    // The Server-Sent Events stream (/api/events) is long-lived: never time it out.
    timeout: 0,
    proxyTimeout: 0,
    configure: (proxy) => {
      proxy.on('proxyRes', (proxyRes) => {
        if (String(proxyRes.headers['content-type'] ?? '').includes('text/event-stream')) {
          // Stop any intermediary (including the tunnel) from buffering or caching the stream.
          proxyRes.headers['cache-control'] = 'no-cache, no-transform';
          proxyRes.headers['x-accel-buffering'] = 'no';
        }
      });
    },
  },
};

// Served from one public URL (e.g. a Cloudflare quick tunnel), so any Host header is accepted
// and /api is proxied to the backend; the browser only ever talks to this origin.
const hosting = { host: '0.0.0.0', port: 5173, allowedHosts: true as const, proxy: apiProxy };

export default defineConfig({
  plugins: [react()],
  server: {
    ...hosting,
    // Docker bind mounts on Windows do not emit file events.
    watch: { usePolling: true },
  },
  preview: hosting,
});
