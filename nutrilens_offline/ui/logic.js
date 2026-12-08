/** Pure client-side nutrition estimation, fuzzy lookup, label parsing, and CSV helpers. */

export const SAMPLE_FOODS = [
  {
    id: 1,
    name: "Salmon Quinoa Bowl",
    source: "USDA",
    category: "grain_protein_bowl",
    serving_g: 410,
    nutrients_per_100g: {
      calories_kcal: 137,
      protein_g: 8.8,
      carbs_g: 10.7,
      fiber_g: 2.2,
      fat_g: 6.3,
      sodium_mg: 102,
      potassium_mg: 217,
      calcium_mg: 28,
      iron_mg: 0.9,
      vitamin_c_mg: 6.8,
    },
    aliases: ["salmon bowl", "quinoa salmon salad"],
  },
  {
    id: 2,
    name: "Dal Tadka & Steamed Rice",
    source: "IFCT",
    category: "curry_rice",
    serving_g: 380,
    nutrients_per_100g: {
      calories_kcal: 124,
      protein_g: 4.6,
      carbs_g: 20.2,
      fiber_g: 2.4,
      fat_g: 2.4,
      sodium_mg: 180,
      potassium_mg: 165,
      calcium_mg: 18,
      iron_mg: 1.1,
      vitamin_c_mg: 1.4,
    },
    aliases: ["dal chawal", "dal tadka", "yellow dal rice"],
  },
  {
    id: 3,
    name: "Masala Dosa",
    source: "IFCT",
    category: "flatbread_plate",
    serving_g: 185,
    nutrients_per_100g: {
      calories_kcal: 168,
      protein_g: 3.9,
      carbs_g: 25.4,
      fiber_g: 2.5,
      fat_g: 5.6,
      sodium_mg: 260,
      potassium_mg: 195,
      calcium_mg: 22,
      iron_mg: 1.2,
      vitamin_c_mg: 4.2,
    },
    aliases: ["dosa", "crispy masala dosa"],
  },
  {
    id: 4,
    name: "Mediterranean Chickpea Salad",
    source: "USDA",
    category: "salad_bowl",
    serving_g: 320,
    nutrients_per_100g: {
      calories_kcal: 118,
      protein_g: 4.8,
      carbs_g: 13.2,
      fiber_g: 3.9,
      fat_g: 5.1,
      sodium_mg: 210,
      potassium_mg: 260,
      calcium_mg: 56,
      iron_mg: 1.5,
      vitamin_c_mg: 14.2,
    },
    aliases: ["mediterranean salad", "greek chickpea bowl"],
  },
  {
    id: 5,
    name: "Oatmeal with Mixed Berries",
    source: "USDA",
    category: "breakfast_oat_fruit",
    serving_g: 280,
    nutrients_per_100g: {
      calories_kcal: 89,
      protein_g: 3.2,
      carbs_g: 15.1,
      fiber_g: 2.8,
      fat_g: 1.8,
      sodium_mg: 24,
      potassium_mg: 132,
      calcium_mg: 28,
      iron_mg: 1.1,
      vitamin_c_mg: 8.2,
    },
    aliases: ["oatmeal & berries", "berry porridge"],
  },
  {
    id: 6,
    name: "Palak Paneer (Spinach & Cottage Cheese)",
    source: "IFCT",
    category: "curry_rice",
    serving_g: 230,
    nutrients_per_100g: {
      calories_kcal: 145,
      protein_g: 7.8,
      carbs_g: 5.2,
      fiber_g: 2.4,
      fat_g: 10.5,
      sodium_mg: 285,
      potassium_mg: 315,
      calcium_mg: 165,
      iron_mg: 2.4,
      vitamin_c_mg: 11.0,
    },
    aliases: ["palak paneer", "spinach paneer"],
  },
  {
    id: 7,
    name: "Grilled Chicken Quinoa Bowl",
    source: "USDA",
    category: "grain_protein_bowl",
    serving_g: 380,
    nutrients_per_100g: {
      calories_kcal: 142,
      protein_g: 12.4,
      carbs_g: 12.0,
      fiber_g: 2.4,
      fat_g: 4.6,
      sodium_mg: 165,
      potassium_mg: 245,
      calcium_mg: 32,
      iron_mg: 1.1,
      vitamin_c_mg: 5.5,
    },
    aliases: ["chicken bowl", "grilled chicken salad"],
  },
  {
    id: 8,
    name: "Plain Idli (Steamed Rice Lentil Cake)",
    source: "IFCT",
    category: "flatbread_plate",
    serving_g: 140,
    nutrients_per_100g: {
      calories_kcal: 136,
      protein_g: 4.4,
      carbs_g: 27.8,
      fiber_g: 1.5,
      fat_g: 0.7,
      sodium_mg: 185,
      potassium_mg: 92,
      calcium_mg: 14,
      iron_mg: 0.8,
      vitamin_c_mg: 0.0,
    },
    aliases: ["idli", "steamed idli"],
  },
  {
    id: 9,
    name: "Whole Wheat Roti / Chapati",
    source: "IFCT",
    category: "flatbread_plate",
    serving_g: 80,
    nutrients_per_100g: {
      calories_kcal: 242,
      protein_g: 8.4,
      carbs_g: 47.5,
      fiber_g: 7.2,
      fat_g: 2.1,
      sodium_mg: 195,
      potassium_mg: 198,
      calcium_mg: 24,
      iron_mg: 2.6,
      vitamin_c_mg: 0.0,
    },
    aliases: ["chapati", "roti", "phulka"],
  },
];

