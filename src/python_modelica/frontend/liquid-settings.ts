import { t } from './i18n.js';
import { config, IsothermalParameters, LiquidPreset, model } from './model.js';
import { caption, InputError, quantity, section, settingChoice, settingSelect } from './property-fields.js';
import { escape, toast } from './ui.js';

const il = 'isothermal_liquid_';
const tl = 'thermal_liquid_';
const label = 'editor.isothermal.';

// Preview inputs never change the fluid in the diagram.
let previewTemperature = 293.15;
let previewPressure: number | undefined;

export function isothermalLabel(id: string) {
  if (['Water', 'WaterTemperature', 'HydraulicOil', 'Custom'].includes(id)) return label + id;
  return 'editor.liquid.' + id;
}

function option(value: string, key: string) {
  return `<option value="${value}" data-i18n="${key}">${t(key)}</option>`;
}

export function concentrationBounds(setting: string, basis?: string) {
  const isothermal = setting.startsWith(il);
  const preset = isothermal ? model.isothermalLiquid! : model.thermalLiquid;
  basis ??= isothermal ? model.isothermalParameters!.basis : model.liquidBasis;
  const min = basis === 'volume' ? preset.minVolumeFraction ?? 0 : 0;
  return { min, max: preset.maxFraction! };
}

function mixture(prefix: string, preset: LiquidPreset, fraction?: number, basis = 'mass') {
  if (fraction === undefined) return '';
  const { min, max } = concentrationBounds(prefix, basis);
  const name = preset.id === 'Seawater' ? 'salinity' : basis;
  const selector = preset.volume
    ? settingChoice(prefix + 'basis', 'editor.liquid.basis', ['mass', 'volume'], 'editor.liquid.') : '';
  return selector + quantity('setting', prefix + 'concentration',
    `${caption('editor.liquid.' + name)} <span class="alias">(${min} – ${max})</span>`, fraction, '');
}

function sourceNote(preset: LiquidPreset, basis?: string) {
  const source = basis === 'volume' ? preset.volumeSource! : preset.source;
  if (!source) return '';
  const prefix = ['JetA', 'HydraulicOil'].includes(preset.id) || source === 'Simscape IL' ? '' : 'CoolProp · ';
  return `<p class="initial-note">${prefix}${escape(source)}
    ${preset.id === 'JetA' ? '<br>' + caption('editor.liquid.jetASupplement') : ''}
    ${preset.id === 'Glycerol' ? '<br>' + caption('editor.liquid.extrapolation') : ''}</p>`;
}

function thermalFields() {
  const fluid = model.thermalLiquid;
  const options = config.thermalLiquidFluids.map(({ id }) => option(id, 'editor.liquid.' + id)).join('');
  let fields = settingSelect(tl + 'fluid', 'editor.liquid.type', options);
  fields += mixture(tl, fluid, model.liquidConcentration, model.liquidBasis);
  fields += `<p class="initial-note">${caption('editor.liquid.hint')}</p>`;
  if (fluid.id !== 'ConstantWater') {
    fields += `<div class="liquid-preview">
      <label>${caption('editor.liquid.previewTemperature')}
        <span class="input"><input id="liquid-temperature" data-setting="thermal_liquid_preview" type="number" step="any" value="${previewTemperature}"><span>K</span></span>
      </label>
      ${sourceNote(fluid, model.liquidBasis)}
      <div id="liquid-properties" aria-live="polite"></div>
    </div>`;
  }
  return fields;
}

// A pressure setting below the atmospheric pressure must remain editable
// so it can be corrected before activating dissolution.
function showCriticalPressure(params: IsothermalParameters) {
  return params.dissolution || params.critical_pressure <= params.atmospheric_pressure;
}

