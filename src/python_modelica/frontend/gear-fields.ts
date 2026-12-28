import { Block, Component, Kind, scalarParameters } from './model.js';
import { InputError, section } from './property-fields.js';

export const gearTableChoices = {
  interpolation: ['linear', 'smooth'],
  extrapolation: ['linear', 'nearest'],
};

const contactFields = ['gap', 'baseRadius', 'stiffness', 'damping'];

export function gearChoices(type: Kind, rule: string) {
  switch (rule) {
    case 'reverse':
      if (type === 'WormGear') return ['rightHand', 'leftHand'];
      if (type === 'Differential' || type === 'LimitedSlipDifferential') return ['crownRight', 'crownLeft'];
      break;
    case 'gearLosses': return ['lossless', 'constantEfficiency', 'loadEfficiency'];
    case 'gearBacklash': return ['backlashOff', 'backlashOn'];
    case 'gearFriction': return type === 'WormGear' ? ['wormGeometry', 'wormEfficiencies'] : ['constantFriction', 'lookup'];
    case 'gearInterpolation': return gearTableChoices.interpolation;
    case 'gearExtrapolation': return gearTableChoices.extrapolation;
  }
}

export function activeGearParameter({ type, parameters: p }: Block, key: string) {
  if (type === 'SimpleGearWithVariableEfficiency') return true;
  if (contactFields.includes(key)) return p.backlash === 1;
  if (type === 'WormGear') {
    if (key === 'frictionModel') return p.losses === 1;
    if (['pressureAngle', 'leadAngle', 'friction'].includes(key)) return p.losses === 1 && p.frictionModel === 0;
    if (key === 'efficiency' || key === 'backEfficiency') return p.losses === 1 && p.frictionModel === 1;
  }
  if (['efficiency', 'smallEfficiency', 'backEfficiency', 'powerThreshold'].includes(key)) return p.losses === 1;
  if (key === 'velocityThreshold') return p.losses === 2;
  if (key === 'friction') return p.frictionModel === 0;
  if (key === 'interpolation' || key === 'extrapolation') {
    return type === 'LimitedSlipDifferential' ? p.frictionModel === 1 : p.losses === 2;
  }
  return true;
}

// Keep the clutch settings together and separate shaft drag from meshing losses.
export function gearFields(entry: Component, render: (p: Component['parameters'][number]) => string,
                           tables: string, note: string) {
  let main = '', losses = '', contact = '', clutch = '', shafts = '';
  const differential = entry.type === 'LimitedSlipDifferential';
  for (const parameter of entry.parameters) {
    const key = parameter.name, field = render(parameter);
    if (['ratio', 'reverse', 'planetRatio', 'largeRatio', 'smallRatio', 'teeth', 'ringTeeth'].includes(key)) main += field;
    else if (key === 'backlash' || contactFields.includes(key)) contact += field;
    else if (key.startsWith('mu') || key.startsWith('J')) shafts += field;
    else if (differential && !['losses', 'efficiency', 'powerThreshold'].includes(key)) clutch += field;
    else losses += field;
  }
  return section('editor.parameters', main + note)
    + section('editor.gear.mesh', losses + (differential ? '' : tables))
    + (contact ? section('editor.gear.contact', contact) : '')
    + (clutch ? section('editor.gear.clutch', clutch + tables) : '')
    + (shafts ? section('editor.gear.shafts', shafts) : '');
}

export function validClutchFriction(parameters: Block['parameters']) {
  const { frictionModel, friction, frictionTable, staticFriction } = parameters;
  const coefficients = frictionModel ? frictionTable as number[] : [Number(friction)];
  return coefficients.every(value => value < Number(staticFriction));
}

export function validateGear(type: Kind, key: string, parameters: Block['parameters']) {
  const p = scalarParameters(parameters);
  if (['PlanetaryGear', 'CompoundPlanetaryGear', 'DoublePinionPlanetaryGear', 'WormGear'].includes(type)
    && p.ratio <= 1) throw new InputError('editor.invalid.gearRatio');
  if (type === 'RavigneauxGear' && !(1 < p.largeRatio && p.largeRatio < p.smallRatio)) {
    throw new InputError('editor.invalid.sunRatios');
  }
  if ((type === 'CycloidalDrive' || type === 'HarmonicDrive') && p.teeth >= p.ringTeeth) {
    throw new InputError('editor.invalid.gearTeeth');
  }
  if (['pressureAngle', 'leadAngle'].includes(key) && p[key] >= Math.PI / 2) {
    throw new InputError('editor.invalid.wormAngle');
  }
  if (['minEfficiency', 'backEfficiency', 'smallEfficiency', 'efficiency'].includes(key)
      && !(type === 'SimpleGearWithVariableEfficiency' && key === 'efficiency') && p[key] <= 0) {
    throw new InputError('editor.invalid.positive');
  }
  if (type === 'LimitedSlipDifferential' && !validClutchFriction(parameters)) {
    throw new InputError('editor.invalid.gearFriction');
  }
}
