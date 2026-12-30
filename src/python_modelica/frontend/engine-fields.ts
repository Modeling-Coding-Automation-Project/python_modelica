import { Block, Component, scalarParameters } from './model.js';
import { caption, InputError, section } from './property-fields.js';
import { icon } from './ui.js';

export const engineChoices: Record<string, string[]> = {
  engineInput: ['throttle', 'torqueDemand'],
  engineModel: ['enginePolynomial', 'torqueCurve', 'powerCurve'],
  engineType: ['spark', 'diesel', 'customEngine'],
  engineSwitch: ['engineOff', 'engineOn'],
  engineFuel: ['engineOff', 'perRevolution', 'fuelFlow', 'torqueBsfc', 'pressureBsfc'],
  engineCycle: ['twoStroke', 'fourStroke'],
};

export function activeEngineParameter({ parameters: p }: Block, key: string) {
  switch (key) {
    case 'throttle': return p.inputMode === 0;
    case 'torqueCommand': return p.inputMode === 1;
    case 'engineType': case 'maxPower': return p.model === 0;
    case 'powerSpeed': return p.model === 0 && p.engineType !== 2;
    case 'maxTorque': case 'torqueSpeed': return p.model === 0 && p.engineType === 2;
    case 'interpolation': return p.model !== 0;
    case 'J': case 'initialSpeed': return p.inertiaEnabled === 1;
    case 'timeConstant': case 'initialThrottle': return p.lagEnabled === 1;
    case 'idleSpeed': case 'idleThreshold': case 'idleTime': return p.idleEnabled === 1;
    case 'redlineSpeed': case 'redlineThreshold': case 'redlineTime': return p.redlineEnabled === 1;
    case 'fuelPerRev': return p.fuelModel === 1;
    case 'fuelInterpolation': return Number(p.fuelModel) >= 2;
    case 'displacement': case 'revolutions': return p.fuelModel === 4;
    default: return true;
  }
}

export function validateEngine(parameters: Block['parameters']) {
  const p = scalarParameters(parameters);
  if (!(p.stallThreshold < p.stallSpeed && p.stallSpeed < p.maxSpeed)) {
    throw new InputError('editor.invalid.engineLimits');
  }
  if (!p.model && p.engineType === 2 && p.maxTorque * p.torqueSpeed / (30 / Math.PI) >= p.maxPower) {
    throw new InputError('editor.invalid.enginePeak');
  }
  if (p.idleEnabled && p.redlineEnabled && p.idleSpeed >= p.redlineSpeed) {
    throw new InputError('editor.invalid.engineControl');
  }
  const axes = p.model && p.interpolation ? ['speedTable'] : [];
  if (p.fuelModel >= 2 && p.fuelInterpolation) {
    axes.push('fuelSpeedTable', p.fuelModel === 4 ? 'pressureTable' : 'fuelTorqueTable');
  }
  if (axes.some(key => (parameters[key] as number[]).length < 3)) {
    throw new InputError('editor.mechanical.smoothMinimum');
  }
}

export function engineFields(block: Block, entry: Component, render: (p: Component['parameters'][number]) => string,
                             note: string) {
  const fields = entry.parameters.filter(p => !Array.isArray(p.default));
  const group = (...keys: string[]) => fields.filter(p => keys.includes(p.name)).map(render).join('');
  const edit = (action: string, label: string) => `<button class="secondary edit-tables" id="${action}" data-action="${action}"
    aria-haspopup="dialog" aria-controls="dialog">${icon('chart')}${caption('editor.engine.' + label)}</button>`;
  return section('editor.parameters', group('inputMode', 'throttle', 'torqueCommand', 'torqueLoss') + note)
    + section('editor.engine.performance', group('model', 'engineType', 'maxPower', 'powerSpeed', 'maxTorque', 'torqueSpeed',
      'maxSpeed', 'stallSpeed', 'stallThreshold', 'interpolation') + edit('edit-engine-table', block.parameters.model ? 'edit' : 'preview'))
    + section('editor.engine.dynamics', group('inertiaEnabled', 'J', 'initialSpeed', 'lagEnabled', 'timeConstant', 'initialThrottle'))
    + section('editor.engine.control', group('idleEnabled', 'idleSpeed', 'idleThreshold', 'idleTime',
      'redlineEnabled', 'redlineSpeed', 'redlineThreshold', 'redlineTime'))
    + section('editor.engine.fuel', group('fuelModel', 'fuelPerRev', 'displacement', 'revolutions', 'fuelInterpolation')
      + (Number(block.parameters.fuelModel) >= 2 ? edit('edit-engine-fuel', 'editFuel') : ''));
}
