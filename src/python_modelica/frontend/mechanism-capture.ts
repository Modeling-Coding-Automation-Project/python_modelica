import { isDark } from './theme.js';
import { $ } from './ui.js';

type Context = CanvasRenderingContext2D;

// Canvas has no equivalent of text-overflow: ellipsis. Keep long part names
// within their own space, without squeezing nearby speed or angle readouts.
function truncate(ctx: Context, value: string, width: number) {
  if (width < ctx.measureText('…').width) return '';
  const chars = Array.from(value);
  let lo = 0, hi = chars.length;
  while (lo < hi) {
    const mid = Math.ceil((lo + hi) / 2);
    if (ctx.measureText(chars.slice(0, mid).join('') + '…').width <= width) lo = mid;
    else hi = mid - 1;
  }
  return chars.slice(0, lo).join('') + '…';
}

function drawPanel(ctx: Context, panel: HTMLElement) {
  const rect = panel.getBoundingClientRect();
  if (!rect.width || !rect.height) return;
  const style = getComputedStyle(panel);
  ctx.beginPath();
  ctx.roundRect(rect.left + .5, rect.top + .5, rect.width - 1, rect.height - 1, parseFloat(style.borderRadius));
  ctx.save();
  if (panel.id === 'navball') {
    const scale = ctx.getTransform().d;
    ctx.shadowColor = '#132e5014';
    ctx.shadowOffsetY = 3 * scale;
    ctx.shadowBlur = 14 * scale;
  }
  ctx.fillStyle = style.backgroundColor;
  ctx.fill();
  ctx.restore();
  ctx.strokeStyle = style.borderColor;
  ctx.stroke();

  const divider = panel.querySelector('.nav-components')?.getBoundingClientRect();
  if (divider) {
    ctx.fillStyle = style.borderColor;
    ctx.fillRect(divider.left, divider.bottom - 1, divider.width, 1);
  }
  // The two square dials use object-fit: contain on short viewports.
  ctx.imageSmoothingQuality = 'medium';
  for (const dial of panel.querySelectorAll('canvas')) {
    const { x, y, width, height } = dial.getBoundingClientRect();
    const size = Math.min(width, height);
    ctx.drawImage(dial, x + (width - size) / 2, y + (height - size) / 2, size, size);
  }

  // Measure individual text runs, including units outside the bold values.
  // This keeps the browser's grid, baselines and localized labels in sync.
  const range = document.createRange();
  const text = document.createTreeWalker(panel, NodeFilter.SHOW_TEXT);
  for (let node = text.nextNode(); node; node = text.nextNode()) {
    let value = node.nodeValue!;
    if (!value.trim()) continue;
    range.selectNodeContents(node);
    const box = range.getBoundingClientRect();
    const element = node.parentElement!;
    const font = getComputedStyle(element);
    ctx.font = font.fontWeight + ' ' + font.fontSize + ' ' + font.fontFamily;
    ctx.fillStyle = font.color;
    if (element.tagName === 'STRONG') {
      const right = Math.min(element.getBoundingClientRect().right, rect.right - parseFloat(style.paddingRight) - 1);
      const width = right - box.left;
      if (box.width > width + .5) value = truncate(ctx, value, width);
    }
    ctx.fillText(value, box.left, box.top + ctx.measureText(value).fontBoundingBoxAscent);
  }
}

// Call synchronously after paint(), before the browser discards the WebGL back buffer.
export function captureStage(context: CanvasRenderingContext2D): void {
  const stage = $('#stage');
  const { x, y, width, height } = stage.getBoundingClientRect();
  if (!width || !height) return;
  const sx = context.canvas.width / width, sy = context.canvas.height / height;
  context.save();
  try {
    // Use CSS coordinates for every layer, independent of its backing-store resolution.
    context.setTransform(sx, 0, 0, sy, -x * sx, -y * sy);
    // The WebGL canvas is transparent above the #stage gradient in mechanism.css.
    const background = context.createLinearGradient(0, y, 0, y + height);
    const dark = isDark();
    background.addColorStop(0, dark ? '#0e1522' : '#e7eff8');
    background.addColorStop(.54, dark ? '#192537' : '#f7faff');
    background.addColorStop(1, dark ? '#101725' : '#eaf1fa');
    context.fillStyle = background;
    context.fillRect(x, y, width, height);
    for (const canvas of stage.querySelectorAll<HTMLCanvasElement>('#viewport, #joint-markers, #compass')) {
      const box = canvas.getBoundingClientRect();
      context.drawImage(canvas, box.x, box.y, box.width, box.height);
    }
    context.textBaseline = 'alphabetic';
    drawPanel(context, $('#navball'));
    drawPanel(context, $('#following'));
  } finally {
    context.restore();
  }
}
