import { t } from './i18n.js';
import { displayQuantity } from './model.js';
import { icon } from './ui.js';

// Translate labels in place so switching languages never blurs a draft value.
export function caption(key: string) {
  return `<span data-i18n="${key}">${t(key)}</span>`;
}

export function section(key: string, body: string) {
  return `<section><h3>${caption(key)}</h3>${body}</section>`;
}

export function quantity(group: 'param' | 'setting' | 'domain-step' | 'initial', name: string, label: string, value: number,
                         unit: string, options: { displayUnit?: string; vector?: boolean; readOnly?: boolean } = {}) {
  const { scale, shown, displayUnit } = displayQuantity(value, unit, options.displayUnit);
  // Display mesh bounds at the precision of their float32 vertices.
  const text = options.readOnly && name.startsWith('length') ? Number(shown.toPrecision(7)) : shown;
  return `<label>${label}
    <span class="input"><input type="number" step="any" ${options.readOnly ? `readonly title="${shown}"` : 'required'} data-${group}="${name}"
      data-scale="${scale}" value="${text}"><span>${options.vector ? '' : displayUnit}</span></span>
  </label>`;
}

export function settingSelect(name: string, label: string, options: string) {
  return `<label>${caption(label)}
    <span class="input solver">
      <select data-setting="${name}">${options}</select>${icon('down')}
    </span>
  </label>`;
}

export function settingChoice(name: string, label: string, choices: readonly string[], prefix = 'editor.') {
  return settingSelect(name, label, choices.map(value =>
    `<option value="${value}" data-i18n="${prefix}${value}">${t(prefix + value)}</option>`).join(''));
}

export class InputError extends Error {
  constructor(readonly key: string) { super(key); }
}
