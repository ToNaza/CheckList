// Отдаёт картинку товара с чужого сайта через наш домен, чтобы страница могла её обрезать (CORS не мешает).
// GET /api/image?url=https://shop/img.jpg&ref=https://shop/product  ->  байты картинки

const TIMEOUT_MS = 8000;
const MAX_BYTES = 4_000_000; // лимит ответа serverless-функции Vercel — 4.5 МБ

function isSafeUrl(raw) {
  let u;
  try { u = new URL(raw); } catch { return null; }
  if (u.protocol !== 'http:' && u.protocol !== 'https:') return null;
  const h = u.hostname.toLowerCase();
  if (h === 'localhost' || h.endsWith('.local') || h.endsWith('.internal')) return null;
  if (/^\d{1,3}(\.\d{1,3}){3}$/.test(h) || h.includes(':')) return null; // голые IP
  if (!h.includes('.')) return null;
  return u;
}

export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  const target = isSafeUrl(String(req.query?.url || ''));
  if (!target) return res.status(400).json({ error: 'bad_url' });
  const ref = isSafeUrl(String(req.query?.ref || ''));

  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), TIMEOUT_MS);
  try {
    const r = await fetch(target.href, {
      signal: ctrl.signal,
      redirect: 'follow',
      headers: {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36',
        'Accept': 'image/avif,image/webp,image/jpeg,image/png,image/*;q=0.8',
        // многие магазины отдают картинки только «со своей страницы»
        ...(ref ? { 'Referer': ref.href } : {})
      }
    });
    if (!r.ok) return res.status(502).json({ error: 'http_' + r.status });

    const type = (r.headers.get('content-type') || '').split(';')[0].trim().toLowerCase();
    if (!type.startsWith('image/') || type.includes('svg')) return res.status(415).json({ error: 'not_image' });
    const declared = Number(r.headers.get('content-length') || 0);
    if (declared > MAX_BYTES) return res.status(413).json({ error: 'too_large' });

    const buf = Buffer.from(await r.arrayBuffer());
    if (buf.length > MAX_BYTES) return res.status(413).json({ error: 'too_large' });
    res.setHeader('Content-Type', type);
    return res.status(200).send(buf);
  } catch (err) {
    return res.status(502).json({ error: err.name === 'AbortError' ? 'timeout' : 'fetch_failed' });
  } finally {
    clearTimeout(timer);
  }
}