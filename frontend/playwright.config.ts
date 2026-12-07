import {defineConfig} from '@playwright/test';

const apiPort=process.env.TEST_API_PORT||'58091';
const webPort=process.env.TEST_WEB_PORT||'5174';
const backend='http://127.0.0.1:'+apiPort;
const frontend='http://127.0.0.1:'+webPort;

export default defineConfig({
  testDir:'./tests', workers:1, timeout:60_000,
  use:{baseURL:frontend,channel:process.env.PLAYWRIGHT_CHANNEL||'msedge',screenshot:'only-on-failure'},
  webServer:[
    {command:'python tests/serve_backend.py',url:backend+'/ready',env:{TEST_API_PORT:apiPort},timeout:40_000},
    {command:'npm run dev -- --port '+webPort,url:frontend,env:{BACKEND_URL:backend},timeout:40_000},
  ],
});
