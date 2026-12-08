import assert from "node:assert/strict";
import test from "node:test";

import {
  SAMPLE_FOODS,
  SAMPLE_MEALS,
  buildDemoMealEstimate,
  escapeCsvCell,
  filterFoods,
  parseNutritionTextClient,
  scaleMacroUncertainty,
} from "../../nutrilens_offline/ui/logic.js";

test("scaleMacroUncertainty scales values and preserves low < mid < high", () => {
  const res = scaleMacroUncertainty({ low: 400, mid: 480, high: 560 }, 1.25);
  assert.equal(res.low, 500);
  assert.equal(res.mid, 600);
  assert.equal(res.high, 700);
  assert.ok(res.low < res.mid && res.mid < res.high);
});

test("buildDemoMealEstimate scales by plate diameter and scale factor", () => {
  const base = buildDemoMealEstimate("salmon-quinoa", 26, 1.0);
  const large = buildDemoMealEstimate("salmon-quinoa", 32, 1.5);
  assert.equal(base.sampleId, "salmon-quinoa");
  assert.ok(large.nutrients.calories.mid > base.nutrients.calories.mid);
  assert.ok(SAMPLE_MEALS["masala-dosa"].nutrients.calories.mid > 0);
});

test("filterFoods searches embedded USDA and IFCT samples", () => {
  const dal = filterFoods("dal", "ALL");
  assert.ok(dal.length >= 1);
  assert.ok(dal[0].name.toLowerCase().includes("dal"));

  const usdaOnly = filterFoods("", "USDA");
  assert.ok(usdaOnly.every((item) => item.source === "USDA"));
  assert.ok(SAMPLE_FOODS.length >= 8);
});

test("parseNutritionTextClient extracts key nutrients and flags Atwater delta", () => {
  const parsed = parseNutritionTextClient(
    "Calories 250\nTotal Fat 8g\nTotal Carbohydrate 31g\nProtein 12g\nSodium 470mg"
  );
  assert.equal(parsed.calories_kcal, 250);
  assert.equal(parsed.protein_g, 12);
  assert.equal(parsed.sodium_mg, 470);
  assert.equal(parsed.atwater_expected_kcal, 244);

  const mismatch = parseNutritionTextClient("Calories 40\nTotal Fat 20g\nTotal Carbohydrate 30g\nProtein 15g");
  assert.equal(mismatch.calories_kcal, 40);
  assert.ok(mismatch.warnings.some((w) => w.toLowerCase().includes("atwater")));
});

test("escapeCsvCell neutralizes spreadsheet formula prefixes", () => {
  assert.equal(escapeCsvCell("=1+1"), "'=1+1");
  assert.equal(escapeCsvCell(" +SUM(A1)"), "' +SUM(A1)");
  assert.equal(escapeCsvCell("Idli Sambar"), "Idli Sambar");
});
