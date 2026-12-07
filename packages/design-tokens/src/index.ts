import tokens from "./tokens.json";

export const designTokens = tokens;

export const colors = {
  bgCanvas: tokens.colors.bgCanvas.hex,
  bgSurface: tokens.colors.bgSurface.hex,
  bgElevated: tokens.colors.bgElevated.hex,
  borderHairline: tokens.colors.borderHairline.hex,
  textPrimary: tokens.colors.textPrimary.hex,
  textSecondary: tokens.colors.textSecondary.hex,
  accentBurgundy: tokens.colors.accentBurgundy.hex,
  accentChampagne: tokens.colors.accentChampagne.hex,
  semanticValue: tokens.colors.semanticValue.hex,
  semanticCaution: tokens.colors.semanticCaution.hex,
} as const;

export const typography = tokens.typography;
export const elevation = tokens.elevation;
export const radii = tokens.radii;
export const motion = tokens.motion;
