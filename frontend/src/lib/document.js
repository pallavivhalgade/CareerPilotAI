// Browser-local file parsing: documents are not uploaded to the AI provider by OCR.
import pdfWorker from 'pdfjs-dist/build/pdf.worker.min.mjs?url';
import workerPath from 'tesseract.js/dist/worker.min.js?url';
import corePath from 'tesseract.js-core/tesseract-core-lstm.wasm.js?url';

const MAX_BYTES=5*1024*1024, MAX_PIXELS=16_000_000, MAX_PAGES=12;
export async function extractLocalDocument(file) {
  if(!file||!file.size||file.size>MAX_BYTES)throw new Error('Choose a non-empty document under 5 MB.');
  const ext=file.name.split('.').pop().toLowerCase(), pages=[], ocrPages=[];
  let worker, loadingDoc;
  const origin=window.location.origin;
  const deadline=Date.now()+120000;
  async function ocr(image) {
    if(Date.now()>deadline)throw new Error('OCR took too long. Try a shorter scan.');
    if(!worker){
      const {createWorker}=await import('tesseract.js');
      worker=await createWorker('eng',1,{workerPath:new URL(workerPath,origin).href,corePath:new URL(corePath,origin).href,langPath:new URL('/ocr/',origin).href,workerBlobURL:false});
    }
    const remaining=deadline-Date.now();
    if(remaining<=0)throw new Error('OCR took too long. Try a shorter scan.');
    let timer;
    try{
      const result=await Promise.race([worker.recognize(image),new Promise((_,reject)=>{timer=setTimeout(()=>reject(new Error('OCR took too long. Try a shorter scan.')),remaining);})]);
      return result.data.text||'';
    } finally { clearTimeout(timer); }
  }
  try {
    if(ext==='txt')pages.push(await file.text());
    else if(ext==='docx') {
      const mammoth=await import('mammoth');
      pages.push((await mammoth.extractRawText({arrayBuffer:await file.arrayBuffer()})).value);
    } else if(ext==='pdf') {
      const pdfjs=await import('pdfjs-dist');
      pdfjs.GlobalWorkerOptions.workerSrc=pdfWorker;
      loadingDoc=pdfjs.getDocument({data:new Uint8Array(await file.arrayBuffer()),isEvalSupported:false});
      const pdf=await loadingDoc.promise;
      if(pdf.numPages>MAX_PAGES)throw new Error('PDFs must have at most 12 pages.');
      for(let i=1;i<=pdf.numPages;i++){
        const page=await pdf.getPage(i);
        const content=await page.getTextContent();
        let text=content.items.map(item=>item.str||'').join(' ');
        if(text.replace(/\W/g,'').length<20){
          const first=page.getViewport({scale:1});
          const scale=Math.min(2.4,Math.sqrt(MAX_PIXELS/(first.width*first.height))*.98);
          const viewport=page.getViewport({scale});
          const canvas=document.createElement('canvas');
          canvas.width=Math.ceil(viewport.width);canvas.height=Math.ceil(viewport.height);
          if(canvas.width*canvas.height>MAX_PIXELS)throw new Error('Scanned page resolution is too large.');
          await page.render({canvas,canvasContext:canvas.getContext('2d'),viewport}).promise;
          text=await ocr(canvas);
          canvas.width=canvas.height=1;
          ocrPages.push(i);
        }
        pages.push(text);
        page.cleanup();
      }
    } else if(['png','jpg','jpeg','webp'].includes(ext)){
      const bitmap=await createImageBitmap(file);
      try{
        if(bitmap.width*bitmap.height>MAX_PIXELS)throw new Error('Image resolution is too large. Resize the scan.');
        const canvas=document.createElement('canvas');canvas.width=bitmap.width;canvas.height=bitmap.height;
        canvas.getContext('2d').drawImage(bitmap,0,0);
        pages.push(await ocr(canvas));ocrPages.push(1);canvas.width=canvas.height=1;
      }finally{bitmap.close();}
    } else throw new Error('Unsupported file. Choose PDF, DOCX, TXT, PNG, JPEG, or WebP.');
    const text=pages.join('\n').trim();
    if(!text)throw new Error('No readable text found. Try a clearer image.');
    if(text.length>50000)throw new Error('The extracted text is too long. Upload a shorter document.');
    return {text,method:ocrPages.length?'ocr':'text',ocr_pages:ocrPages};
  }finally{
    if(worker)await worker.terminate().catch(()=>{});
    if(loadingDoc)await loadingDoc.destroy().catch(()=>{});
  }
}