export const SAMPLE_MEALS = {
  "salmon-quinoa": {
    sampleId: "salmon-quinoa",
    title: "Salmon Quinoa Bowl",
    source: "USDA",
    confidenceLabel: "Moderate",
    baseGrams: 410,
    pigments: [
      { name: "Chlorophyll Green", ratio: 0.34, hex_color: "#2A6B46" },
      { name: "Carotenoid Orange", ratio: 0.28, hex_color: "#D97706" },
      { name: "Toasted Grain", ratio: 0.25, hex_color: "#B58D54" },
      { name: "Pale Dairy / Rice", ratio: 0.13, hex_color: "#D7D2C3" },
    ],
    nutrients: {
      calories: { low: 478, mid: 562, high: 652, unit: "kcal" },
      protein: { low: 30.6, mid: 36.1, high: 41.8, unit: "g" },
      carbs: { low: 37.3, mid: 43.9, high: 50.9, unit: "g" },
      fat: { low: 21.9, mid: 25.8, high: 29.9, unit: "g" },
      fiber: { low: 7.7, mid: 9.0, high: 10.4, unit: "g" },
      sodium: { low: 355, mid: 418, high: 485, unit: "mg" },
      iron: { low: 3.1, mid: 3.7, high: 4.3, unit: "mg" },
      calcium: { low: 98, mid: 115, high: 133, unit: "mg" },
      potassium: { low: 756, mid: 890, high: 1032, unit: "mg" },
      vitamin_c: { low: 23.8, mid: 27.9, high: 32.4, unit: "mg" },
    },
  },
  "dal-tadka-rice": {
    sampleId: "dal-tadka-rice",
    title: "Dal Tadka & Steamed Rice",
    source: "IFCT",
    confidenceLabel: "Moderate-High",
    baseGrams: 380,
    pigments: [
      { name: "Carotenoid Orange", ratio: 0.44, hex_color: "#D97706" },
      { name: "Pale Dairy / Rice", ratio: 0.38, hex_color: "#D7D2C3" },
      { name: "Chlorophyll Green", ratio: 0.10, hex_color: "#2A6B46" },
      { name: "Crimson Spiced", ratio: 0.08, hex_color: "#B94A2C" },
    ],
    nutrients: {
      calories: { low: 396, mid: 471, high: 546, unit: "kcal" },
      protein: { low: 14.7, mid: 17.5, high: 20.3, unit: "g" },
      carbs: { low: 64.5, mid: 76.8, high: 89.1, unit: "g" },
      fat: { low: 7.6, mid: 9.1, high: 10.6, unit: "g" },
      fiber: { low: 7.6, mid: 9.1, high: 10.6, unit: "g" },
      sodium: { low: 575, mid: 684, high: 793, unit: "mg" },
      iron: { low: 3.5, mid: 4.2, high: 4.9, unit: "mg" },
      calcium: { low: 57, mid: 68, high: 79, unit: "mg" },
      potassium: { low: 527, mid: 627, high: 727, unit: "mg" },
      vitamin_c: { low: 4.5, mid: 5.3, high: 6.2, unit: "mg" },
    },
  },
  "masala-dosa": {
    sampleId: "masala-dosa",
    title: "Masala Dosa",
    source: "IFCT",
    confidenceLabel: "Moderate",
    baseGrams: 185,
    pigments: [
      { name: "Toasted Grain", ratio: 0.56, hex_color: "#B58D54" },
      { name: "Carotenoid Orange", ratio: 0.24, hex_color: "#D97706" },
      { name: "Pale Dairy / Rice", ratio: 0.12, hex_color: "#D7D2C3" },
      { name: "Chlorophyll Green", ratio: 0.08, hex_color: "#2A6B46" },
    ],
    nutrients: {
      calories: { low: 261, mid: 311, high: 361, unit: "kcal" },
      protein: { low: 6.0, mid: 7.2, high: 8.4, unit: "g" },
      carbs: { low: 39.5, mid: 47.0, high: 54.5, unit: "g" },
      fat: { low: 8.7, mid: 10.4, high: 12.1, unit: "g" },
      fiber: { low: 3.9, mid: 4.6, high: 5.4, unit: "g" },
      sodium: { low: 404, mid: 481, high: 558, unit: "mg" },
      iron: { low: 1.8, mid: 2.2, high: 2.6, unit: "mg" },
      calcium: { low: 34, mid: 41, high: 48, unit: "mg" },
      potassium: { low: 303, mid: 361, high: 419, unit: "mg" },
      vitamin_c: { low: 6.6, mid: 7.8, high: 9.0, unit: "mg" },
    },
  },
};

