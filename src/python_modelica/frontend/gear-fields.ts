import { hasThrustPort } from './gear-symbols.js';
import { Block, Component, Kind, scalarParameters } from './model.js';
import { InputError, section } from './property-fields.js';

export const gearTableChoices = {
  interpolation: ['linear', 'smooth'],
  extrapolation: ['linear', 'nearest'],
};

export const mechanicalTableChoices = {
  interpolation: gearTableChoices.interpolation,
  extrapolation: [...gearTableChoices.extrapolation, 'outsideError'],
};

const contactFields = ['gap', 'baseRadius', 'stiffness', 'damping'];
const dogContact = ['teeth', 'backlash', 'dogStiffness', 'dogDamping', 'engagementSpeed'];

export function hasClutchFriction(type: Kind) {
  return type === 'LimitedSlipDifferential' || type === 'Synchronizer' || type === 'ForceActuatedFrictionClutch';
}

export function gearChoices(type: Kind, rule: string) {
  switch (rule) {
    case 'reverse':
      if (type === 'WormGear' || type === 'Leadscrew') return ['rightHand', 'leftHand'];
      if (type === 'RackAndPinion' || type === 'Synchronizer') return ['positiveMotion', 'negativeMotion'];
      if (type === 'Differential' || type === 'LimitedSlipDifferential') return ['crownRight', 'crownLeft'];
      break;
    case 'rackGeometry': return ['pinionRadius', 'rackTeeth'];
    case 'syncDog': return ['dogFriction', 'dogDynamic'];
    case 'syncFriction': return ['constantFriction', 'speedFriction', 'temperatureFriction'];
    case 'driveLosses': return ['lossless', 'constantEfficiency', 'temperatureEfficiency'];
    case 'driveExtrapolation': return mechanicalTableChoices.extrapolation;
    case 'gearLosses': return ['lossless', 'constantEfficiency', 'loadEfficiency'];
    case 'syncStop':
    case 'gearBacklash': return ['backlashOff', 'backlashOn'];
    case 'gearFriction': return hasClutchFriction(type) ? ['constantFriction', 'lookup'] : ['wormGeometry', 'wormEfficiencies'];
    case 'gearInterpolation': return gearTableChoices.interpolation;
    case 'gearExtrapolation': return gearTableChoices.extrapolation;
  }
}

export function activeGearParameter({ type, parameters: p }: Block, key: string) {
  if (type === 'SimpleGearWithVariableEfficiency' || hasThrustPort(type)) return true;
  if (contactFields.includes(key)) return p.backlash === 1;
  if (type === 'Synchronizer') {
    if (dogContact.includes(key)) return p.dogModel === 1;
    if (key === 'maxTorque') return p.dogModel === 0 && p.frictionModel !== 2;
    if (key === 'staticFriction') return p.frictionModel !== 2;
    if (key === 'temperature') return p.frictionModel === 2;
  }
  if (type === 'RackAndPinion') {
    if (key === 'radius') return p.parameterization === 0;
    if (key === 'pitch' || key === 'teeth') return p.parameterization === 1;
  }
  if (type === 'Leadscrew' || type === 'RackAndPinion') {
    if (key === 'powerThreshold') return p.losses !== 0;
    if (key === 'temperature') return p.losses === 2;
  }
  if (type === 'WormGear' || type === 'Leadscrew') {
    if (key === 'frictionModel') return p.losses === 1;
    if (['pressureAngle', 'halfAngle', 'leadAngle', 'friction'].includes(key)) return p.losses === 1 && p.frictionModel === 0;
    if (key === 'efficiency' || key === 'backEfficiency') return p.losses === 1 && p.frictionModel === 1;
  }
  if (['efficiency', 'smallEfficiency', 'backEfficiency', 'powerThreshold'].includes(key)) return p.losses === 1;
  if (key === 'velocityThreshold') return p.losses === 2;
  if (key === 'friction') return p.frictionModel === 0;
  if (key === 'interpolation' || key === 'extrapolation') {
    return hasClutchFriction(type) ? p.frictionModel !== 0 : p.losses === 2;
  }
  return true;
}

