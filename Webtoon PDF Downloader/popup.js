const statusEl = document.getElementById("status");
const listEl = document.getElementById("imageList");
const saveImagesBtn = document.getElementById("saveImages");
let foundImages = [];

function setStatus(text) {
  statusEl.textContent = text;
}

function safeName(text) {
  const cleaned = (text || "webtoon")
    .replace(/[<>:"/\\|?*]+/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 80);
  return cleaned || "webtoon";
}

async function activeTab() {
  const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tabs[0] || !tabs[0].id) throw new Error("Açık sekme bulunamadı.");
  return tabs[0];
}

async function downloadPdf(bytes, filename) {
  const blob = new Blob([bytes], { type: "application/pdf" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  await new Promise((resolve) => setTimeout(resolve, 400));
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}

function pageOptions() {
  return {
    minWidth: Number(document.getElementById("minWidth").value || 400),
    scrollLoad: document.getElementById("scrollLoad").checked,
  };
}

async function runInPage(tabId, func, args) {
  const frames = await chrome.scripting.executeScript({
    target: { tabId },
    args,
    func,
    world: "MAIN",
  });
  if (!frames || !frames[0]) throw new Error("Sayfa okunamadı.");
  return frames[0].result;
}

async function fetchImageBlob(src) {
  const attempts = [{ credentials: "omit" }, { credentials: "include" }];
  let lastError = null;
  for (const options of attempts) {
    try {
      const response = await fetch(src, options);
      if (response.ok) return await response.blob();
      lastError = new Error("Görsel indirilemedi.");
    } catch (error) {
      lastError = error;
    }
  }
  throw lastError || new Error("Görsel indirilemedi.");
}

async function makeThumb(src) {
  const blob = await fetchImageBlob(src);
  const bitmap = await createImageBitmap(blob);
  const canvas = document.createElement("canvas");
  const scale = Math.min(1, 84 / Math.max(bitmap.width, bitmap.height));
  canvas.width = Math.max(1, Math.round(bitmap.width * scale));
  canvas.height = Math.max(1, Math.round(bitmap.height * scale));
  canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  return canvas.toDataURL("image/jpeg", 0.72);
}

async function collectImages() {
  const tab = await activeTab();
  const options = pageOptions();
  setStatus("Görseller aranıyor...");
  const result = await runInPage(tab.id, collectPageImages, [options.minWidth, options.scrollLoad]);
  foundImages = result || [];
  listEl.innerHTML = "";
  for (let index = 0; index < foundImages.length; index++) {
    const item = foundImages[index];
    if (!item.thumb) {
      try {
        item.thumb = await makeThumb(item.src);
      } catch (error) {
        item.thumb = "";
      }
    }
    const row = document.createElement("label");
    row.className = "item";
    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = true;
    box.dataset.index = String(index);
    const thumb = document.createElement("img");
    thumb.alt = "";
    if (item.thumb) thumb.src = item.thumb;
    const label = document.createElement("span");
    label.textContent = `${index + 1}. ${item.width}x${item.height}`;
    row.append(box, thumb, label);
    listEl.appendChild(row);
    setStatus(`Önizleme hazırlanıyor ${index + 1}/${foundImages.length}`);
  }
  saveImagesBtn.disabled = foundImages.length === 0;
  setStatus(foundImages.length ? `${foundImages.length} görsel bulundu.` : "Uygun görsel bulunamadı.");
  return foundImages;
}

async function collectPageImages(minimum, shouldScroll) {
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const imageSrc = (img) =>
    img.currentSrc ||
    img.src ||
    img.getAttribute("data-src") ||
    img.getAttribute("data-original") ||
    img.getAttribute("data-lazy-src") ||
    "";
  if (shouldScroll) {
    const step = Math.max(400, Math.floor(window.innerHeight * 0.8));
    for (let y = 0; y < document.body.scrollHeight; y += step) {
      window.scrollTo(0, y);
      await sleep(160);
    }
    window.scrollTo(0, 0);
    await sleep(200);
  }
  const seen = new Set();
  const items = [];
  for (const img of document.images) {
    let src = imageSrc(img);
    if (!src || seen.has(src)) continue;
    if ((!img.complete || !(img.naturalWidth || img.width)) && (img.dataset.src || img.getAttribute("data-src"))) {
      img.src = img.dataset.src || img.getAttribute("data-src");
      src = imageSrc(img);
    }
    if (!img.complete) {
      await new Promise((resolve) => {
        img.addEventListener("load", resolve, { once: true });
        img.addEventListener("error", resolve, { once: true });
        setTimeout(resolve, 1500);
      });
    }
    const width = img.naturalWidth || img.width;
    const height = img.naturalHeight || img.height;
    if (width < minimum || height < 200) continue;
    seen.add(src);
    let thumb = "";
    try {
      let blob = null;
      for (const credentials of ["omit", "include"]) {
        try {
          const response = await fetch(src, { credentials });
          if (response.ok) {
            blob = await response.blob();
            break;
          }
        } catch (error) {
          blob = null;
        }
      }
      if (blob) {
        const bitmap = await createImageBitmap(blob);
        const canvas = document.createElement("canvas");
        const scale = Math.min(1, 84 / Math.max(bitmap.width, bitmap.height));
        canvas.width = Math.max(1, Math.round(bitmap.width * scale));
        canvas.height = Math.max(1, Math.round(bitmap.height * scale));
        canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
        bitmap.close();
        thumb = canvas.toDataURL("image/jpeg", 0.72);
      }
    } catch (error) {
      thumb = "";
    }
    if (!thumb) {
      try {
        const canvas = document.createElement("canvas");
        const scale = Math.min(1, 84 / Math.max(width, height));
        canvas.width = Math.max(1, Math.round(width * scale));
        canvas.height = Math.max(1, Math.round(height * scale));
        canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
        thumb = canvas.toDataURL("image/jpeg", 0.72);
      } catch (error) {
        thumb = "";
      }
    }
    items.push({ src, width, height, thumb });
  }
  return items;
}

async function readPageImage(src) {
  const toJpeg = async (blob) => {
    const bitmap = await createImageBitmap(blob);
    const canvas = document.createElement("canvas");
    canvas.width = bitmap.width;
    canvas.height = bitmap.height;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(bitmap, 0, 0);
    bitmap.close();
    return {
      width: canvas.width,
      height: canvas.height,
      jpeg: canvas.toDataURL("image/jpeg", 0.92),
    };
  };
  let blob = null;
  let lastError = null;
  for (const credentials of ["omit", "include"]) {
    try {
      const response = await fetch(src, { credentials });
      if (response.ok) {
        blob = await response.blob();
        break;
      }
      lastError = new Error("Görsel indirilemedi.");
    } catch (error) {
      lastError = error;
    }
  }
  if (!blob) throw lastError || new Error("Görsel indirilemedi.");
  return await toJpeg(blob);
}

function jpegBytes(dataUrl) {
  const binary = atob(dataUrl.split(",")[1]);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  return bytes;
}

async function blobToJpeg(blob) {
  const bitmap = await createImageBitmap(blob);
  const canvas = document.createElement("canvas");
  canvas.width = bitmap.width;
  canvas.height = bitmap.height;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(bitmap, 0, 0);
  bitmap.close();
  return {
    width: canvas.width,
    height: canvas.height,
    bytes: jpegBytes(canvas.toDataURL("image/jpeg", 0.92)),
  };
}

async function loadJpeg(tabId, src) {
  try {
    const pageImage = await runInPage(tabId, readPageImage, [src]);
    if (pageImage && pageImage.jpeg) {
      return {
        width: pageImage.width,
        height: pageImage.height,
        bytes: jpegBytes(pageImage.jpeg),
      };
    }
  } catch (error) {
    // The extension can still fetch the image when the page blocks the read.
  }
  return blobToJpeg(await fetchImageBlob(src));
}

function buildPdf(images) {
  const encoder = new TextEncoder();
  const chunks = [];
  const offsets = [0];
  let length = 0;
  const push = (data) => {
    const bytes = typeof data === "string" ? encoder.encode(data) : data;
    chunks.push(bytes);
    length += bytes.length;
  };
  const mark = () => offsets.push(length);

  push("%PDF-1.4\n");
  const pageIds = [];
  const imageIds = [];
  let nextId = 3;
  images.forEach(() => {
    pageIds.push(nextId++);
    imageIds.push(nextId++);
    nextId++;
  });

  mark();
  push("1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n");
  mark();
  push(`2 0 obj\n<< /Type /Pages /Count ${images.length} /Kids [${pageIds.map((id) => `${id} 0 R`).join(" ")}] >>\nendobj\n`);

  images.forEach((image, index) => {
    const pageId = pageIds[index];
    const imageId = imageIds[index];
    const contentId = imageId + 1;
    const pageWidth = image.width;
    const pageHeight = image.height;
    const content = `q ${pageWidth} 0 0 ${pageHeight} 0 0 cm /Im${index} Do Q`;
    mark();
    push(`${pageId} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${pageWidth} ${pageHeight}] /Resources << /XObject << /Im${index} ${imageId} 0 R >> >> /Contents ${contentId} 0 R >>\nendobj\n`);
    mark();
    push(`${imageId} 0 obj\n<< /Type /XObject /Subtype /Image /Width ${image.width} /Height ${image.height} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${image.bytes.length} >>\nstream\n`);
    push(image.bytes);
    push("\nendstream\nendobj\n");
    mark();
    push(`${contentId} 0 obj\n<< /Length ${content.length} >>\nstream\n${content}\nendstream\nendobj\n`);
  });

  const xref = length;
  push(`xref\n0 ${offsets.length}\n0000000000 65535 f \n`);
  offsets.slice(1).forEach((offset) => push(`${String(offset).padStart(10, "0")} 00000 n \n`));
  push(`trailer\n<< /Size ${offsets.length} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF`);

  const pdf = new Uint8Array(length);
  let cursor = 0;
  chunks.forEach((chunk) => {
    pdf.set(chunk, cursor);
    cursor += chunk.length;
  });
  return pdf;
}

async function saveSelectedImages(images, tab) {
  if (!images.length) throw new Error("En az bir görsel seçin.");
  const pages = [];
  for (let i = 0; i < images.length; i++) {
    setStatus(`Görsel hazırlanıyor ${i + 1}/${images.length}`);
    pages.push(await loadJpeg(tab.id, images[i].src));
  }
  const filename = `${safeName(tab.title)}.pdf`;
  await downloadPdf(buildPdf(pages), filename);
  setStatus(`${filename} indirildi. Sayfa boyutu webtoon görseliyle aynı.`);
}

async function savePagePdf() {
  const tab = await activeTab();
  setStatus("Webtoon sayfaları hazırlanıyor...");
  const images = foundImages.length ? foundImages : await collectImages();
  if (images.length) {
    await saveSelectedImages(images, tab);
    return;
  }
  await printPagePdf(tab);
}

async function printPagePdf(tab) {
  setStatus("Sayfa PDF olarak hazırlanıyor...");
  try {
    await chrome.debugger.detach({ tabId: tab.id });
  } catch (error) {
    // No debugger was attached yet.
  }
  try {
    await chrome.debugger.attach({ tabId: tab.id }, "1.3");
  } catch (error) {
    const message = String(error && error.message ? error.message : error);
    if (message.includes("Another debugger")) {
      throw new Error("Bu sekmede geliştirici araçları açık. Onları kapatıp tekrar deneyin.");
    }
    throw error;
  }
  try {
    const metrics = await chrome.debugger.sendCommand({ tabId: tab.id }, "Page.getLayoutMetrics");
    const content = metrics.cssContentSize || metrics.contentSize;
    const paperWidth = Math.max(1, (content.width || 800) / 96);
    const paperHeight = Math.max(1, Math.min(content.height || 1140, 14000) / 96);
    const result = await chrome.debugger.sendCommand({ tabId: tab.id }, "Page.printToPDF", {
      printBackground: document.getElementById("background").checked,
      landscape: false,
      paperWidth,
      paperHeight,
      marginTop: 0,
      marginBottom: 0,
      marginLeft: 0,
      marginRight: 0,
      preferCSSPageSize: false,
    });
    const binary = atob(result.data);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
    const filename = `${safeName(tab.title)}.pdf`;
    await downloadPdf(bytes, filename);
    setStatus(`${filename} indirildi.`);
  } finally {
    try {
      await chrome.debugger.detach({ tabId: tab.id });
    } catch (error) {
      // The tab may already have released the debugger.
    }
  }
}

document.getElementById("savePage").addEventListener("click", () => {
  savePagePdf().catch((error) => setStatus(error.message || "PDF kaydedilemedi."));
});
document.getElementById("findImages").addEventListener("click", () => {
  collectImages().catch((error) => setStatus(error.message || "Görseller alınamadı."));
});
saveImagesBtn.addEventListener("click", () => {
  const selected = [...listEl.querySelectorAll("input:checked")].map((input) => foundImages[Number(input.dataset.index)]);
  activeTab()
    .then((tab) => saveSelectedImages(selected, tab))
    .catch((error) => setStatus(error.message || "PDF kaydedilemedi."));
});

activeTab()
  .then((tab) => {
    document.getElementById("pageTitle").textContent = tab.title || tab.url || "Açık sayfa";
  })
  .catch(() => {
    document.getElementById("pageTitle").textContent = "Açık sayfa okunamadı";
  });