export const SAMPLE_LABEL_TEXT = `Nutrition Facts
Servings Per Container 4
Serving size 1 cup (228g)
Calories 250
Total Fat 8g
Saturated Fat 3g
Cholesterol 30mg
Sodium 470mg
Total Carbohydrate 31g
Dietary Fiber 5g
Total Sugars 6g
Protein 12g
Calcium 260mg
Iron 4mg
Potassium 420mg`;

export function scaleMacroUncertainty(band, factor) {
  const safeFactor = Math.max(0.1, Number(factor) || 1);
  return {
    low: Math.round(band.low * safeFactor * 10) / 10,
    mid: Math.round(band.mid * safeFactor * 10) / 10,
    high: Math.round(band.high * safeFactor * 10) / 10,
    unit: band.unit || "",
  };
}

export function buildDemoMealEstimate(sampleId, plateDiameterCm = 26, scaleFactor = 1.0) {
  const base = SAMPLE_MEALS[sampleId] || SAMPLE_MEALS["salmon-quinoa"];
  const clampedPlate = Math.max(12, Math.min(45, Number(plateDiameterCm) || 26));
  const clampedScale = Math.max(0.25, Math.min(4.0, Number(scaleFactor) || 1));
  const combined = Math.pow(clampedPlate / 26, 1.45) * clampedScale;

  const midGrams = Math.round(base.baseGrams * combined);
  const scaledNutrients = {};
  for (const [k, band] of Object.entries(base.nutrients)) {
    scaledNutrients[k] = scaleMacroUncertainty(band, combined);
  }
  return {
    sampleId: base.sampleId,
    title: base.title,
    source: base.source,
    confidenceLabel: base.confidenceLabel,
    plateDiameterCm: clampedPlate,
    scaleFactor: clampedScale,
    portionGrams: {
      low: Math.round(midGrams * 0.84),
      mid: midGrams,
      high: Math.round(midGrams * 1.16),
      unit: "g",
    },
    pigments: base.pigments,
    nutrients: scaledNutrients,
  };
}