function isothermalFields() {
  const options = option('', label + 'perBlock')
    + config.isothermalLiquidFluids.map(({ id }) => option(id, isothermalLabel(id))).join('');
  let fields = settingSelect(il + 'fluid', label + 'type', options);
  const fluid = model.isothermalLiquid;
  const params = model.isothermalParameters;
  if (!fluid || !params) return fields;

  const number = (key: keyof IsothermalParameters, unit = '', text = label + key) =>
    quantity('setting', il + key, caption(text), Number(params[key]), unit);
  const choice = (key: keyof IsothermalParameters, values: string[]) =>
    settingChoice(il + key, label + key, values, label);
  fields += mixture(il, fluid, params.concentration, params.basis);
  if (params.temperature !== undefined) fields += number('temperature', 'K');
  if (fluid.id === 'Custom') {
    fields += number('density', 'kg/m³', 'editor.liquid.reference_density')
      + number('bulk_modulus', 'Pa', 'editor.liquid.reference_bulk_modulus')
      + number('kinematic_viscosity', 'm²/s', 'editor.liquid.kinematic_viscosity');
  }
  fields += choice('bulk_model', ['constant', 'linear']);
  if (params.bulk_model === 'linear') fields += number('bulk_gain');
  fields += number('air_fraction');
  const open = document.querySelector('#isothermal-advanced[open]') ? 'open' : '';
  fields += `<p class="initial-note">${caption(label + 'hint')}</p>
    <details id="isothermal-advanced" ${open}>
      <summary>${caption(label + 'advanced')}</summary>
      ${number('atmospheric_pressure', 'Pa')}${number('minimum_pressure', 'Pa')}
      ${choice('pressure_check', ['error', 'warning', 'none'])}
      ${number('polytropic_index')}${number('air_density', 'kg/m³')}
      ${choice('dissolution', ['false', 'true'])}
      ${showCriticalPressure(params) ? number('critical_pressure', 'Pa') : ''}
    </details>
    <div class="liquid-preview">
      <label>${caption(label + 'previewPressure')}
        <span class="input"><input id="isothermal-pressure" data-setting="isothermal_liquid_preview" type="number"
          step="any" value="${previewPressure ?? params.atmospheric_pressure}"><span>Pa</span></span>
      </label>
      ${sourceNote(fluid, params.basis)}
      <div id="isothermal-properties" aria-live="polite"></div>
    </div>`;
  return fields;
}

export function liquidSettings() {
  return section('editor.category.IsothermalLiquid', isothermalFields())
    + section('editor.category.ThermalLiquid', thermalFields());
}

const thermalUnits = [
  ['density', 'kg/m³'], ['specific_heat', 'J/(kg·K)'], ['viscosity', 'Pa·s'], ['kinematic_viscosity', 'm²/s'],
  ['conductivity', 'W/(m·K)'], ['expansion', 'K⁻¹'], ['bulk_modulus', 'Pa'], ['internal_energy', 'J/kg'],
] as const;
const isothermalUnits = [
  ['reference_density', 'kg/m³'], ['reference_bulk_modulus', 'Pa'],
  ['density', 'kg/m³'], ['viscosity', 'Pa·s'], ['kinematic_viscosity', 'm²/s'], ['bulk_modulus', 'Pa'],
] as const;

function propertyTable<K extends string>(values: Record<K, number>, units: readonly (readonly [K, string])[]) {
  return `<dl>${units.map(([key, unit]) => {
    const value = values[key];
    const magnitude = Math.abs(value);
    const text = magnitude >= 1e6 || (magnitude > 0 && magnitude < 1e-3)
      ? value.toExponential(4) : Number(value.toPrecision(5));
    return `<dt>${caption('editor.liquid.' + key)}</dt><dd data-property="${key}">${text} ${unit}</dd>`;
  }).join('')}</dl>`;
}

async function previewLiquid(prefix: string) {
  const isothermal = prefix === il;
  const output = document.querySelector(isothermal ? '#isothermal-properties' : '#liquid-properties');
  if (!output) return;
  const result = document.createElement('div');
  output.replaceChildren(result);
  try {
    const values = isothermal
      ? await model.fetchIsothermalProperties(previewPressure ?? model.isothermalParameters!.atmospheric_pressure)
      : await model.fetchLiquidProperties(previewTemperature);
    if (!result.isConnected) return; // A later request replaced this result.
    let range = '';
    if (values.minT !== null) {
      // Round up so the displayed minimum is usable.
      const low = Math.ceil(values.minT * 100) / 100;
      range = `<span>${caption('editor.liquid.range')} ${low} – ${values.maxT} K</span>`;
    }
    if ('minPressure' in values) {
      const min = Math.ceil(values.minPressure).toLocaleString('en-US');
      const max = values.maxPressure.toLocaleString('en-US');
      range += `<br>${caption('editor.twoPhaseRange')} ${min} – ${max} Pa`;
    }
    result.innerHTML = range + ('minPressure' in values
      ? propertyTable(values, thermalUnits) : propertyTable(values, isothermalUnits));
  } catch (error) {
    result.textContent = (error as Error).message;
  }
}