// Keep the clutch settings together and separate shaft drag from meshing losses.
export function gearFields(entry: Component, render: (p: Component['parameters'][number]) => string,
                           tables: string, note: string) {
  if (hasThrustPort(entry.type)) return section('editor.parameters', entry.parameters.map(render).join('') + note);
  if (entry.type === 'Synchronizer') {
    let linkage = '', cone = '', dog = '', detent = '';
    for (const parameter of entry.parameters) {
      const key = parameter.name, field = render(parameter);
      if (['peakForce', 'notchWidth', 'detentDamping', 'detentFriction', 'frictionSpeed'].includes(key)) detent += field;
      else if (['dogModel', 'maxTorque', 'dogGap', 'overlap', 'toothHeight', ...dogContact].includes(key)) dog += field;
      else if (['reverse', 'shiftDamping', 'rearStop', 'stopStiffness', 'stopDamping'].includes(key)) linkage += field;
      else cone += field;
    }
    return section('editor.gear.linkage', linkage + note)
      + section('editor.gear.cone', cone + tables)
      + section('editor.gear.detent', detent)
      + section('editor.gear.dog', dog);
  }
  let main = '', losses = '', contact = '', clutch = '', shafts = '';
  const differential = entry.type === 'LimitedSlipDifferential';
  const drive = entry.type === 'Leadscrew' || entry.type === 'RackAndPinion';
  for (const parameter of entry.parameters) {
    const key = parameter.name, field = render(parameter);
    if (['ratio', 'reverse', 'planetRatio', 'largeRatio', 'smallRatio', 'teeth', 'ringTeeth'].includes(key)
      || (drive && ['lead', 'parameterization', 'radius', 'pitch'].includes(key))) main += field;
    else if (key === 'backlash' || contactFields.includes(key)) contact += field;
    else if (key.startsWith('mu') || key.startsWith('J')) shafts += field;
    else if (differential && !['losses', 'efficiency', 'powerThreshold'].includes(key)) clutch += field;
    else losses += field;
  }
  return section('editor.parameters', main + note)
    + section('editor.gear.mesh', losses + (differential ? '' : tables))
    + (contact ? section('editor.gear.contact', contact) : '')
    + (clutch ? section('editor.gear.clutch', clutch + tables) : '')
    + (shafts ? section(drive ? 'editor.gear.viscous' : 'editor.gear.shafts', shafts) : '');
}

function validClutchFriction(parameters: Block['parameters']) {
  const { frictionModel, friction, frictionTable, staticFriction } = parameters;
  if (frictionModel === 2) return true; // The table editor checks both coefficients at each temperature.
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
  if (type === 'Synchronizer') {
    if (p.innerDiameter >= p.outerDiameter) throw new InputError('editor.invalid.coneDiameters');
    if (p.coneGap >= p.dogGap) throw new InputError('editor.invalid.syncGaps');
    if (p.overlap >= p.toothHeight) throw new InputError('editor.invalid.toothOverlap');
    if (p.backlash >= 2 * Math.PI / p.teeth) throw new InputError('editor.invalid.syncBacklash');
  }
  if (key === 'halfAngle' && p.halfAngle >= Math.PI / 2) throw new InputError('editor.invalid.threadHalfAngle');
  if (key === 'helixAngle' && Math.abs(p.helixAngle) >= Math.PI / 2) throw new InputError('editor.invalid.helixAngle');
  if (['pressureAngle', 'leadAngle', 'coneAngle'].includes(key) && p[key] >= Math.PI / 2) {
    throw new InputError('editor.invalid.wormAngle');
  }
  if (type === 'Leadscrew' && p.losses === 1 && p.frictionModel === 0
    && Math.cos(p.halfAngle) <= p.friction * Math.tan(p.leadAngle)) {
    throw new InputError('editor.invalid.screwFriction');
  }
  if (['minEfficiency', 'backEfficiency', 'smallEfficiency', 'efficiency'].includes(key)
      && !(type === 'SimpleGearWithVariableEfficiency' && key === 'efficiency') && p[key] <= 0) {
    throw new InputError('editor.invalid.positive');
  }
  if (hasClutchFriction(type) && !validClutchFriction(parameters)) {
    throw new InputError('editor.invalid.gearFriction');
  }
}