export function filterFoods(query, sourceFilter = "ALL") {
  const q = (query || "").trim().toLowerCase();
  const src = (sourceFilter || "ALL").toUpperCase();
  return SAMPLE_FOODS.filter((item) => {
    if (src !== "ALL" && item.source !== src) {
      return false;
    }
    if (!q) {
      return true;
    }
    if (item.name.toLowerCase().includes(q)) {
      return true;
    }
    return item.aliases.some((a) => a.toLowerCase().includes(q));
  });
}

function extractNum(text, regex) {
  const m = text.match(regex);
  return m ? Number.parseFloat(m[1]) : null;
}

export function parseNutritionTextClient(rawText) {
  const text = (rawText || "").trim();
  const servingMatch = text.match(/serving\s*size\s*[:-]?\s*([^\n\r]+)/i);
  const calories = extractNum(text, /(?:calories|energy)\s*[:-]?\s*([0-9]+(?:\.[0-9]+)?)/i);
  const fat = extractNum(text, /total\s*fat\s*[:-]?\s*([0-9]+(?:\.[0-9]+)?)\s*g/i);
  const satFat = extractNum(text, /saturated\s*fat\s*[:-]?\s*([0-9]+(?:\.[0-9]+)?)\s*g/i);
  const sodium = extractNum(text, /sodium\s*[:-]?\s*([0-9]+(?:\.[0-9]+)?)\s*mg/i);
  const carbs = extractNum(text, /(?:total\s*)?carbohydrates?\s*[:-]?\s*([0-9]+(?:\.[0-9]+)?)\s*g/i);
  const fiber = extractNum(text, /(?:dietary\s*)?fiber\s*[:-]?\s*([0-9]+(?:\.[0-9]+)?)\s*g/i);
  const sugars = extractNum(text, /total\s*sugars\s*[:-]?\s*([0-9]+(?:\.[0-9]+)?)\s*g/i);
  const protein = extractNum(text, /protein\s*[:-]?\s*([0-9]+(?:\.[0-9]+)?)\s*g/i);
  const calcium = extractNum(text, /calcium\s*[:-]?\s*([0-9]+(?:\.[0-9]+)?)\s*mg/i);
  const iron = extractNum(text, /iron\s*[:-]?\s*([0-9]+(?:\.[0-9]+)?)\s*mg/i);
  const potassium = extractNum(text, /potassium\s*[:-]?\s*([0-9]+(?:\.[0-9]+)?)\s*mg/i);

  const warnings = [];
  let atwaterExpected = null;
  if (fat !== null || carbs !== null || protein !== null) {
    const f = fat || 0;
    const c = carbs || 0;
    const p = protein || 0;
    const fib = Math.min(c, fiber || 0);
    atwaterExpected = Math.round(4 * p + 4 * Math.max(0, c - 0.5 * fib) + 9 * f);
    if (calories !== null) {
      const tol = Math.max(35, 0.22 * Math.max(calories, atwaterExpected));
      if (Math.abs(calories - atwaterExpected) > tol) {
        warnings.push(
          `Advisory Atwater check: label=${calories} kcal vs macro estimate ~${atwaterExpected} kcal.`
        );
      }
    }
  }

  return {
    ocr_engine: "client-text",
    serving_size: servingMatch ? servingMatch[1].trim() : null,
    calories_kcal: calories,
    total_fat_g: fat,
    saturated_fat_g: satFat,
    sodium_mg: sodium,
    total_carbs_g: carbs,
    dietary_fiber_g: fiber,
    total_sugars_g: sugars,
    protein_g: protein,
    calcium_mg: calcium,
    iron_mg: iron,
    potassium_mg: potassium,
    atwater_expected_kcal: atwaterExpected,
    warnings,
  };
}

export function escapeCsvCell(value) {
  const text = value === null || value === undefined ? "" : String(value);
  const trimmed = text.replace(/^ +/, "");
  if (/^[=+\-@\t\r]/.test(text) || /^[=+\-@\t\r]/.test(trimmed)) {
    return `'${text}`;
  }
  return text;
}
