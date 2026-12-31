import { mkdir, copyFile } from 'node:fs/promises';
await mkdir(new URL('../public/ocr/',import.meta.url),{recursive:true});
await copyFile(new URL('../node_modules/@tesseract.js-data/eng/4.0.0_best_int/eng.traineddata.gz',import.meta.url),new URL('../public/ocr/eng.traineddata.gz',import.meta.url));
