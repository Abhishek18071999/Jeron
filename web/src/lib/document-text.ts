// Extract text locally. Never render embedded links, scripts or attachments.
export async function documentText(bytes: ArrayBuffer, progress: (page: number, total: number) => void) {
  const pdf = await import("pdfjs-dist");
  pdf.GlobalWorkerOptions.workerSrc = "/jeron-pdf.worker.min.mjs";
  const task = pdf.getDocument({ data: new Uint8Array(bytes), useWorkerFetch:false, useWasm:false });
  const pages: string[] = [];
  let length = 0;
  try {
    const doc = await task.promise;
    if(doc.numPages > 600) throw Error("Page limit");
    for(let n=1; n<=doc.numPages; n++) {
      progress(n,doc.numPages);
      const page=await doc.getPage(n);
      const content=await page.getTextContent();
      const text=content.items.flatMap(item => "str" in item ? [item.str] : []).join(" ").replace(/\s+/g," ").trim();
      length+=text.length;
      if(length>5000000) throw Error("Text limit");
      pages.push(text);
      page.cleanup();
    }
    return pages.join("\n");
  } finally {
    await task.destroy();
  }
}
