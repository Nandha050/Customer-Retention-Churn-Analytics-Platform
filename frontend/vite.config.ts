import { defineConfig, loadEnv } from 'vite';

export default defineConfig(({mode}) => {
  const env = loadEnv(mode, '.', '');
  return { server: { port: 5173, strictPort: true, proxy: {
    '/api/v1/voice': {target: env.VOICE_BACKEND_URL || env.BACKEND_URL || 'http://127.0.0.1:8001', changeOrigin: true},
    '/api': {target: env.BACKEND_URL || 'http://127.0.0.1:8000', changeOrigin: true},
    '/ready': {target: env.BACKEND_URL || 'http://127.0.0.1:8000', changeOrigin: true},
  } } };
});