function updateIsothermal(change: Partial<IsothermalParameters>) {
  model.updateSettings({ isothermal_liquid: { ...model.settings.isothermal_liquid!, ...change } });
}

export function bindLiquids(el: HTMLElement, refresh: () => void) {
  const select = (name: string, value: string, change: (value: string) => void) => {
    const field = el.querySelector<HTMLSelectElement>(`[data-setting=${name}]`)!;
    field.value = value;
    field.onchange = () => change(field.value);
  };
  select(tl + 'fluid', model.thermalLiquid.id, id => model.setThermalLiquid(id));
  select(il + 'fluid', model.isothermalLiquid?.id ?? '', id => model.setIsothermalLiquid(id));
  const params = model.isothermalParameters;
  if (params) {
    for (const key of ['bulk_model', 'pressure_check', 'dissolution'] as const) {
      select(il + key, String(params[key]), value => {
        const current = model.isothermalParameters!;
        if (key === 'dissolution' && value === 'true' &&
            (current.air_fraction === 1 || current.critical_pressure <= current.atmospheric_pressure)) {
          toast(t('editor.invalid.isothermalAir'), true);
        } else updateIsothermal({ [key]: key === 'dissolution' ? value === 'true' : value });
        refresh();
      });
    }
  }
  for (const prefix of [il, tl]) {
    const isothermal = prefix === il;
    const preset = isothermal ? model.isothermalLiquid : model.thermalLiquid;
    if (preset?.volume) {
      const basis = isothermal ? params!.basis! : model.liquidBasis;
      select(prefix + 'basis', basis, value => {
        const chosen = value === 'volume' ? 'volume' : 'mass';
        const bounds = concentrationBounds(prefix, chosen);
        const fraction = isothermal ? model.isothermalParameters!.concentration : model.liquidConcentration;
        if (fraction! < bounds.min) toast(t('editor.invalid.concentration', bounds), true);
        else if (isothermal) updateIsothermal({ basis: chosen });
        else model.updateSettings({ thermal_liquid_basis: chosen });
        refresh();
      });
    }
    void previewLiquid(prefix);
  }
}

export function editLiquid(input: HTMLInputElement) {
  const key = input.dataset.setting!;
  const prefix = key.startsWith(il) ? il : tl;
  const name = key.slice(prefix.length);
  const value = input.valueAsNumber;
  if (!Number.isFinite(value)) throw new InputError('editor.invalid.number');
  if (name === 'preview') {
    if (prefix === il) {
      if (value <= 0) throw new InputError('editor.invalid.positive');
      previewPressure = value;
    } else previewTemperature = value;
  } else if (name === 'concentration') {
    const { min, max } = concentrationBounds(prefix);
    if (value < min || value > max) throw new InputError('editor.invalid.concentration');
    if (prefix === il) updateIsothermal({ concentration: value });
    else model.updateSettings({ thermal_liquid_concentration: value });
  } else {
    const current = model.isothermalParameters!;
    const next = { ...current, [name]: value };
    if (name === 'air_fraction') {
      if (value < 0 || value > 1) throw new InputError('editor.invalid.fraction');
    } else if (value <= 0) throw new InputError('editor.invalid.positive');
    if (next.minimum_pressure > next.atmospheric_pressure) throw new InputError('editor.invalid.isothermalMinimum');
    if (next.dissolution && (next.critical_pressure <= next.atmospheric_pressure || next.air_fraction === 1)) {
      throw new InputError('editor.invalid.isothermalAir');
    }
    updateIsothermal({ [name]: value });
    if (showCriticalPressure(current) !== showCriticalPressure(next)) {
      model.onChange();
      return;
    }
    if (name === 'atmospheric_pressure' && previewPressure === undefined) {
      const pressure = document.querySelector<HTMLInputElement>('#isothermal-pressure')!;
      pressure.defaultValue = pressure.value = String(value);
    }
  }
  void previewLiquid(prefix);
}
