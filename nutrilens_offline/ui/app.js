import {
  SAMPLE_LABEL_TEXT,
  buildDemoMealEstimate,
  escapeCsvCell,
  filterFoods,
  parseNutritionTextClient,
} from "./logic.js";

const VIEW_TITLES = {
  "meal-analyzer": "Photo Meal Analyzer",
  "label-ocr": "Nutrition Label OCR",
  "food-lookup": "USDA / IFCT Reference Lookup",
  "daily-log": "Daily Meal Log & Export",
};

const isLiveServer = (() => {
  const meta = document.querySelector('meta[name="nutrilens-live"]');
  const params = new URLSearchParams(window.location.search);
  return (meta && meta.getAttribute("content") === "1") || params.get("live") === "1";
})();

const state = {
  sampleMealId: "salmon-quinoa",
  mealType: "lunch",
  mealImageB64: null,
  labelImageB64: null,
  currentEstimate: null,
  currentLabel: null,
  localMeals: [],
  nextLocalId: 1,
};

function showToast(id, msg) {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = msg;
  el.hidden = false;
  setTimeout(() => {
    el.hidden = true;
  }, 3200);
}

function drawSampleMealCanvas(sampleId) {
  const canvas = document.getElementById("meal-preview-canvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const w = canvas.width;
  const h = canvas.height;
  ctx.fillStyle = "#eef0eb";
  ctx.fillRect(0, 0, w, h);

  ctx.fillStyle = "#ffffff";
  ctx.strokeStyle = "#cfd5cf";
  ctx.lineWidth = 6;
  ctx.beginPath();
  ctx.arc(w / 2, h / 2, 138, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();

  if (sampleId === "dal-tadka-rice") {
    ctx.fillStyle = "#e7a03c";
    ctx.beginPath();
    ctx.arc(w / 2 - 42, h / 2 - 12, 72, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "#f4f0e4";
    ctx.beginPath();
    ctx.arc(w / 2 + 54, h / 2 + 18, 66, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "#2a6b46";
    ctx.beginPath();
    ctx.arc(w / 2 - 36, h / 2 - 22, 16, 0, Math.PI * 2);
    ctx.fill();
  } else if (sampleId === "masala-dosa") {
    ctx.fillStyle = "#c9974c";
    ctx.beginPath();
    ctx.ellipse(w / 2, h / 2, 110, 48, -0.2, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "#d97706";
    ctx.beginPath();
    ctx.arc(w / 2 - 68, h / 2 + 64, 28, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "#f1efe7";
    ctx.beginPath();
    ctx.arc(w / 2 + 4, h / 2 + 68, 24, 0, Math.PI * 2);
    ctx.fill();
  } else {
    ctx.fillStyle = "#338452";
    ctx.beginPath();
    ctx.arc(w / 2 - 52, h / 2 - 26, 62, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "#e08749";
    ctx.beginPath();
    ctx.arc(w / 2 + 48, h / 2 - 18, 52, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "#dfd5ba";
    ctx.beginPath();
    ctx.arc(w / 2, h / 2 + 52, 58, 0, Math.PI * 2);
    ctx.fill();
  }
}

function drawSampleLabelCanvas() {
  const canvas = document.getElementById("label-preview-canvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.strokeStyle = "#1d221f";
  ctx.lineWidth = 3;
  ctx.strokeRect(18, 14, canvas.width - 36, canvas.height - 28);
  ctx.fillStyle = "#1d221f";
  ctx.font = "bold 24px sans-serif";
  ctx.fillText("Nutrition Facts", 34, 48);
  ctx.fillRect(34, 58, canvas.width - 68, 6);
  ctx.font = "16px sans-serif";
  ctx.fillText("Serving size 1 cup (228g)", 34, 84);
  ctx.font = "bold 22px sans-serif";
  ctx.fillText("Calories  250", 34, 118);
  ctx.fillRect(34, 130, canvas.width - 68, 4);
  ctx.font = "15px sans-serif";
  ctx.fillText("Total Fat 8g    |   Sodium 470mg", 34, 160);
  ctx.fillText("Total Carbohydrate 31g   |   Fiber 5g", 34, 190);
  ctx.fillText("Total Sugars 6g   |   Protein 12g", 34, 220);
  ctx.fillText("Calcium 260mg  •  Iron 4mg  •  Potassium 420mg", 34, 252);
}

function renderMealEstimate(est) {
  state.currentEstimate = est;
  const kcal = est.nutrients.calories;
  const grams = est.portionGrams || est.portion_grams;
  document.getElementById("meal-match-subtitle").textContent =
    `Matched profile: ${est.title || est.matched_food.name} (${est.source || est.matched_food.source})`;
  document.getElementById("meal-confidence-pill").textContent =
    `Confidence: ${est.confidenceLabel || est.confidence_label}`;

  document.getElementById("kcal-low").textContent = `${Math.round(kcal.low)} kcal`;
  document.getElementById("kcal-mid").textContent = `${Math.round(kcal.mid)} kcal`;
  document.getElementById("kcal-high").textContent = `${Math.round(kcal.high)} kcal`;
  document.getElementById("grams-low").textContent = `${Math.round(grams.low)} g`;
  document.getElementById("grams-mid").textContent = `${Math.round(grams.mid)} g`;
  document.getElementById("grams-high").textContent = `${Math.round(grams.high)} g`;

  const macroSpecs = [
    { key: "protein", label: "Protein", dv: 50, cls: "" },
    { key: "carbs", label: "Carbohydrates", dv: 275, cls: "teal" },
    { key: "fat", label: "Total Fat", dv: 78, cls: "amber" },
    { key: "fiber", label: "Dietary Fiber", dv: 28, cls: "" },
  ];
  const macroEl = document.getElementById("macro-bars");
  macroEl.replaceChildren();
  for (const spec of macroSpecs) {
    const val = est.nutrients[spec.key];
    const pct = Math.min(100, Math.round((val.mid / spec.dv) * 100));
    const wrap = document.createElement("div");

    const rowHead = document.createElement("div");
    rowHead.className = "macro-row-head";
    const lblSpan = document.createElement("span");
    lblSpan.textContent = spec.label;
    const numsSpan = document.createElement("span");
    numsSpan.className = "macro-nums";
    numsSpan.textContent = `${val.mid.toFixed(1)} g (${val.low.toFixed(0)}–${val.high.toFixed(0)} g) • ${pct}% DV`;
    rowHead.append(lblSpan, numsSpan);

    const meter = document.createElement("div");
    meter.className = "meter";
    const bar = document.createElement("div");
    bar.className = `meter-bar ${spec.cls}`.trim();
    bar.style.width = `${pct}%`;
    meter.appendChild(bar);

    wrap.append(rowHead, meter);
    macroEl.appendChild(wrap);
  }

  const microSpecs = [
    { key: "sodium", label: "Sodium" },
    { key: "iron", label: "Iron" },
    { key: "calcium", label: "Calcium" },
    { key: "potassium", label: "Potassium" },
    { key: "vitamin_c", label: "Vitamin C" },
  ];
  const microEl = document.getElementById("micro-grid");
  microEl.replaceChildren();
  for (const spec of microSpecs) {
    const val = est.nutrients[spec.key];
    const card = document.createElement("div");
    card.className = "micro-card";
    const nameSpan = document.createElement("span");
    nameSpan.className = "micro-name";
    nameSpan.textContent = spec.label;
    const valSpan = document.createElement("span");
    valSpan.className = "micro-val";
    valSpan.textContent = `${val.mid.toFixed(1)} mg`;
    card.append(nameSpan, valSpan);
    microEl.appendChild(card);
  }

  const pigments = est.pigments || (est.photo_analysis && est.photo_analysis.pigment_clusters) || [];
  const pigEl = document.getElementById("pigment-pills");
  pigEl.replaceChildren();
  if (!pigments.length) {
    const emptyPill = document.createElement("span");
    emptyPill.className = "pill";
    emptyPill.textContent = "Hint-only mode (attach photo for pixel pigment analysis)";
    pigEl.appendChild(emptyPill);
  } else {
    for (const pig of pigments) {
      const pill = document.createElement("span");
      pill.className = "pigment-pill";
      const dot = document.createElement("span");
      dot.className = "swatch";
      dot.style.background = pig.hex_color;
      const txt = document.createElement("span");
      txt.textContent = `${pig.name} ${Math.round(pig.ratio * 100)}%`;
      pill.append(dot, txt);
      pigEl.appendChild(pill);
    }
  }
}

async function runMealAnalysis() {
  const plateCm = Number(document.getElementById("plate-cm-slider").value);
  const scale = Number(document.getElementById("scale-factor-slider").value);
  const hint = document.getElementById("dish-hint-input").value.trim();

  if (isLiveServer) {
    try {
      const canvas = document.getElementById("meal-preview-canvas");
      const imagePayload =
        state.mealImageB64 || (canvas ? canvas.toDataURL("image/png") : null);
      const resp = await fetch("/api/analyze-meal", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          image_b64: imagePayload,
          dish_hint: hint || state.sampleMealId.replace(/-/g, " "),
          plate_diameter_cm: plateCm,
          scale_factor: scale,
          meal_type: state.mealType,
        }),
      });
      if (resp.ok) {
        const data = await resp.json();
        renderMealEstimate(data);
        return;
      }
    } catch {
      // Fall back cleanly if server temporarily unavailable
    }
  }
  const demo = buildDemoMealEstimate(state.sampleMealId, plateCm, scale);
  renderMealEstimate(demo);
}

function renderLabelResult(res) {
  state.currentLabel = res;
  document.getElementById("label-engine-pill").textContent = `Engine: ${res.ocr_engine || "client"}`;
  document.getElementById("lbl-serving").textContent = res.serving_size || "—";
  document.getElementById("lbl-calories").textContent =
    res.calories_kcal !== null ? `${res.calories_kcal} kcal` : "—";
  document.getElementById("lbl-fat").textContent =
    res.total_fat_g !== null ? `${res.total_fat_g} g` : "—";
  document.getElementById("lbl-sat-fat").textContent =
    res.saturated_fat_g !== null ? `${res.saturated_fat_g} g` : "—";
  document.getElementById("lbl-sodium").textContent =
    res.sodium_mg !== null ? `${res.sodium_mg} mg` : "—";
  document.getElementById("lbl-carbs").textContent =
    res.total_carbs_g !== null ? `${res.total_carbs_g} g` : "—";
  document.getElementById("lbl-fiber").textContent =
    res.dietary_fiber_g !== null ? `${res.dietary_fiber_g} g` : "—";
  document.getElementById("lbl-sugars").textContent =
    res.total_sugars_g !== null ? `${res.total_sugars_g} g` : "—";
  document.getElementById("lbl-protein").textContent =
    res.protein_g !== null ? `${res.protein_g} g` : "—";
  document.getElementById("lbl-micros").textContent =
    `${res.calcium_mg ?? 0} / ${res.iron_mg ?? 0} / ${res.potassium_mg ?? 0} mg`;

  const warnBox = document.getElementById("atwater-warning-box");
  if (res.warnings && res.warnings.length > 0) {
    warnBox.textContent = res.warnings.join(" ");
    warnBox.hidden = false;
  } else {
    warnBox.hidden = true;
  }
}

async function runLabelScan() {
  const rawText = document.getElementById("label-raw-text").value;
  const engine = document.getElementById("ocr-engine-select").value;
  if (isLiveServer) {
    try {
      const resp = await fetch("/api/scan-label", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          image_b64: state.labelImageB64,
          raw_text: state.labelImageB64 ? null : rawText,
          ocr_engine: engine,
        }),
      });
      if (resp.ok) {
        const data = await resp.json();
        if (data.raw_text && state.labelImageB64) {
          document.getElementById("label-raw-text").value = data.raw_text;
        }
        renderLabelResult(data);
        return;
      }
    } catch {
      // fallback to client parser
    }
  }
  renderLabelResult(parseNutritionTextClient(rawText));
}

async function refreshFoodTable() {
  const q = document.getElementById("food-search-input").value;
  const src = document.getElementById("food-source-select").value;
  let items = [];
  if (isLiveServer) {
    try {
      const url = `/api/foods?q=${encodeURIComponent(q)}&source=${encodeURIComponent(src === "ALL" ? "" : src)}`;
      const resp = await fetch(url);
      if (resp.ok) {
        const data = await resp.json();
        items = (data.matches || []).map((m) => m.item);
      }
    } catch {
      items = [];
    }
  }
  if (!items.length && !isLiveServer) {
    items = filterFoods(q, src);
  }
  document.getElementById("db-count-pill").textContent = `${items.length} item(s)`;
  const tbody = document.getElementById("food-table-body");
  tbody.replaceChildren();
  for (const item of items) {
    const n = item.nutrients_per_100g;
    const tr = document.createElement("tr");

    const tdName = document.createElement("td");
    const strongName = document.createElement("strong");
    strongName.textContent = item.name;
    tdName.appendChild(strongName);

    const tdSrc = document.createElement("td");
    const srcPill = document.createElement("span");
    srcPill.className = "pill";
    srcPill.textContent = item.source;
    tdSrc.appendChild(srcPill);

    const cells = [
      `${item.serving_g} g`,
      `${n.calories_kcal} kcal`,
      `${n.protein_g} g`,
      `${n.carbs_g} g`,
      `${n.fiber_g} g`,
      `${n.fat_g} g`,
    ];
    tr.append(tdName, tdSrc);
    for (const val of cells) {
      const td = document.createElement("td");
      td.textContent = val;
      tr.appendChild(td);
    }
    const tdAct = document.createElement("td");
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn btn-sm";
    btn.textContent = "+ Log";
    btn.addEventListener("click", () => {
      const scale = item.serving_g / 100;
      logEntry({
        food_name: item.name,
        source: item.source,
        grams: item.serving_g,
        calories_mid: Math.round(n.calories_kcal * scale),
        protein_g: Number((n.protein_g * scale).toFixed(1)),
        carbs_g: Number((n.carbs_g * scale).toFixed(1)),
        fiber_g: Number((n.fiber_g * scale).toFixed(1)),
        fat_g: Number((n.fat_g * scale).toFixed(1)),
        sodium_mg: Math.round(n.sodium_mg * scale),
        potassium_mg: Math.round(n.potassium_mg * scale),
        calcium_mg: Math.round(n.calcium_mg * scale),
        iron_mg: Number((n.iron_mg * scale).toFixed(1)),
        meal_type: state.mealType,
      });
      showToast("lookup-log-toast", `Logged ${item.name} (${item.serving_g}g) to diary.`);
    });
    tdAct.appendChild(btn);
    tr.appendChild(tdAct);
    tbody.appendChild(tr);
  }
}

async function logEntry(entry) {
  if (isLiveServer) {
    try {
      const resp = await fetch("/api/meals", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(entry),
      });
      if (resp.ok) {
        await refreshMealLog();
        return;
      }
    } catch {
      // fall through to local session state
    }
  }
  const cMid = Number(entry.calories_mid || 0);
  state.localMeals.unshift({
    id: state.nextLocalId++,
    ...entry,
    calories_low: entry.calories_low ?? Math.round(cMid * 0.84),
    calories_high: entry.calories_high ?? Math.round(cMid * 1.16),
  });
  await refreshMealLog();
}

async function refreshMealLog() {
  let entries = state.localMeals;
  if (isLiveServer) {
    try {
      const resp = await fetch("/api/meals");
      if (resp.ok) {
        const data = await resp.json();
        entries = data.entries || [];
      }
    } catch {
      entries = state.localMeals;
    }
  }

  let cLow = 0;
  let cMid = 0;
  let cHigh = 0;
  let prot = 0;
  let carb = 0;
  let fat = 0;
  let fib = 0;
  let sod = 0;
  let pot = 0;
  let iron = 0;
  let calc = 0;

  for (const e of entries) {
    cLow += e.calories_low;
    cMid += e.calories_mid;
    cHigh += e.calories_high;
    prot += e.protein_g;
    carb += e.carbs_g;
    fat += e.fat_g;
    fib += e.fiber_g;
    sod += e.sodium_mg;
    pot += e.potassium_mg;
    iron += e.iron_mg;
    calc += e.calcium_mg;
  }

  document.getElementById("summary-kcal-range").textContent =
    entries.length ? `${Math.round(cLow)}–${Math.round(cHigh)} kcal (mid ${Math.round(cMid)})` : "0 kcal";
  document.getElementById("summary-meal-count").textContent = `${entries.length} meal(s) logged`;
  document.getElementById("summary-macros").textContent =
    `${prot.toFixed(0)}g / ${carb.toFixed(0)}g / ${fat.toFixed(0)}g`;
  document.getElementById("summary-fiber").textContent = `Fiber: ${fib.toFixed(1)} g`;
  document.getElementById("summary-electrolytes").textContent =
    `${Math.round(sod)} / ${Math.round(pot)} mg`;
  document.getElementById("summary-micros").textContent =
    `Fe ${iron.toFixed(1)} mg • Ca ${Math.round(calc)} mg`;

  const tbody = document.getElementById("meal-log-body");
  tbody.replaceChildren();
  if (!entries.length) {
    const emptyTr = document.createElement("tr");
    const emptyTd = document.createElement("td");
    emptyTd.colSpan = 9;
    emptyTd.style.color = "var(--ink-muted)";
    emptyTd.textContent = "No meals logged yet. Analyze a meal or scan a label to log entries.";
    emptyTr.appendChild(emptyTd);
    tbody.appendChild(emptyTr);
    return;
  }
  for (const e of entries) {
    const tr = document.createElement("tr");
    const tdType = document.createElement("td");
    tdType.textContent = e.meal_type;

    const tdFood = document.createElement("td");
    const strongFood = document.createElement("strong");
    strongFood.textContent = e.food_name;
    tdFood.appendChild(strongFood);

    const tdSource = document.createElement("td");
    const srcPill = document.createElement("span");
    srcPill.className = "pill";
    srcPill.textContent = e.source;
    tdSource.appendChild(srcPill);

    const vals = [
      `${Math.round(e.grams)} g`,
      `${Math.round(e.calories_mid)} kcal (${Math.round(e.calories_low)}–${Math.round(e.calories_high)})`,
      `${e.protein_g.toFixed(1)} g`,
      `${e.carbs_g.toFixed(1)} g`,
      `${e.fat_g.toFixed(1)} g`,
    ];
    tr.append(tdType, tdFood, tdSource);
    for (const val of vals) {
      const td = document.createElement("td");
      td.textContent = val;
      tr.appendChild(td);
    }
    const tdRm = document.createElement("td");
    const rmBtn = document.createElement("button");
    rmBtn.type = "button";
    rmBtn.className = "btn btn-sm";
    rmBtn.textContent = "Remove";
    rmBtn.addEventListener("click", async () => {
      if (isLiveServer) {
        await fetch(`/api/meals/${e.id}`, { method: "DELETE" });
      } else {
        state.localMeals = state.localMeals.filter((x) => x.id !== e.id);
      }
      await refreshMealLog();
    });
    tdRm.appendChild(rmBtn);
    tr.appendChild(tdRm);
    tbody.appendChild(tr);
  }
}

function downloadBlob(filename, mime, content) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function switchTab(targetView) {
  const tabs = document.querySelectorAll('[role="tab"][data-view-target]');
  const panels = document.querySelectorAll("[data-view-panel]");
  tabs.forEach((tab) => {
    const active = tab.getAttribute("data-view-target") === targetView;
    tab.setAttribute("aria-selected", active ? "true" : "false");
  });
  panels.forEach((panel) => {
    panel.hidden = panel.getAttribute("data-view-panel") !== targetView;
  });
  const titleEl = document.getElementById("active-view-title");
  if (titleEl && VIEW_TITLES[targetView]) {
    titleEl.textContent = VIEW_TITLES[targetView];
  }
}

function wireEvents() {
  document.querySelectorAll('[role="tab"][data-view-target]').forEach((btn) => {
    btn.addEventListener("click", () => {
      switchTab(btn.getAttribute("data-view-target"));
    });
  });

  document.querySelectorAll("[data-sample-meal]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("[data-sample-meal]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.sampleMealId = btn.getAttribute("data-sample-meal");
      state.mealImageB64 = null;
      document.getElementById("dish-hint-input").value = btn.textContent.trim();
      document.getElementById("meal-filename").textContent = `${state.sampleMealId}.png`;
      drawSampleMealCanvas(state.sampleMealId);
      runMealAnalysis();
    });
  });

  document.querySelectorAll("[data-meal-type]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("[data-meal-type]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.mealType = btn.getAttribute("data-meal-type");
    });
  });

  document.getElementById("plate-cm-slider").addEventListener("input", (ev) => {
    document.getElementById("plate-cm-value").textContent = `${ev.target.value} cm`;
  });
  document.getElementById("scale-factor-slider").addEventListener("input", (ev) => {
    document.getElementById("scale-factor-value").textContent = `${Number(ev.target.value).toFixed(1)}x`;
  });

  document.getElementById("meal-file-input").addEventListener("change", (ev) => {
    const file = ev.target.files && ev.target.files[0];
    if (!file) return;
    document.getElementById("meal-filename").textContent = file.name;
    const reader = new FileReader();
    reader.onload = () => {
      state.mealImageB64 = String(reader.result || "");
      const img = new window.Image();
      img.onload = () => {
        const canvas = document.getElementById("meal-preview-canvas");
        const ctx = canvas.getContext("2d");
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
      };
      img.src = state.mealImageB64;
    };
    reader.readAsDataURL(file);
  });

  document.getElementById("label-file-input").addEventListener("change", (ev) => {
    const file = ev.target.files && ev.target.files[0];
    if (!file) return;
    document.getElementById("label-filename").textContent = file.name;
    const reader = new FileReader();
    reader.onload = () => {
      state.labelImageB64 = String(reader.result || "");
      const img = new window.Image();
      img.onload = () => {
        const canvas = document.getElementById("label-preview-canvas");
        const ctx = canvas.getContext("2d");
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
      };
      img.src = state.labelImageB64;
    };
    reader.readAsDataURL(file);
  });

  document.getElementById("analyze-meal-btn").addEventListener("click", runMealAnalysis);
  document.getElementById("scan-label-btn").addEventListener("click", runLabelScan);

  document.getElementById("load-sample-label-btn").addEventListener("click", () => {
    state.labelImageB64 = null;
    document.getElementById("label-filename").textContent = "sample_nutrition_label.png";
    document.getElementById("label-raw-text").value = SAMPLE_LABEL_TEXT;
    drawSampleLabelCanvas();
    runLabelScan();
  });

  document.getElementById("log-meal-btn").addEventListener("click", async () => {
    const est = state.currentEstimate;
    if (!est) return;
    const name = est.title || est.matched_food.name;
    const source = est.source || est.matched_food.source;
    const grams = (est.portionGrams || est.portion_grams).mid;
    await logEntry({
      food_name: name,
      source,
      grams,
      calories_low: est.nutrients.calories.low,
      calories_mid: est.nutrients.calories.mid,
      calories_high: est.nutrients.calories.high,
      protein_g: est.nutrients.protein.mid,
      carbs_g: est.nutrients.carbs.mid,
      fiber_g: est.nutrients.fiber.mid,
      fat_g: est.nutrients.fat.mid,
      sodium_mg: est.nutrients.sodium.mid,
      potassium_mg: est.nutrients.potassium.mid,
      calcium_mg: est.nutrients.calcium.mid,
      iron_mg: est.nutrients.iron.mid,
      vitamin_c_mg: est.nutrients.vitamin_c.mid,
      meal_type: state.mealType,
    });
    showToast("meal-log-toast", `Logged ${name} (${Math.round(grams)} g) to daily diary.`);
  });

  document.getElementById("log-label-btn").addEventListener("click", async () => {
    const lbl = state.currentLabel;
    if (!lbl) return;
    const cal = lbl.calories_kcal || lbl.atwater_expected_kcal || 0;
    await logEntry({
      food_name: lbl.serving_size ? `Label (${lbl.serving_size})` : "Scanned Nutrition Label",
      source: "LABEL",
      grams: 100,
      calories_mid: cal,
      calories_low: Math.round(cal * 0.92),
      calories_high: Math.round(cal * 1.08),
      protein_g: lbl.protein_g || 0,
      carbs_g: lbl.total_carbs_g || 0,
      fiber_g: lbl.dietary_fiber_g || 0,
      fat_g: lbl.total_fat_g || 0,
      sodium_mg: lbl.sodium_mg || 0,
      potassium_mg: lbl.potassium_mg || 0,
      calcium_mg: lbl.calcium_mg || 0,
      iron_mg: lbl.iron_mg || 0,
      meal_type: state.mealType,
    });
    showToast("label-log-toast", `Logged scanned nutrition label (${cal} kcal) to diary.`);
  });

  document.getElementById("food-search-input").addEventListener("input", refreshFoodTable);
  document.getElementById("food-source-select").addEventListener("change", refreshFoodTable);

  document.getElementById("export-csv-btn").addEventListener("click", async () => {
    if (isLiveServer) {
      const resp = await fetch("/api/export?format=csv");
      if (resp.ok) {
        downloadBlob("nutrilens_meals.csv", "text/csv;charset=utf-8", await resp.text());
        return;
      }
    }
    const header = "id,meal_type,food_name,source,grams,calories_mid,protein_g,carbs_g,fat_g\n";
    const rows = state.localMeals.map((m) =>
      [
        m.id,
        escapeCsvCell(m.meal_type),
        escapeCsvCell(m.food_name),
        escapeCsvCell(m.source),
        m.grams,
        m.calories_mid,
        m.protein_g,
        m.carbs_g,
        m.fat_g,
      ].join(",")
    );
    downloadBlob("nutrilens_meals.csv", "text/csv;charset=utf-8", header + rows.join("\n"));
  });

  document.getElementById("export-json-btn").addEventListener("click", async () => {
    if (isLiveServer) {
      const resp = await fetch("/api/export?format=json");
      if (resp.ok) {
        downloadBlob("nutrilens_summary.json", "application/json;charset=utf-8", await resp.text());
        return;
      }
    }
    downloadBlob(
      "nutrilens_summary.json",
      "application/json;charset=utf-8",
      JSON.stringify({ entries: state.localMeals }, null, 2)
    );
  });
}

async function init() {
  document.getElementById("label-raw-text").value = SAMPLE_LABEL_TEXT;
  drawSampleMealCanvas(state.sampleMealId);
  drawSampleLabelCanvas();
  wireEvents();

  if (isLiveServer) {
    document.getElementById("runtime-status-text").textContent = "Live Local API • SQLite Ready";
  } else {
    document.getElementById("runtime-status-text").textContent = "100% Offline • Static Preview";
  }

  await runMealAnalysis();
  await runLabelScan();
  await refreshFoodTable();
  await refreshMealLog();
}

init();
