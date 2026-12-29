import { number, saveFile } from './charts.js';
import { t } from './i18n.js';
import { quantityLabel, Signal } from './results.js';
import { labels } from './symbols.js';
import { $, escape } from './ui.js';

export type PhasorRow = { signal: Exclude<Signal, { type: 'ControllerLog' }> } & (
  { amplitude: number; degrees?: number; rms: number } | { constant: number }
);

function cells(row: PhasorRow) {
  const { signal } = row;
  const unit = escape(signal.unit);
  const name = `<th scope="row"><strong>${escape(signal.quantity)}</strong> ${escape(quantityLabel(signal))}</th>`;
  // Total power in a balanced three-phase network is signed and constant.
  if ('constant' in row) return `${name}<td>${number(row.constant)} ${unit}</td><td>—</td>`;
  const { amplitude, degrees, rms } = row;
  const angle = degrees === undefined ? '—' : number(degrees) + '°';
  const direction = degrees === undefined ? '' :
    `<path transform="rotate(${-degrees})" d="M0 0H10M6 -3L10 0L6 3"/>`;
  return `${name}
    <td><div class="polar">
      <svg viewBox="-14 -14 28 28" aria-hidden="true">
        <circle r="12"/><path d="M-12 0H12M0 -12V12"/>${direction}
      </svg>
      <span>${number(amplitude)} ${unit}</span> ∠ <span>${angle}</span>
    </div></td>
    <td>${number(rms)} ${unit}</td>`;
}

// The table and CSV share both the row order and the phase convention.
export function renderPhasors(signals: PhasorRow['signal'][]): PhasorRow[] {
  const groups = new Map<string, PhasorRow[]>();
  for (const signal of signals) {
    const group = groups.get(signal.block) ?? [];
    if (signal.phasor) {
      const { amplitude, phase, rms } = signal.phasor;
      const degrees = amplitude === 0 ? undefined : phase * 180 / Math.PI;
      group.push({ signal, amplitude, degrees, rms });
    } else if (signal.constant !== undefined) {
      group.push({ signal, constant: signal.constant });
    } else continue;
    groups.set(signal.block, group);
  }
  const rows = [...groups.values()];
  const polar = $('#phasor-table thead th:nth-child(3) span');
  polar.dataset.i18n = signals.some(s => s.constant !== undefined) ? 'viewer.polarOrConstant' : 'viewer.polar';
  polar.textContent = t(polar.dataset.i18n);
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
  const constants = rows.some(row => 'constant' in row);
  const header = 'signal,unit,amplitude,phase_deg,rms,frequency_hz' + (constants ? ',constant' : '');
  const data = rows.map(row => {
    const values = 'constant' in row ? ['', '', '', '', row.constant]
      : [row.amplitude, row.degrees, row.rms, frequency, ...(constants ? [''] : [])];
    return [row.signal.key, row.signal.unit, ...values].join(',');
  });
  saveFile('phasors.csv', [header, ...data].join('\r\n'), 'text/csv');
}
