import { test, expect } from '@playwright/test';

test('hosted browser extracts a real scanned resume without posting the document', async ({page}) => {
  test.setTimeout(120000);
  const apiCalls=[];
  await page.route('**/api/**', async route=>{
    const path=new URL(route.request().url()).pathname;
    apiCalls.push(path);
    const response=path.endsWith('/health')?{status:'ok',capabilities:{auth:true,ai:false,document_mode:'browser',provider:'groq'}}:{analyses:0,avg_ats:0,interviews:0,avg_interview:0,recent_events:[]};
    await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(response)});
  });
  await page.addInitScript(()=>{localStorage.setItem('cp_token','fixture-token');localStorage.setItem('cp_email','test@example.com')});
  await page.goto('/#/workspace/analysis');
  await expect(page.locator('.connection-note')).toContainText('Account service only');
  const png=await page.evaluate(()=>{
    const canvas=document.createElement('canvas');canvas.width=1000;canvas.height=300;
    const ctx=canvas.getContext('2d');ctx.fillStyle='white';ctx.fillRect(0,0,1000,300);ctx.fillStyle='black';ctx.font='48px Arial';ctx.fillText('Python developer SQL',45,90);
    return canvas.toDataURL('image/png').split(',')[1];
  });
  await page.getByLabel('Upload resume',{exact:true}).setInputFiles({name:'resume.png',mimeType:'image/png',buffer:Buffer.from(png,'base64')});
  await expect(page.locator('#resume')).toHaveValue(/Python developer SQL/i,{timeout:90000});
  expect(apiCalls.filter(p=>p.endsWith('/resume/extract'))).toEqual([]);
});
