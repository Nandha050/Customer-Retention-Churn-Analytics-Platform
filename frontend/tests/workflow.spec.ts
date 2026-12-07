import {expect,test} from '@playwright/test';
import type {Page} from '@playwright/test';

async function connect(page:Page){
  await page.goto('/#/settings');
  await page.getByLabel('Operator token').fill('browser-test-operator');
  await page.getByLabel('Approver token').fill('browser-test-approver');
  await page.getByRole('button',{name:'Save access'}).click();
  await expect(page.getByText('Access saved for this browser tab.')).toBeVisible();
}
test('CSV through approved action and recorded outcome',async({page},testInfo)=>{
  const errors:string[]=[];
  page.on('pageerror',error=>errors.push(error.message));
  await connect(page);
  await page.getByRole('link',{name:'Data imports'}).click();
  const input=page.getByLabel('Customer data file');
  await input.setInputFiles({name:'bad.txt',mimeType:'text/plain',buffer:Buffer.from('bad')});
  await expect(page.getByRole('alert')).toContainText('Choose a CSV or XLSX file.');
  await input.setInputFiles('../examples/customers.csv');
  await page.getByRole('button',{name:'Validate file'}).click();
  await expect(page.getByText('4 rows · 3 valid · 1 invalid')).toBeVisible();
  await expect(page.getByText(/Unknown category in Contract/)).toBeVisible();
  await page.getByRole('button',{name:'Run predictions'}).click();
  await expect(page.getByText('3 scored · 1 invalid')).toBeVisible({timeout:25_000});
  await page.getByRole('link',{name:'View customers'}).click();
  await page.getByLabel('Prediction filter').selectOption('churn');
  const row=page.getByRole('row').filter({hasText:'CUST-001'});
  await expect(row).toContainText('79.13%');
  await page.screenshot({path:testInfo.outputPath('portfolio.png')});
  await row.getByRole('link',{name:'View CUST-001'}).click();
  await page.getByRole('button',{name:'Investigate customer'}).click();
  await expect(page.getByText('Insufficient evidence',{exact:true})).toBeVisible({timeout:20_000});
  await expect(page.getByRole('heading',{name:'Model risk contributors'})).toBeVisible();
  const customerUrl=page.url().split('?')[0];
  await page.getByRole('link',{name:'Data imports'}).click();
  const timestamp=new Date(Date.now()-60_000).toISOString();
  await page.getByLabel('Evidence file',{exact:true}).setInputFiles({name:'support.csv',mimeType:'text/csv',buffer:Buffer.from(
    'customerID,source,source_id,occurred_at,category,description\nCUST-001,support,BROWSER-TICKET,'+timestamp+',unresolved_ticket,A support request is still open.\n'
  )});
  await page.getByRole('button',{name:'Upload evidence'}).click();
  await expect(page.getByText('1 evidence records available · 0 row errors')).toBeVisible();
  await page.goto(customerUrl);
  await page.getByRole('button',{name:'Investigate customer'}).click();
  await expect(page.getByText('Supported hypothesis',{exact:true})).toBeVisible({timeout:20_000});
  await expect(page.getByText('A support request is still open.')).toBeVisible();
  await page.reload();
  await expect(page.getByText('A support request is still open.')).toBeVisible();
  await page.screenshot({path:testInfo.outputPath('customer-investigation.png')});
  await page.getByRole('button',{name:'Generate retention plan'}).click();
  await page.getByRole('link',{name:'Review action'}).first().click();
  await page.getByRole('button',{name:'Approve',exact:true}).click();
  await page.getByRole('dialog').getByRole('button',{name:'Confirm'}).click();
  await page.getByRole('button',{name:'Execute action'}).click();
  await page.getByRole('dialog').getByRole('button',{name:'Confirm'}).click();
  await expect(page.getByText('Internal task created')).toBeVisible();
  await page.getByRole('button',{name:'Record outcome'}).click();
  await page.getByLabel('Observed churn').selectOption('false');
  await page.getByRole('dialog').getByRole('button',{name:'Confirm'}).click();
  await expect(page.getByText(/Stayed ·/)).toBeVisible();
  expect(errors).toEqual([]);
});
test('XLSX preview and column mapping',async({page})=>{
  await connect(page);
  await page.goto('/#/imports');
  await page.getByLabel('Customer data file').setInputFiles('../examples/customers.xlsx');
  await page.getByRole('button',{name:'Validate file'}).click();
  await expect(page.getByText('4 rows · 3 valid · 1 invalid')).toBeVisible();
  await page.getByText('Review column mapping').click();
  await expect(page.getByLabel('Contract',{exact:true})).toHaveValue('Contract');
  await page.getByRole('button',{name:'Apply mapping'}).click();
  await expect(page.getByText('4 rows · 3 valid · 1 invalid')).toBeVisible();
});
test('responsive shell, keyboard navigation and private access',async({page})=>{
  for(const width of [360,390,768,1024,1280,1440]){
    await page.setViewportSize({width,height:850});
    await page.goto('/');
    await expect(page.getByRole('heading',{name:'Customer portfolio'})).toBeVisible();
    const fits=await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth);
    expect(fits).toBeTruthy();
  }
  await page.setViewportSize({width:390,height:850});
  await page.keyboard.press('Tab');
  await expect(page.getByRole('link',{name:'Skip to content'})).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('main')).toBeFocused();
  await page.getByRole('button',{name:'Open menu'}).click();
  await page.getByRole('link',{name:'Settings',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Settings',exact:true})).toBeVisible();
  await page.getByLabel('Operator token').fill('invalid-token');
  await page.getByRole('button',{name:'Save access'}).click();
  await expect(page.getByRole('alert')).toContainText('Enter a valid access token');
});
