import {expect,test} from '@playwright/test';
import {createReadStream} from 'node:fs';

test('two English microphone turns with real models and browser audio',async({page,request})=>{
  const token=process.env.VOICE_TEST_TOKEN;
  if(!token)throw new Error('Set VOICE_TEST_TOKEN to an operator token for the voice backend.');
  const workflow=process.env.VOICE_TEST_WORKFLOW==='1';
  let customerId='';
  if(workflow){
    const headers={Authorization:'Bearer '+token};
    const upload=await request.post('/api/v1/datasets/upload',{headers,multipart:{file:createReadStream('../examples/customers.csv')}});
    expect(upload.status()).toBe(201);
    const dataset=await upload.json();
    const score=await request.post('/api/v1/datasets/'+dataset.id+'/score',{headers:{...headers,'Idempotency-Key':crypto.randomUUID()}});
    expect(score.status()).toBe(202);
    const job=await score.json();
    await expect.poll(async()=>((await (await request.get('/api/v1/jobs/'+job.id,{headers})).json()).status)).toBe('partial_completed');
    const customers=await (await request.get('/api/v1/customers',{headers})).json();
    customerId=customers.find((customer:{external_id:string})=>customer.external_id==='CUST-001').customer_id;
  }
  await page.goto('/#/settings');
  await page.getByLabel('Operator token').fill(token);
  await page.getByRole('button',{name:'Save access'}).click();
  if(workflow){await page.goto('/#/customers/'+customerId);await page.getByRole('link',{name:'Start voice conversation'}).click();}
  else await page.getByRole('link',{name:'Voice conversation'}).click();
  await page.getByRole('button',{name:'Start conversation'}).click();
  const output=page.locator('audio[data-assistant-audio]');
  await expect(output).toHaveCount(1,{timeout:25_000});
  await output.evaluate(element=>{
    const audio=element as HTMLAudioElement;
    const context=new AudioContext();
    const source=context.createMediaStreamSource(audio.srcObject as MediaStream);
    const analyser=context.createAnalyser();
    source.connect(analyser);
    const samples=new Float32Array(analyser.fftSize);
    let audibleFrames=0;
    const timer=window.setInterval(()=>{
      analyser.getFloatTimeDomainData(samples);
      if(samples.some(sample=>Math.abs(sample)>0.004))audibleFrames++;
      audio.dataset.audibleFrames=String(audibleFrames);
      if(!audio.isConnected){window.clearInterval(timer);void context.close();}
    },50);
    void context.resume();
  });
  const user=page.locator('[data-role=user]');
  const assistant=page.locator('[data-role=assistant]');
  await expect(user.nth(0)).toContainText(/favorite color is blue/i,{timeout:35_000});
  await expect(assistant.nth(0)).toBeVisible({timeout:35_000});
  await expect.poll(async()=>Number(await output.getAttribute('data-audible-frames')),{timeout:20_000}).toBeGreaterThan(5);
  await expect(user.nth(1)).toContainText(/what is my favorite color/i,{timeout:35_000});
  const firstTurnFrames=Number(await output.getAttribute('data-audible-frames'));
  await expect(assistant.nth(1)).toContainText(/blue/i,{timeout:35_000});
  await expect.poll(async()=>Number(await output.getAttribute('data-audible-frames')),{timeout:20_000}).toBeGreaterThan(firstTurnFrames+5);
  await expect.poll(()=>output.evaluate(element=>(element as HTMLAudioElement).paused)).toBe(false);
  await page.getByRole('button',{name:'End conversation'}).click();
  await expect(output).toHaveCount(0);
  if(workflow){
    await page.getByRole('button',{name:'Extract feedback'}).click();
    const quote=page.locator('label.proposal').filter({hasText:/too expensive/i});
    await expect(quote).toBeVisible({timeout:35_000});
    await quote.getByRole('checkbox').check();
    await page.getByRole('button',{name:'Save selected feedback'}).click();
    await expect(page.getByText('Feedback saved as customer evidence.')).toBeVisible();
    await page.getByRole('link',{name:'Open customer investigation'}).click();
    await page.getByRole('button',{name:'Investigate customer'}).click();
    await expect(page.getByText('Supported hypothesis',{exact:true})).toBeVisible({timeout:20_000});
    await page.getByRole('button',{name:'Generate retention plan'}).click();
    await expect(page.getByText('Plan review',{exact:true})).toBeVisible();
  }
});
