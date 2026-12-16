import { t } from './i18n.js';

// A forwarded connection can drop the tail of the multi-megabyte script.
// Keep the normal <script> load, using Flask's byte ranges only for recovery.
const source = '/plotly.min.js';
const chunkBytes = 512 * 1024;

async function download(): Promise<Blob> {
  const parts: Blob[] = [];
  let total: number | undefined;
  let etag: string | null = null;
  const controller = new AbortController();

  async function read(index: number) {
    const offset = index * chunkBytes;
    const headers = new Headers({ Range: `bytes=${offset}-${offset + chunkBytes - 1}` });
    if (etag) headers.set('If-Range', etag);
    const response = await fetch(source, { headers, mode: 'same-origin', cache: 'no-store', signal: controller.signal });
    if (response.status === 200 && !index) {
      parts[0] = await response.blob();
      return;
    }
    const range = /^bytes (\d+)-(\d+)\/(\d+)$/.exec(response.headers.get('Content-Range') ?? '');
    if (response.status !== 206 || !range || Number(range[1]) !== offset ||
        (index && (Number(range[3]) !== total || response.headers.get('ETag') !== etag))) {
      throw Error(t('viewer.plotlyRange'));
    }
    total ??= Number(range[3]);
    etag ??= response.headers.get('ETag');
    const part = await response.blob();
    if (part.size !== Math.min(chunkBytes, total - offset) || offset + part.size !== Number(range[2]) + 1) {
      throw Error(t('viewer.plotlyTruncated'));
    }
    parts[index] = part;
  }

  // Establish the size and validator first. Keep connections free for the two
  // waveform requests and the viewer's event stream during recovery.
  await read(0);
  if (total === undefined) return parts[0];
  const count = Math.ceil(total / chunkBytes);
  let next = 1;
  const worker = async () => {
    while (next < count) await read(next++);
  };
  try {
    await Promise.all([worker(), worker(), worker()]);
  } catch (error) {
    controller.abort();
    throw error;
  }
  return new Blob(parts, { type: 'text/javascript' });
}

async function reload() {
  const bundle = await download();
  const script = document.createElement('script');
  script.src = URL.createObjectURL(bundle);
  try {
    await new Promise<void>((resolve, reject) => {
      script.onload = () => resolve();
      script.onerror = () => reject(Error(t('viewer.plotlyRetry')));
      document.head.append(script);
    });
    return bundle;
  } finally {
    URL.revokeObjectURL(script.src);
    script.remove();
  }
}

// The deferred script precedes the viewer module. Start recovery now, while the
// user is choosing signals. Panels and offline HTML export share the same bytes.
export const recovery = 'Plotly' in window ? undefined : reload();
// A failure may precede the first selection. Charts.render handles it with SVG.
void recovery?.catch(() => {});

export async function plotlySource() {
  if (recovery) return (await recovery).text();
  const response = await fetch(source);
  if (!response.ok) throw Error(t('viewer.plotlyLoad'));
  return response.text();
}
