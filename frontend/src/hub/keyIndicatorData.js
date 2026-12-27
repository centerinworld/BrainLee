export const groupIndicators = (rows) => rows.reduce((out, row) => { const key = `${row.country || row.category || 'GLOBAL'} · ${row.subcategory || '전체'}`; (out[key] ||= []).push(row); return out; }, {});
export const newsAssetPath = (src = '') => { const match = String(src).match(/(?:^|\/)api\/news\/asset\/([a-f0-9]{64})$/i); return match ? `/api/news/asset/${match[1].toLowerCase()}` : null; };

export function sanitizeNewsHtml(html = '') {
  if (typeof document === 'undefined') return '';
  const doc = new DOMParser().parseFromString(String(html), 'text/html');
  doc.querySelectorAll('script,style,iframe,object,embed,form,link,meta').forEach((node) => node.remove());
  doc.querySelectorAll('*').forEach((node) => {
    [...node.attributes].forEach((attr) => {
      if (attr.name.toLowerCase().startsWith('on')) node.removeAttribute(attr.name);
    });
    if (node.hasAttribute('href')) {
      const href = node.getAttribute('href');
      if (!/^https?:\/\//i.test(href || '')) node.removeAttribute('href');
    }
    if (node.tagName === 'IMG') {
      const assetPath = newsAssetPath(node.getAttribute('src') || '');
      if (assetPath) node.setAttribute('src', assetPath);
      else node.remove();
      [...node.attributes].forEach((attr) => { if (!['src', 'alt', 'loading', 'width', 'height'].includes(attr.name)) node.removeAttribute(attr.name); });
    }
  });
  return doc.body.innerHTML;
}
