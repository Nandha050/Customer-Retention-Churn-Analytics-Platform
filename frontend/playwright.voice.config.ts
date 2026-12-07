import {defineConfig} from '@playwright/test';
import {resolve} from 'node:path';

const wav=resolve('../.voice/test-microphone.wav');
const backend=process.env.VOICE_BACKEND_URL||'http://127.0.0.1:8001';
export default defineConfig({
  testDir:'./voice-tests',timeout:120_000,workers:1,
  use:{
    baseURL:'http://127.0.0.1:5178',channel:process.env.PLAYWRIGHT_CHANNEL||'msedge',
    permissions:['microphone'],
    launchOptions:{args:['--use-fake-ui-for-media-stream','--use-fake-device-for-media-stream',
      '--use-file-for-fake-audio-capture='+wav+'%noloop']},
  },
  webServer:{
    command:'npm run dev -- --port 5178',url:'http://127.0.0.1:5178',
    env:{VOICE_BACKEND_URL:backend,BACKEND_URL:process.env.VOICE_TEST_WORKFLOW==='1'?backend:'http://127.0.0.1:8000'},timeout:30_000,
  },
});
