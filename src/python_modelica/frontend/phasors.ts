import { number, saveFile } from './charts.js';
import { t } from './i18n.js';
import { quantityKey, Signal } from './results.js';
import { labels } from './symbols.js';
import { $, escape } from './ui.js';

export interface PhasorRow {
  signal: Signal;
  amplitude: number;
  degrees?: number;
  rms: number;
}

function cells({ signal, amplitude, degrees, rms }: PhasorRow) {
  const unit = escape(signal.unit);
  const angle = degrees === undefined ? '—' : number(degrees) + '°';
  const direction = degrees === undefined ? '' :
    `<path transform="rotate(${-degrees})" d="M0 0H10M6 -3L10 0L6 3"/>`;
  return `<th scope="row"><strong>${escape(signal.quantity)}</strong> ${escape(t(quantityKey(signal)))}</th>
    <td><div class="polar">
      <svg viewBox="-14 -14 28 28" aria-hidden="true">
        <circle r="12"/><path d="M-12 0H12M0 -12V12"/>${direction}
      </svg>
      <span>${number(amplitude)} ${unit}</span> ∠ <span>${angle}</span>
    </div></td>
    <td>${number(rms)} ${unit}</td>`;
}

// The table and CSV share both the row order and the phase convention.
export function renderPhasors(signals: Signal[]): PhasorRow[] {
  const groups = new Map<string, PhasorRow[]>();
  for (const signal of signals) {
    if (!signal.phasor) continue;
    const { amplitude, phase, rms } = signal.phasor;
    const degrees = amplitude === 0 ? undefined : phase * 180 / Math.PI;
    if (!groups.has(signal.block)) groups.set(signal.block, []);
    groups.get(signal.block)!.push({ signal, amplitude, degrees, rms });
  }
  const rows = [...groups.values()];
  $('#phasor-table tbody').innerHTML = rows.map(group => {
    const { block, type } = group[0].signal;
    const heading = `<th rowspan="${group.length}" class="phasor-block"><div>
      <strong>${escape(block)}</strong><small>${escape(labels[type])}</small></div></th>`;
    return group.map((row, i) => `<tr data-signal="${escape(row.signal.key)}">
      ${i === 0 ? heading : ''}${cells(row)}</tr>`).join('');
  }).join('');
  $('#phasors p').hidden = !!rows.length;
  return rows.flat();
}

export function savePhasors(rows: PhasorRow[], frequency?: number) {
  const data = rows.map(({ signal, amplitude, degrees, rms }) =>
    [signal.key, signal.unit, amplitude, degrees, rms, frequency].join(','));
  saveFile('phasors.csv', ['signal,unit,amplitude,phase_deg,rms,frequency_hz', ...data].join('\r\n'), 'text/csv');
}
