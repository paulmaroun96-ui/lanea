# -*- coding: utf-8 -*-
"""Headless regression: run the app's real JS logic in QuickJS with DOM stubs.
   Model: HOME IS THE WAREHOUSE - purchases land at Home, stock is distributed
   from Home to resellers, Global stock = Home + resellers."""
import io, json, os, re, sys, quickjs

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # the lanea-app folder
html = open(base + r"\index.html", encoding="utf-8").read()
app_js = re.findall(r"<script>(.*?)</script>", html, re.S)[0]
data_js = open(base + r"\invoices-data.js", encoding="utf-8").read()

stubs = r"""
globalThis.window = globalThis;
globalThis.setTimeout = (fn) => { if (typeof fn === "function") fn(); return 0; };
globalThis.clearTimeout = () => {};
globalThis.clearTimeout = () => {};
const __store = {};
globalThis.localStorage = {
  getItem: k => (k in __store ? __store[k] : null),
  setItem: (k, v) => { __store[k] = String(v); },
  removeItem: k => { delete __store[k]; },
  clear: () => { for (const k in __store) delete __store[k]; },
};
let __uid = 0;
globalThis.crypto = { randomUUID: () => "id-" + (++__uid) };
globalThis.Intl = { NumberFormat: function () { return { format: v => Number(v).toFixed(2) }; } };
globalThis.confirm = () => true;
globalThis.alert = m => { globalThis.__alerts = (globalThis.__alerts || []); __alerts.push(String(m)); };
globalThis.prompt = () => null;
function makeEl() {
  const t = { value: "", innerHTML: "", textContent: "", disabled: false,
    style: {}, dataset: {},
    classList: { add(){}, remove(){}, toggle(){}, contains(){ return false; } } };
  return new Proxy(t, {
    get(o, p) {
      if (p in o) return o[p];
      if (p === "querySelectorAll") return () => [];
      if (p === "querySelector") return () => null;
      if (typeof p === "string") return function () { return undefined; };
      return undefined;
    },
    set(o, p, v) { o[p] = v; return true; },
  });
}
const __els = {};
globalThis.document = {
  getElementById: id => (__els[id] ??= makeEl()),
  querySelectorAll: () => [],
  querySelector: () => null,
  createElement: () => makeEl(),
  addEventListener: () => {},
  head: makeEl(),
};
"""

test_js = r"""
globalThis.__RESULTS = [];
const ck = (n, c, d) => __RESULTS.push((c ? "PASS " : "FAIL ") + n + (d ? " -- " + d : ""));
(async () => {
  try {
    await importInvoices();
    ck("import 119 products / 300 lines", state.products.length === 119 && state.purchases.length === 300);
    const serum = state.products.find(p => p.ref === "SERUM30");
    await setInitial(serum.id, "initial_qty", "12");
    ck("initial stock adds (120+12=132)", productCalc(serum).stock === 132, "stock=" + productCalc(serum).stock);
    await resetInitials();
    ck("resetInitials -> 120, all zero", productCalc(serum).stock === 120 && state.products.every(p => Number(p.initial_qty || 0) === 0));

    globalThis.niceConfirm = async () => true;
    // ===== Book1 FULL import: sales + gifts history, then counts snapped =====
    await importBook1History();
    const home = state.pos.find(x => x.name === "Home");
    const teta = state.pos.find(x => x.name === "Teta");
    const pharma = state.pos.find(x => x.name === "Pharma St.Rita");
    ck("Home/Teta/Pharma POS auto-created", !!home && !!teta && !!pharma && state.pos.length === 3);
    const impSales = state.sales.filter(s => s.date === "2026-09-12");
    const impU = impSales.reduce((a, s) => a + Number(s.qty), 0);
    const impRev = impSales.reduce((a, s) => a + Number(s.qty) * Number(s.price_per_unit), 0);
    ck("Book1 sales imported: 225 units / $6281 (priceFor auto-defaults since v74)", impU === 225 && Math.round(impRev) === 6281, impU + " units / $" + impRev);
    const impGifts = state.gifts.filter(g => g.date === "2026-09-12");
    ck("Book1 gifts imported: 14 units, all from Home", impGifts.reduce((a, g) => a + Number(g.qty), 0) === 14 && impGifts.every(g => !g.pos_id));
    const sumAt = posId => state.products.reduce((a, p) => a + posStockOf(p.id, posId), 0);
    ck("after import, stock = exactly the sheet (1658/66/137)", sumAt(home.id) === 1658 && sumAt(teta.id) === 66 && sumAt(pharma.id) === 137,
       sumAt(home.id) + "/" + sumAt(teta.id) + "/" + sumAt(pharma.id));
    let tot = 0; for (const p of state.products) tot += productCalc(p).stock;
    ck("Global stock = Home + resellers = 1861", tot === 1861 && sumAt(home.id) + sumAt(teta.id) + sumAt(pharma.id) === tot, "global=" + tot);
    await importBook1History();
    ck("re-import blocked (already imported)", (globalThis.__alerts || []).some(a => a.indexOf("already imported") >= 0));
    globalThis.__alerts = [];
    // the plain prefill fiche still exists and re-snapping is idempotent
    await startPosInventoryPrefilled();
    ck("draft covers every product x 3 locations", Object.keys(activeDraft().counts).length === state.products.length * 3, Object.keys(activeDraft().counts).length + " counts");
    await submitInventory();
    ck("re-snap keeps 1658/66/137", sumAt(home.id) === 1658 && sumAt(teta.id) === 66 && sumAt(pharma.id) === 137);

    // ===== v26: OLD pre-app history (sales at old price + old cost, gifts, expenses) =====
    const nExpB4 = state.expenses.length, nProdB4 = state.products.length;
    await importOldHistory();
    const oldSales = state.sales.filter(s => s.date === OLD_HISTORY.date);
    const oldU = oldSales.reduce((a, s) => a + Number(s.qty), 0);
    const oldRev = oldSales.reduce((a, s) => a + Number(s.qty) * Number(s.price_per_unit), 0);
    const oldCogs = oldSales.reduce((a, s) => a + Number(s.qty) * saleCostOf(s), 0);
    ck("old history: 1130 units / $21331.20 imported", oldU === 1130 && Math.abs(oldRev - 21331.2) < 0.01, oldU + " / $" + oldRev.toFixed(2));
    ck("old history COGS uses OLD costs (5984.11)", Math.abs(oldCogs - 5984.11) < 0.05, oldCogs.toFixed(2));
    const oldGifts = state.gifts.filter(g => g.date === OLD_HISTORY.date);
    ck("old gifts: 112 units with old cost", oldGifts.reduce((a, g) => a + Number(g.qty), 0) === 112 && oldGifts.every(g => g.unit_cost != null));
    ck("old expenses imported (55 rows)", state.expenses.length === nExpB4 + 55, "added=" + (state.expenses.length - nExpB4));
    const lcm = state.products.find(p => p.ref === "TESTEURLCM");
    ck("every history line matched an existing product (no creations)",
       state.products.length === nProdB4 && lcm && oldSales.some(s => s.product_id === lcm.id));
    ck("stock unchanged after old import (re-counted)", sumAt(home.id) === 1658 && sumAt(teta.id) === 66 && sumAt(pharma.id) === 137,
       sumAt(home.id) + "/" + sumAt(teta.id) + "/" + sumAt(pharma.id));
    await importOldHistory();
    ck("old history re-import blocked", (globalThis.__alerts || []).some(a => a.indexOf("already imported") >= 0));
    globalThis.__alerts = [];
    // per-sale unit_cost honored in productCalc (masque beauté: old cost 2.62 vs avg ~7.56)
    const mb = state.products.find(p => p.ref === "MASQUEBEAU100");
    const mbOld = oldSales.find(s => s.product_id === mb.id);
    ck("sale-level cost overrides avg cost", mbOld && Number(mbOld.unit_cost) === 2.62 && Math.abs(productCalc(mb).avgCost - 2.62) > 1);
    render();
    const hiHtml = document.getElementById("historyTable").innerHTML;
    ck("History tab renders with avg cost + totals", hiHtml.indexOf("Avg cost") >= 0 && hiHtml.indexOf("TOTAL") >= 0);

    // ===== purchases land at Home, never a separate warehouse =====
    const bH = posStockOf(serum.id, home.id), bG = productCalc(serum).stock;
    await addRow("purchases", { date: todayISO(), invoice_ref: null, product_id: serum.id, qty: 10, unit_cost: 9 });
    ck("a purchase lands at Home (+10)", posStockOf(serum.id, home.id) === bH + 10 && productCalc(serum).stock === bG + 10, "home=" + posStockOf(serum.id, home.id));

    // ===== prices: Home = LANEA list, resellers = their sheet (-15%) =====
    prefillPrices(); await savePrices();
    ck("Home price = LANEA list (serum $70)", priceFor(home.id, serum.id) === 70, "p=" + priceFor(home.id, serum.id));
    ck("Teta price = sheet -15% (serum $59.5)", priceFor(teta.id, serum.id) === 59.5, "p=" + priceFor(teta.id, serum.id));
    // reseller % tool
    document.getElementById("pl_disc_pos").value = pharma.id;
    document.getElementById("pl_disc").value = "20";
    applyPosDiscount();
    ck("% tool drafts Pharma serum at $56 (20% off Home)", priceDraft[pharma.id + "|" + serum.id] === "56", "v=" + priceDraft[pharma.id + "|" + serum.id]);
    document.getElementById("pl_disc").value = "15";
    applyPosDiscount(); await savePrices();
    ck("% tool 15% saves Pharma serum at $59.5", priceFor(pharma.id, serum.id) === 59.5, "p=" + priceFor(pharma.id, serum.id));

    // ===== distribution: Home -> Teta =====
    const dT = posStockOf(serum.id, teta.id), dH = posStockOf(serum.id, home.id), dG = productCalc(serum).stock;
    await addRow("transfers", { date: todayISO(), product_id: serum.id, pos_id: teta.id, qty: 5 });
    ck("Home->Teta: Home -5, Teta +5, global unchanged",
       posStockOf(serum.id, home.id) === dH - 5 && posStockOf(serum.id, teta.id) === dT + 5 && productCalc(serum).stock === dG);
    await addRow("transfers", { date: todayISO(), product_id: serum.id, pos_id: teta.id, qty: -1 });
    await addRow("transfers", { date: todayISO(), product_id: serum.id, pos_id: pharma.id, qty: 1 });
    ck("Teta->Pharma moves 1", posStockOf(serum.id, teta.id) === dT + 4 && posStockOf(serum.id, pharma.id) === POS_SHEETS["Pharma St.Rita"]["SERUM30"].q + 1);

    // ===== daily report grid at Teta =====
    repQty(serum.id, teta.id, "2");
    const gridLine = draft.sales.find(l => l.product_id === serum.id && l.pos_id === teta.id);
    ck("grid qty -> draft line at Teta price $59.5", gridLine && gridLine.qty === 2 && Number(gridLine.price_per_unit) === 59.5, JSON.stringify(gridLine));
    globalThis.prompt = () => "55";
    repPrice(serum.id, teta.id);
    ck("special price applied to the cell", Number(draft.sales.find(l => l.product_id === serum.id && l.pos_id === teta.id).price_per_unit) === 55);
    globalThis.prompt = () => null;
    repQty(serum.id, teta.id, "");
    ck("clearing cell removes line", !draft.sales.some(l => l.product_id === serum.id && l.pos_id === teta.id));
    repQty(serum.id, teta.id, "2");
    // v76: per-seller filter buttons + live TOTAL row in the sales grid
    const rbAll = document.getElementById("reportBody").innerHTML;
    ck("sales grid: TOTAL row live (2u), seller buttons + scroll keeper present",
       rbAll.indexOf("TOTAL this report") >= 0 && rbAll.indexOf("2u") >= 0
       && rbAll.indexOf("setDrPos") >= 0 && rbAll.indexOf('id="rep_scroll"') >= 0
       && rbAll.indexOf('id="rq_' + serum.id + "_" + teta.id + '"') >= 0);
    setDrPos(teta.id);
    const rbT = document.getElementById("reportBody").innerHTML;
    setDrPos("");
    const rbBack = document.getElementById("reportBody").innerHTML;
    ck("sales grid: one-seller view keeps that column only, All restores the rest",
       rbT.indexOf('<th class="num">' + "Teta") >= 0 && rbT.indexOf('<th class="num">Pharma') < 0
       && rbAll.indexOf('<th class="num">Pharma') >= 0 && rbBack.indexOf('<th class="num">Pharma') >= 0);
    draft.gifts.push({ id: crypto.randomUUID(), date: selectedDay, product_id: serum.id, qty: 1, note: "Marie (PR)" });
    const gH = posStockOf(serum.id, home.id), gT = posStockOf(serum.id, teta.id);
    await saveDay();
    ck("sale consumes Teta (-2)", posStockOf(serum.id, teta.id) === gT - 2, "teta=" + posStockOf(serum.id, teta.id));
    ck("gift consumes Home (-1), logged with the name", posStockOf(serum.id, home.id) === gH - 1 && state.gifts.some(g => g.note === "Marie (PR)"));

    // ===== losses at Home ("" scope) =====
    const lH = posStockOf(serum.id, home.id);
    await addRow("losses", { date: todayISO(), product_id: serum.id, pos_id: null, qty: 1, reason: "Damaged" });
    ck("loss at Home consumes Home (-1)", posStockOf(serum.id, home.id) === lH - 1);
    ck("identity: Home + Teta + Pharma = global",
       posStockOf(serum.id, home.id) + posStockOf(serum.id, teta.id) + posStockOf(serum.id, pharma.id) === productCalc(serum).stock);
    // gift FROM a reseller consumes that reseller, not Home
    const tB = posStockOf(serum.id, teta.id), hB2 = posStockOf(serum.id, home.id);
    draft.gifts.push({ id: crypto.randomUUID(), date: selectedDay, product_id: serum.id, qty: 1, pos_id: teta.id, note: "Violette" });
    await saveDay();
    ck("gift FROM Teta consumes Teta, not Home", posStockOf(serum.id, teta.id) === tB - 1 && posStockOf(serum.id, home.id) === hB2,
       "teta=" + posStockOf(serum.id, teta.id) + " home=" + posStockOf(serum.id, home.id));
    ck("identity holds with located gifts",
       posStockOf(serum.id, home.id) + posStockOf(serum.id, teta.id) + posStockOf(serum.id, pharma.id) === productCalc(serum).stock);

    // ===== soft delete / restore / reopen =====
    const lossRow = state.losses[0];
    const whB = posStockOf(serum.id, home.id);
    await softDelLoss(lossRow.id);
    ck("loss soft-deleted: Home back +1, row kept DELETED", posStockOf(serum.id, home.id) === whB + 1 && state.losses.length === 1 && state.losses[0].deleted === true);
    await restoreLoss(lossRow.id);
    ck("loss restored: effect applies again", posStockOf(serum.id, home.id) === whB && !state.losses[0].deleted);
    const invRow = state.inventories.find(i => i.pos_id === home.id);
    const gB = productCalc(serum).stock;
    await softDelInv(invRow.id);
    ck("inventory soft-deleted: kept but inactive", state.inventories.find(i => i.id === invRow.id).deleted === true && productCalc(serum).stock !== gB);
    await restoreInv(invRow.id);
    ck("inventory restored: stock back", productCalc(serum).stock === gB);
    const nInv = state.inventories.length, nDr = invDrafts.length;
    await reopenInventory(invRow.id);
    ck("reopen: submitted -> draft with counts", state.inventories.length === nInv - 1 && invDrafts.length === nDr + 1 && Object.keys(activeDraft().counts).length > 0);
    await submitInventory();
    ck("re-submit snaps Home serum to the counted value (13)", posStockOf(serum.id, home.id) === POS_SHEETS["Home"]["SERUM30"].q, "home=" + posStockOf(serum.id, home.id));

    // ===== display order + no Warehouse column anywhere =====
    await addRow("pos", { name: "Boutique" });
    render();
    const order = sortedPos().map(x => x.name);
    ck("sortedPos order Home,Teta,Pharma,Boutique", JSON.stringify(order) === JSON.stringify(["Home", "Teta", "Pharma St.Rita", "Boutique"]), JSON.stringify(order));
    const stkHtml = document.getElementById("posStockTable").innerHTML;
    ck("stock matrix: no Warehouse column, Global stock present", stkHtml.indexOf("Warehouse") === -1 && stkHtml.indexOf("Global stock") >= 0);
    startInventory();
    const ficheHtml = document.getElementById("invTable").innerHTML;
    ck("fiche: locations only, no Warehouse column", ficheHtml.indexOf("Warehouse") === -1 && ficheHtml.indexOf("Home") >= 0);
    await deleteInvDraft(activeInv);

    // ===== currency double vision at 1.15 =====
    ck("default rate 1.15", USD_RATE === 1.15);
    ck("native: EUR stays EUR, USD stays USD", showE(100).indexOf("100.00") >= 0 && showU(115).indexOf("115.00") >= 0, showE(100) + " / " + showU(115));
    setViewCur("USD");
    ck("USD view: 100 EUR -> $115", showE(100).indexOf("115.00") >= 0, showE(100));
    setViewCur("EUR");
    ck("EUR view: $115 -> 100 EUR", showU(115).indexOf("100.00") >= 0, showU(115));
    setViewCur("native");

    // ===== recurring expenses =====
    const startD = new Date(); startD.setDate(1); startD.setMonth(startD.getMonth() - 2);
    const startYm = startD.getFullYear() + "-" + String(startD.getMonth() + 1).padStart(2, "0");
    await addRow("recurring_expenses", { description: "Rent", category: "Other", amount: 1000, day_of_month: 1, start_date: startYm + "-01", active: true });
    const made = await ensureRecurring();
    ck("recurring: 3 monthly entries created", made === 3 && state.expenses.filter(e => e.description === "Rent").length === 3, "made=" + made);
    const made2 = await ensureRecurring();
    ck("recurring: idempotent (re-run adds 0)", made2 === 0 && state.expenses.filter(e => e.description === "Rent").length === 3);
    await addRow("recurring_expenses", { description: "Sub31", category: "Other", amount: 50, day_of_month: 31, start_date: startYm + "-01", active: true });
    await ensureRecurring();
    const subRows = state.expenses.filter(e => e.description === "Sub31");
    const clampOK = subRows.every(e => { const [y, m, dd] = e.date.split("-").map(Number); return dd === new Date(y, m, 0).getDate(); });
    ck("recurring: day clamped, never future-dated", clampOK && subRows.every(e => e.date <= todayISO()) && subRows.length >= 2, JSON.stringify(subRows.map(e => e.date)));
    const rule = state.recurring_expenses.find(r => r.description === "Rent");
    await toggleRecurring(rule.id);
    ck("recurring: paused rule adds nothing", state.recurring_expenses.find(r => r.id === rule.id).active === false);

    // ===== gifts in the dashboard =====
    render();
    ck("dashboard monthly table has Gifts column", document.getElementById("dashMonthly").innerHTML.indexOf("Gifts (\u20ac)") >= 0);
    // ===== costs visible + Book1 cost fallback =====
    ck("cost fallback: no purchases -> Book1 cost (serum 9.69)", Math.abs(productCalc({ id: "zz-fake", ref: "SERUM30", initial_qty: 0, initial_cost: 0 }).avgCost - 9.69) < 1e-9);
    ck("day summary shows Cost of goods", document.getElementById("daySummary").innerHTML.indexOf("Cost of goods") >= 0);
    ck("gift log has From column", document.getElementById("giftsTable").innerHTML.indexOf("<th>From</th>") >= 0);

    // ===== v24: CFO report =====
    const cfoH = document.getElementById("cfoHighlights").innerHTML;
    ck("CFO highlights: invested / revenue / net / stock present",
       cfoH.indexOf("Invested in goods") >= 0 && cfoH.indexOf("Lifetime revenue") >= 0 && cfoH.indexOf("Net result") >= 0 && cfoH.indexOf("Stock on hand") >= 0);
    ck("CFO reconciliation table rendered", document.getElementById("cfoTable").innerHTML.indexOf("Unaccounted") >= 0);
    // ===== v24: one-off expense with any date =====
    const nExp = state.expenses.length;
    await addRow("expenses", { date: "2025-05-01", description: "Old exhibition fee", category: "Exhibitions", amount: 120 });
    ck("expense with a past date saved", state.expenses.length === nExp + 1 && state.expenses.some(e => e.date === "2025-05-01" && e.amount === 120));
    // ===== v24: invoice scanner - product matching + import core =====
    ck("gmMatch by combined ref", gmMatchProduct("AR00083 / 12SERUM30", "whatever") === serum.id);
    ck("gmMatch by name only", gmMatchProduct("", "S\u00e9rum au lait d'\u00e2nesse 30ml") === serum.id);
    ck("gmMatch rejects junk", gmMatchProduct("", "Table de jardin en bois") === "");
    const hS = posStockOf(serum.id, home.id), nProd = state.products.length;
    const res = await importScanLines({ invoice_ref: "TEST-SCAN-1", date: todayISO(), spreadFactor: 0.9 }, [
      { product_id: serum.id, ref: "", name: "S\u00e9rum", qty: 5, unit_price: 10 },
      { product_id: "", ref: "99NOUVPROD", name: "Nouveau Produit Magique 50ml", qty: 2, unit_price: 3 },
    ]);
    ck("scan import: 2 lines, 1 new product, spread cost 10->9",
       res && res.nLines === 2 && res.created === 1
       && state.purchases.some(u => u.invoice_ref === "TEST-SCAN-1" && u.unit_cost === 9)
       && state.products.length === nProd + 1 && state.products.some(p => p.ref === "NOUVPROD"));
    ck("scanned purchase lands at Home (+5)", posStockOf(serum.id, home.id) === hS + 5, "home=" + posStockOf(serum.id, home.id));

    // ===== v25: purchases cost + break-even on the dashboard =====
    render();
    const dashHtml = document.getElementById("dashCards").innerHTML;
    const heroHtml = document.getElementById("dashHero").innerHTML;
    ck("dashboard hero: Total revenue / Total spent / NET PROFIT",
       heroHtml.indexOf("Total revenue") >= 0 && heroHtml.indexOf("Total spent") >= 0 && heroHtml.indexOf("NET PROFIT") >= 0);
    ck("dashboard has Break-even (cash) card", dashHtml.indexOf("Break-even (cash)") >= 0);
    ck("dashboard cards: COGS / Gifts / units remaining with stock-profit estimate",
       dashHtml.indexOf("COGS") >= 0 && dashHtml.indexOf("Gifts (at cost)") >= 0 && dashHtml.indexOf("Units remaining") >= 0 && dashHtml.indexOf("Est. profit in stock") >= 0);
    const moHtml = document.getElementById("dashMonthly").innerHTML;
    ck("monthly table has Purchases column + cash view line", moHtml.indexOf("Purchases (€)") >= 0 && moHtml.indexOf("Cash view") >= 0);
    renderStocks();
    const stHtml52 = document.getElementById("stocksTable").innerHTML;
    ck("Product P&L columns: Purchased / Sold / Remaining / Cost / Sale / Profit / Stock diff",
       ["Purchased", "Sold", "Remaining", "Cost €/u", "Sale $", "Profit (€)", "Stock diff"].every(c => stHtml52.indexOf(c) >= 0));
    ck("inv + trf merged into Stocks & Inventory", !TAB_NAMES.inv && !TAB_NAMES.trf && TAB_NAMES.stk === "Stocks & Inventory");
    ck("P&L location buttons render (All + each POS)",
       document.getElementById("stBtns").innerHTML.indexOf("All locations") >= 0
       && sortedPos().every(p => document.getElementById("stBtns").innerHTML.indexOf(p.name) >= 0));
    const loc52 = sortedPos()[0];
    if (loc52) {
      setStPos(loc52.id);
      ck("P&L switches to one location and back", ST_POS === loc52.id
         && document.getElementById("stBtns").innerHTML.indexOf("All locations") >= 0);
      setStPos("");
    }
    renderSellerMatrix();
    const smHtml = document.getElementById("sellerMatrix").innerHTML;
    ck("reseller matrix: TOTAL − Sold = Left + I earn / They earn (no Trf/Count cols)",
       ["TOTAL", "Sold", "= Left", "They earn ($)"].every(c => smHtml.indexOf(c) >= 0)
       && smHtml.indexOf("+Count") < 0);
    ck("reseller matrix hides products that exist nowhere",
       smHtml.indexOf("TOTAL (") >= 0 && !state.products.some(p => {
         const c = productCalc(p), hp2 = homePos();
         const anywhere = (c.iq + c.purQty) > 0 || sortedPos().some(r => (!hp2 || r.id !== hp2.id) && transferredTo(p.id, r.id) > 0);
         return !anywhere && smHtml.indexOf(prodLabel(p)) >= 0 && prodShort(p).length > 6;
       }));
    ck("matrix seller buttons render", document.getElementById("smBtns").innerHTML.indexOf("All sellers") >= 0);
    const res56 = sortedPos().filter(x => { const hh = homePos(); return !hh || x.id !== hh.id; })[0];
    if (res56) {
      setSmPos(res56.id);
      const one56 = document.getElementById("sellerMatrix").innerHTML;
      ck("matrix isolates one seller with full detail (Gifted/Lost cols)", SM_POS === res56.id
         && one56.indexOf(esc(res56.name)) >= 0 && one56.indexOf("Gifted") >= 0 && one56.indexOf("TOTAL in") >= 0);
      setSmPos("");
    }
    const teta57 = sortedPos().find(x => normPosName(x.name) === "teta");
    if (teta57) {
      const stT = resellerStats(teta57.id, null);
      let plT = 0;
      for (const p of state.products) plT += transferredTo(p.id, teta57.id) + invDelta(p.id, teta57.id);
      ck("TOTAL received is ONE number everywhere (tracking = P&L = matrix) + identity",
         stT.total === plT && stT.total === stT.sold + stT.gifted + stT.lost + stT.hand,
         "total " + stT.total + " vs P&L " + plT + " vs sold+gift+lost+hand " + (stT.sold + stT.gifted + stT.lost + stT.hand));
      renderResellers();
      ck("reseller tracking shows only TOTAL received (no Transferred/+Count cols)",
         document.getElementById("resellerSummary").innerHTML.indexOf("TOTAL received") >= 0
         && document.getElementById("resellerSummary").innerHTML.indexOf("+ Count") < 0);
      ck("reseller tracking: I earn / They earn (no Their revenue) + identity",
         ["I earn ($)", "They earn ($)"].every(c => document.getElementById("resellerSummary").innerHTML.indexOf(c) >= 0)
         && document.getElementById("resellerSummary").innerHTML.indexOf("Their revenue") < 0
         && Math.abs(stT.theirRev - stT.rev - stT.theirCut) < 1,
         "theirRev " + stT.theirRev.toFixed(2) + " = mine " + stT.rev.toFixed(2) + " + cut " + stT.theirCut.toFixed(2));
    }
    renderSellerMatrix();
    const hpNG = homePos();
    const expGaps = state.products.filter(p => posStockOf(p.id, hpNG.id) > 0
      && ((priceFor(hpNG.id, p.id) ?? ((p.ref && RETAIL_USD[p.ref]) || 0)) > 0) // $0 products hidden by default
      && sortedPos().filter(x => x.id !== hpNG.id).some(r =>
        !(transferredTo(p.id, r.id) + invDelta(p.id, r.id)) && !soldAtPos(p.id, r.id) && !posStockOf(p.id, r.id))).length;
    toggleSmGaps();
    ck("never-given toggle filters the matrix to the gap rows", SM_GAPS === true
       && document.getElementById("sellerMatrix").innerHTML.indexOf(`TOTAL (${expGaps})`) >= 0, expGaps + " expected");
    toggleSmGaps();
    smSortBy("hleft");
    ck("matrix sorts by its own data (asc)", SM_SORT && SM_SORT.key === "hleft" && SM_SORT.dir === 1
       && document.getElementById("sellerMatrix").innerHTML.indexOf("▲") >= 0);
    smSortBy("hleft");
    ck("second click sorts descending", SM_SORT && SM_SORT.dir === -1
       && document.getElementById("sellerMatrix").innerHTML.indexOf("▼") >= 0);
    smSortBy("hleft");
    ck("third click resets to the A→Z order", SM_SORT === null);
    ck("dashboard units + projected profit cards",
       ["Units bought", "Units sold", "Units remaining", "Est. profit in stock", "Projected total profit"].every(k => document.getElementById("dashCards").innerHTML.indexOf(k) >= 0));
    ck("CFO highlights include break-even", document.getElementById("cfoHighlights").innerHTML.indexOf("Break-even") >= 0);
    // ===== v26.2: standalone old-expenses button is idempotent =====
    const nExpNow = state.expenses.length;
    await importOldExpenses();
    ck("old-expenses button skips already-imported lines", state.expenses.length === nExpNow);
    // and imports fresh ones when some are missing
    const victim = state.expenses.find(e => e.description.indexOf("Attorney") >= 0);
    await deleteRow("expenses", victim.id);
    await importOldExpenses();
    ck("old-expenses button re-adds a deleted line", state.expenses.length === nExpNow && state.expenses.some(e => e.description.indexOf("Attorney") >= 0));
    // ===== v27.1: one flat A→Z product order everywhere =====
    const opts = prodOptionsGrouped("");
    const firstAZ = [...state.products].sort(prodSort)[0];
    ck("product dropdowns: flat, no category groups", opts.indexOf("optgroup") === -1);
    ck("product dropdowns start with the A→Z first product", opts.indexOf(firstAZ.id) >= 0 && opts.indexOf(firstAZ.id) < opts.indexOf("</option>"));
    const hr = historyRows();
    const hrSorted = [...hr].sort((a, b) => prodSort(a.p, b.p));
    ck("History defaults to the same A→Z order", JSON.stringify(hr.map(r => r.p.id)) === JSON.stringify(hrSorted.map(r => r.p.id)));
    // gift add defaults to qty 1 when the qty box is left empty
    document.getElementById("nr_g_prod").value = serum.id;
    document.getElementById("nr_g_qty").value = "";
    document.getElementById("nr_g_pos").value = "";
    document.getElementById("nr_g_note").value = "Default qty test";
    const nGd = draft.gifts.length;
    addReportGift();
    ck("empty gift qty defaults to 1", draft.gifts.length === nGd + 1 && draft.gifts[draft.gifts.length - 1].qty === 1);
    draft.gifts.pop(); saveDraft();
    // ===== v27.2: expenses typed in $ by default, booked in EUR =====
    const cvU = expToEUR(115, "USD"), cvE = expToEUR(100, "EUR");
    ck("USD expense converts to EUR at 1.15 and keeps the $ in the text",
       cvU.amount === 100 && cvU.suffix === " ($115)" && cvE.amount === 100 && cvE.suffix === "");
    // daily report expense line converts too
    document.getElementById("nr_e_desc").value = "Taxi test";
    document.getElementById("nr_e_amt").value = "23";
    document.getElementById("nr_e_cur").value = "USD";
    const nEd = draft.expenses.length;
    addReportExpense();
    ck("report expense $23 -> EUR 20 with ($23) in the text",
       draft.expenses.length === nEd + 1 && draft.expenses[nEd].amount === 20 && draft.expenses[nEd].description === "Taxi test ($23)");
    draft.expenses.pop(); saveDraft();
    // ===== v26.1: import status line =====
    render();
    const impState = document.getElementById("importState").innerHTML;
    ck("import status shows both imports done + 55/55 expenses",
       impState.indexOf("Book1 sales & gifts: imported") >= 0 && impState.indexOf("OLD history: imported (55/55 expenses)") >= 0, impState.slice(0, 200));
    // ===== v28: reseller tracking (given / sold / in hand / revenue) =====
    render();
    const rsT = resellerStats(teta.id, null);
    const tetaSold = state.sales.filter(s => s.pos_id === teta.id).reduce((a, s) => a + Number(s.qty), 0);
    const tetaRev = state.sales.filter(s => s.pos_id === teta.id).reduce((a, s) => a + Number(s.qty) * Number(s.price_per_unit), 0);
    ck("resellerStats(Teta): in-hand matches stock, sold & revenue match the log",
       rsT.hand === sumAt(teta.id) && rsT.sold === tetaSold && Math.abs(rsT.rev - tetaRev) < 0.01,
       JSON.stringify(rsT));
    const rsAll = resellerStats(null, null);
    ck("all-resellers combined = Teta + Pharma + Boutique", rsAll.hand === sumAt(teta.id) + sumAt(pharma.id), "hand=" + rsAll.hand);
    ck("reseller summary renders with totals", document.getElementById("resellerSummary").innerHTML.indexOf("TOTAL resellers") >= 0
       && document.getElementById("resellerSummary").innerHTML.indexOf("Teta") >= 0);
    ck("reseller summary shows TOTAL received", document.getElementById("resellerSummary").innerHTML.indexOf("TOTAL received") >= 0);
    // ===== v29: location performance chart =====
    render();
    const lcB = document.getElementById("lcBtns").innerHTML;
    ck("chart has Home/Teta/Pharma buttons", lcB.indexOf("Home") >= 0 && lcB.indexOf("Teta") >= 0 && lcB.indexOf("Pharma St.Rita") >= 0);
    ck("chart defaults to Home with I-earned stat", document.getElementById("lcStats").innerHTML.indexOf("I earned") >= 0 && document.getElementById("lcChart").innerHTML.length > 100);
    setLocChart(teta.id);
    const lcS = document.getElementById("lcStats").innerHTML;
    ck("Teta view shows reseller markup stat", lcS.indexOf("Teta earned") >= 0 && lcS.indexOf("Qty sold") >= 0 && lcS.indexOf("Qty left") >= 0);
    setLocChart(homePos().id);
    // ===== v36: family-aware ordering + consistent Base · Variant names =====
    const names = [...state.products].sort(prodSort).map(p => prodShort(p));
    const ix = n => names.findIndex(x => x === n);
    ck("Gel Douche: Nature then Monoï, BEFORE the Limonade family",
       ix("Gel Douche · Nature 500ml") >= 0
       && ix("Gel Douche · Monoï 500ml") === ix("Gel Douche · Nature 500ml") + 1
       && ix("Gel Douche · Monoï 500ml") < ix("Gel Douche Limonade · Abricot 100ml"));
    ck("Crème Mains: nature then Aloe Vera, adjacent",
       ix("Crème · Mains Aloe Vera 75ml") === ix("Crème · Mains 75ml") + 1,
       JSON.stringify(names.filter(n => n.indexOf("Mains") >= 0)));
    ck("Shampooing: Nature before Monoï", ix("Shampooing · Monoï 500ml") === ix("Shampooing · Nature 500ml") + 1);
    ck("variant bolded for renamed products", prodLabel(state.products.find(p => p.ref === "CREMAI75")).indexOf("<b>") >= 0
       && prodLabel(state.products.find(p => p.ref === "MASQHY20")).indexOf("<b>") >= 0);
    // ===== v36.1: deodorant has a real price and sorts alphabetically =====
    const deo = state.products.find(p => p.ref === "SPRAYALUN100");
    ck("deodorant priced (live site $26), no longer a freebie", RETAIL_USD["SPRAYALUN100"] === 26 && !isFreebie(deo));
    const names2 = [...state.products].sort(prodSort).map(p => prodShort(p));
    const deoIx = names2.findIndex(n => n.indexOf("odorant") >= 0);
    ck("deodorant sorts in the D's (before Eau Micellaire, after Crème)",
       deoIx > names2.findIndex(n => n.indexOf("Crème de Nuit") >= 0) && deoIx < names2.findIndex(n => n === "Eau Micellaire 150ml"), "ix=" + deoIx);
    // ===== v43: undo / redo =====
    const uH = posStockOf(serum.id, home.id);
    UNDO_LAST = 0; // force a fresh undo group
    await addRow("sales", { date: todayISO(), pos_id: home.id, product_id: serum.id, qty: 3, price_per_unit: 70 });
    const nS46 = state.sales.length;
    ck("action recorded for undo", UNDO_STACK.length > 0 && posStockOf(serum.id, home.id) === uH - 3);
    await appUndo();
    ck("undo removes the sale and restores stock", state.sales.length === nS46 - 1 && posStockOf(serum.id, home.id) === uH);
    await appRedo();
    ck("redo re-applies it", state.sales.length === nS46 && posStockOf(serum.id, home.id) === uH - 3);
    const g46 = state.gifts.find(g => g.note) || state.gifts[0];
    UNDO_LAST = 0;
    await deleteRow("gifts", g46.id);
    await appUndo();
    ck("undo restores a deleted gift", state.gifts.some(x => x.id === g46.id));
    UNDO_LAST = 0;
    await updateRow("expenses", state.expenses[0].id, { amount: 999 });
    await appUndo();
    ck("undo restores an edited value", Number(state.expenses[0].amount) !== 999);
    // ===== v44: all Teta sales guaranteed at −15% =====
    const sC44 = state.sales.find(s => s.pos_id === teta.id);
    UNDO_LAST = 0;
    await updateRow("sales", sC44.id, { price_per_unit: 999 }); // corrupt one on purpose
    await fixTetaPrices();
    ck("fixer: Teta price list = 15% off Home (serum 59.5, baume 17)",
       priceFor(teta.id, serum.id) === 59.5 && priceFor(teta.id, state.products.find(p => p.ref === "BAUMLEVRES").id) === 17);
    ck("fixer: corrupted sale re-priced", Number(state.sales.find(s => s.id === sC44.id).price_per_unit) === priceFor(teta.id, sC44.product_id));
    ck("every Teta sale now at the reseller price",
       state.sales.filter(s => s.pos_id === teta.id).every(s => priceFor(teta.id, s.product_id) == null || Number(s.price_per_unit) === priceFor(teta.id, s.product_id)));
    // ===== v45: Pharmacie St.Rita placement (137 units, transfers only) =====
    const pB45 = sumAt(pharma.id), hB45 = sumAt(home.id), nS45 = state.sales.length;
    await importPharmaBatch();
    ck("placement: Pharma +137, Home −137, NO sales created",
       sumAt(pharma.id) === pB45 + 137 && sumAt(home.id) === hB45 - 137 && state.sales.length === nS45,
       "pharma " + pB45 + "->" + sumAt(pharma.id));
    await importPharmaBatch();
    ck("placement re-import blocked", (globalThis.__alerts || []).some(a => a.indexOf("already imported") >= 0));
    globalThis.__alerts = [];
    // ===== v46: named gifts =====
    const hG46 = sumAt(home.id), nG46u = state.gifts.reduce((a, g) => a + Number(g.qty), 0);
    await importNamedGifts();
    ck("named gifts: +102 units, names in the log, stock untouched (pre-baseline, pinned)",
       state.gifts.reduce((a, g) => a + Number(g.qty), 0) === nG46u + 102
       && sumAt(home.id) === hG46
       && ["Lidea", "Christina", "Adlibitum", "Dr. Boustani", "Maya Abou El Hosn", "Hadba"].every(n => state.gifts.some(g => g.note === n)),
       "units+" + (state.gifts.reduce((a, g) => a + Number(g.qty), 0) - nG46u) + " home-" + (hG46 - sumAt(home.id))
       + " missing:" + ["Lidea", "Christina", "Adlibitum", "Dr. Boustani", "Maya Abou El Hosn", "Hadba"].filter(n => !state.gifts.some(g => g.note === n)).join("/"));
    await importNamedGifts();
    ck("named gifts re-import blocked", (globalThis.__alerts || []).some(a => a.indexOf("already imported") >= 0));
    globalThis.__alerts = [];
    render();
    const alerts = globalThis.__alerts || [];
    ck("no alerts raised", alerts.length === 0, alerts.join(" | "));

    // ===== v30: FULL RESET -> June 28 baseline (run last — destroys counts) =====
    await resetInventoriesBaseline();
    // only REAL lines are stored: Boutique (nothing to zero) gets no inventory row at all
    ck("reset: counts only where something is real (3 rows, not one per location)",
       state.inventories.length === 3 && state.inventories.every(i => i.date === "2026-06-28"));
    ck("no zero-on-zero noise lines stored",
       state.inventory_lines.every(l => Number(l.counted) !== 0 || Number(l.theoretical) !== 0));
    ck("reset zeroes other locations too (Boutique = 0)",
       state.products.reduce((a, p) => a + posStockOf(p.id, state.pos.find(x => x.name === "Boutique").id), 0) === 0);
    ck("baseline stock: Home 444 / Teta 66 / Pharma 0",
       sumAt(home.id) === 444 && sumAt(teta.id) === 66 && sumAt(pharma.id) === 0,
       sumAt(home.id) + "/" + sumAt(teta.id) + "/" + sumAt(pharma.id));
    let g30 = 0; for (const p of state.products) g30 += productCalc(p).stock;
    ck("global stock = exactly 510", g30 === 510, "global=" + g30);
    ck("sales & expenses untouched by the reset", state.sales.length > 0 && state.expenses.length > 0);
    await importBook1History();
    await importOldHistory();
    ck("old imports blocked while baseline is active", (globalThis.__alerts || []).filter(a => a.indexOf("blocked") >= 0).length === 2);
    globalThis.__alerts = [];
    render();
    ck("status chip shows baseline ACTIVE", document.getElementById("importState").innerHTML.indexOf("June 28 baseline ACTIVE") >= 0);
    // a sale logged after the reset deducts from the baseline
    const b30 = posStockOf(serum.id, home.id);
    await addRow("sales", { date: todayISO(), pos_id: home.id, product_id: serum.id, qty: 2, price_per_unit: 70 });
    ck("a new sale deducts from the June 28 baseline", posStockOf(serum.id, home.id) === b30 - 2);

    // ===== v31: the living inventory =====
    startInventoryCurrent();
    const dCur = activeDraft();
    const nLocs = state.pos.length; // Home, Teta, Pharma, Boutique
    ck("current-stock count covers every product x every location", Object.keys(dCur.counts).length === state.products.length * nLocs);
    ck("prefill = today's stock (serum at Home after the sale)", dCur.counts[serum.id + "|" + home.id] === String(posStockOf(serum.id, home.id)));
    // change ONE line, submit: only that line moves, everything else keeps its value
    const gAll = productCalc(serum).stock;
    dCur.counts[serum.id + "|" + home.id] = String(Number(dCur.counts[serum.id + "|" + home.id]) + 3);
    await submitInventory();
    ck("submit moves only the edited line (+3)", productCalc(serum).stock === gAll + 3 && posStockOf(serum.id, teta.id) === 2);
    ck("global intact apart from the edit", (() => { let t = 0; for (const p of state.products) t += productCalc(p).stock; return t === 510 - 2 + 3; })(),
       "expected " + (510 - 2 + 3));
    // ===== v32: THE inventory grid (one plain editable table) =====
    render();
    const gridH = document.getElementById("invGrid").innerHTML;
    ck("inventory grid: TOTAL per place + Total column (no reseller word in headers)",
       gridH.indexOf("TOTAL per place") >= 0 && gridH.indexOf(">Total<") >= 0);
    igSet(serum.id, teta.id, "5");
    await saveInvGrid();
    ck("grid edit + save snaps Teta serum to 5", posStockOf(serum.id, teta.id) === 5 && Object.keys(IG_EDIT).length === 0,
       "teta=" + posStockOf(serum.id, teta.id));
    igSet(serum.id, teta.id, "5");
    ck("editing a cell back to its current value clears the edit", Object.keys(IG_EDIT).length === 0);
    // ===== v33: add the CMD-2026-06-26 delivery on top of the baseline =====
    const hB33 = sumAt(home.id), g33 = (() => { let t = 0; for (const p of state.products) t += productCalc(p).stock; return t; })();
    await addJuneDeliveryHome();
    ck("delivery adds exactly +1568 units at Home", sumAt(home.id) === hB33 + 1568, "home=" + sumAt(home.id));
    ck("global grows by exactly 1568", (() => { let t = 0; for (const p of state.products) t += productCalc(p).stock; return t === g33 + 1568; })());
    await addJuneDeliveryHome();
    ck("delivery add is blocked the second time", (globalThis.__alerts || []).some(a => a.indexOf("already added") >= 0));
    globalThis.__alerts = [];
    render();
    // ===== v35: July WhatsApp sales import =====
    const hJB = sumAt(home.id);
    await importJulySales();
    const julS = state.sales.filter(s => (s.date || "").slice(0, 7) === "2026-07");
    const julU = julS.reduce((a, s) => a + Number(s.qty), 0);
    const julR = julS.reduce((a, s) => a + Number(s.qty) * Number(s.price_per_unit), 0);
    ck("July import: 204 units / $5,691 at real dates+prices", julU === 204 && Math.round(julR) === 5691, julU + " / $" + julR);
    ck("July gifts logged with names", state.gifts.filter(g => (g.date || "").slice(0, 7) === "2026-07").length === 2
       && state.gifts.some(g => g.note === "Elie Saad") && state.gifts.some(g => g.note === "Peter"));
    ck("July deducts 206 units from Home (204 sold + 2 gifted)", sumAt(home.id) === hJB - 206, "home " + hJB + "->" + sumAt(home.id));
    await importJulySales();
    ck("July re-import blocked", (globalThis.__alerts || []).some(a => a.indexOf("already exist") >= 0));
    globalThis.__alerts = [];
    // ===== v37: convert July to INVENTORY ONLY (records deleted, stock pinned) =====
    const hPin = state.products.reduce((a, p) => a + Math.max(posStockOf(p.id, home.id), 0), 0); // negatives clamp to 0 when pinned
    const tPin = sumAt(teta.id);
    await deductJulyInventoryOnly();
    ck("inventory-only: July sales & gifts records deleted",
       !state.sales.some(s => (s.date || "").slice(0, 7) === "2026-07") && !state.gifts.some(g => (g.date || "").slice(0, 7) === "2026-07"));
    ck("inventory-only: Home stock pinned (negatives clamped to 0)", sumAt(home.id) === hPin && sumAt(teta.id) === tPin,
       "home=" + sumAt(home.id) + " expected " + hPin);
    ck("inventory-only: 20 Jul count exists", state.inventories.some(i => i.date === "2026-07-20"));
    await deductJulyInventoryOnly();
    ck("inventory-only re-run blocked", (globalThis.__alerts || []).some(a => a.indexOf("already deducted") >= 0));
    globalThis.__alerts = [];
    await importJulySales();
    ck("sales import blocked after inventory-only deduction", (globalThis.__alerts || []).some(a => a.indexOf("deduct them twice") >= 0));
    globalThis.__alerts = [];
    // ===== v38: import ALL WhatsApp sales with PIN (quantities were already removed) =====
    globalThis.confirm = () => true; // answers YES to "already removed" -> pin
    const hAll = state.products.reduce((a, p) => a + Math.max(posStockOf(p.id, home.id), 0), 0);
    await importAllSales();
    const waUnits = [...JULY_SALES.sales, ...AUGOCT_SALES.sales].reduce((a, l) => a + l.qty, 0);
    const waRev = [...JULY_SALES.sales, ...AUGOCT_SALES.sales].reduce((a, l) => a + l.qty * l.price, 0);
    ck("ALL import: 364 units / $9,151 of sales records created", waUnits === 364 && Math.round(waRev) === 9151, waUnits + " / $" + waRev.toFixed(2));
    const impAll = state.sales.filter(s => s.date >= "2026-07-01" && s.date <= "2026-10-24");
    ck("sales rows exist for both periods", impAll.reduce((a, s) => a + Number(s.qty), 0) >= 364);
    ck("8 gifts with names across the periods", ["Elie Saad", "Peter", "Catherine Hammoud", "Paula Kallas", "Teta Nadia", "Feyrouz", "Fayrouz", "Randa Azar"].every(n => state.gifts.some(g => g.note === n)));
    ck("stock PINNED (not deducted twice)", state.products.reduce((a, p) => a + Math.max(posStockOf(p.id, home.id), 0), 0) === hAll,
       "home=" + state.products.reduce((a, p) => a + Math.max(posStockOf(p.id, home.id), 0), 0) + " expected " + hAll);
    await importAllSales();
    ck("ALL import blocked on re-run", (globalThis.__alerts || []).some(a => a.indexOf("already imported") >= 0));
    globalThis.__alerts = [];
    // ===== v39: Mam's (Teta) batch — transfers + sales at WEBSITE prices =====
    const tB39 = sumAt(teta.id), hB39 = sumAt(home.id);
    await importMamBatch();
    const bS = state.sales.filter(s => s.date === MAM_BATCH.date);
    const bT = state.transfers.filter(t => t.date === MAM_BATCH.date);
    ck("batch: 20 transferred + 22 sold", bT.reduce((a, t) => a + Number(t.qty), 0) === 20 && bS.reduce((a, s) => a + Number(s.qty), 0) === 22);
    ck("batch sale prices come from the website list, not messages",
       bS.every(s => Number(s.price_per_unit) === (priceFor(s.pos_id, s.product_id) ?? RETAIL_USD[(prodById(s.product_id) || {}).ref] ?? 0)));
    ck("stock math: Teta +20 −21 sold (negatives KEPT, user), Home −20 −1",
       sumAt(teta.id) === tB39 + 20 - 21 && sumAt(home.id) === hB39 - 20 - 1
       && posStockOf(state.products.find(p => p.ref === "SPRAYALUN100").id, teta.id) === -1,
       "teta " + tB39 + "->" + sumAt(teta.id) + ", home " + hB39 + "->" + sumAt(home.id));
    await importMamBatch();
    ck("batch re-run blocked", (globalThis.__alerts || []).some(a => a.indexOf("already imported") >= 0));
    globalThis.__alerts = [];
    // exhibition expenses (LBP at 89,500/$)
    const nE39 = state.expenses.length;
    await importMamExpenses();
    ck("20 exhibition expenses imported (EUR 2,509.91 total)", state.expenses.length === nE39 + 20
       && Math.abs(MAM_EXPENSES.reduce((a, e) => a + e.amount, 0) - 2509.91) < 0.05);
    await importMamExpenses();
    ck("exhibition expenses idempotent", state.expenses.length === nE39 + 20);
    // ===== v41: transfer draft list — add, copy, double-check, save all =====
    const tt41 = posStockOf(serum.id, teta.id), th41 = posStockOf(serum.id, home.id);
    document.getElementById("t_product").value = serum.id;
    document.getElementById("t_from").value = "";
    document.getElementById("t_to").value = teta.id;
    document.getElementById("t_qty").value = ""; // empty counts as 1
    addTransferLine();
    ck("add: line pending (qty defaults 1), stock NOT moved yet",
       trfDraft.length === 1 && trfDraft[0].qty === 1 && posStockOf(serum.id, teta.id) === tt41);
    dupTrf(0);
    ck("copy duplicates the line", trfDraft.length === 2 && trfDraft[1].product_id === serum.id);
    updTrf(1, "qty", "2");
    render();
    ck("pending list renders with Save-all", document.getElementById("trfDraftBox").innerHTML.indexOf("Save all transfers (2 lines · 3 units)") >= 0);
    await saveTransfers();
    ck("save all: Teta +3, Home −3, list cleared",
       posStockOf(serum.id, teta.id) === tt41 + 3 && posStockOf(serum.id, home.id) === th41 - 3 && trfDraft.length === 0);
    // ===== v34: consolidate — delete old counts, numbers unchanged =====
    const preLines = state.inventory_lines.length, preInvs = state.inventories.length;
    // expected after cleanup: same stock, except negative location stocks clamp to 0
    const preSnap = {};
    let preG = 0;
    for (const pos of state.pos) {
      preSnap[pos.id] = state.products.reduce((a, p) => a + Math.max(posStockOf(p.id, pos.id), 0), 0);
      preG += preSnap[pos.id];
    }
    await consolidateInventories();
    ck("consolidate: fewer records (one clean count)", state.inventories.length < preInvs && state.inventory_lines.length <= preLines,
       preInvs + "->" + state.inventories.length + " invs, " + preLines + "->" + state.inventory_lines.length + " lines");
    ck("consolidate: every location total unchanged (negatives clamped to 0)", state.pos.every(pos => sumAt(pos.id) === preSnap[pos.id]));
    let postG = 0; for (const p of state.products) postG += productCalc(p).stock;
    ck("consolidate: global stock = clamped pre-total", postG === preG, preG + "->" + postG);
    ck("sales/expenses untouched by cleanup", state.sales.length > 0 && state.expenses.length > 0);
    // ===== v55: custom categories + break-even calculator =====
    globalThis.prompt = () => "Test Category";
    addCategory();
    ck("category added + persisted", CATEGORIES.includes("Test Category")
       && JSON.parse(localStorage.getItem("lanea-cats") || "[]").includes("Test Category"));
    globalThis.prompt = () => "Renamed Cat";
    await renameCategory(CATEGORIES.indexOf("Test Category"));
    ck("category renamed", CATEGORIES.includes("Renamed Cat") && !CATEGORIES.includes("Test Category"));
    globalThis.prompt = () => null;
    renderCatManager();
    ck("category manager renders chips + add button",
       document.getElementById("catManager").innerHTML.indexOf("renameCategory(") >= 0
       && document.getElementById("catManager").innerHTML.indexOf("+ New category") >= 0);
    // ===== v83: profitability on invoice FA057555 only (goods, $3,430 shipping, 11% VAT, $600 mkting) =====
    for (const id of ["be_goods", "be_ship", "be_comm", "be_fix"]) document.getElementById(id).value = "";
    renderBreakEven();
    const inv83 = INVOICE_DATA.find(i => i.ref === "FA057555");
    ck("batch calc: blank inputs default to invoice goods, $3430, 11%, $600",
       Number(document.getElementById("be_goods").value) === Number(inv83.paid.toFixed(2))
       && document.getElementById("be_ship").value === "3430" && document.getElementById("be_comm").value === "11"
       && document.getElementById("be_fix").value === "600");
    const be83 = document.getElementById("beOut").innerHTML;
    ck("batch calc: FINAL PROFIT on this invoice + break-even shown", be83.indexOf("FINAL PROFIT on this invoice") >= 0
       && be83.indexOf("Break-even") >= 0 && be83.replace(/<[^>]*>/g, " ").replace(/[,\s]/g, "").indexOf("1957units") >= 0, be83.replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").slice(0, 900));
    const M83 = batchModel();
    ck("batch calc: shipping per unit = 3430 / 1957", Math.abs(M83.shipU - 3430 / 1957) < 1e-9);
    ck("batch calc: goods per unit come from the invoice line (serum)", (() => {
      const r = M83.rows.find(r => r.p.ref === "SERUM30"); if (!r) return true;
      const ls = inv83.lines.filter(l => l.key === "SERUM30");
      const u = ls.reduce((a, l) => a + l.units, 0), c = ls.reduce((a, l) => a + l.units * l.unitCost, 0);
      return Math.abs(r.goods - c / u * USD_RATE) < 1e-9 && Math.abs(r.vat - 0.11 * r.price) < 1e-9;
    })());
    const fin83 = () => window.__beSummary.final;
    ck("final = sales - VAT - goods - shipping - marketing - free items", (() => { const b = window.__beSummary;
      return Math.abs(b.final - (b.sales - b.vat - b.goods - b.ship - b.mk - b.freeCost)) < 1e-6; })());
    const f0 = fin83();
    document.getElementById("be_ship").value = "6000"; renderBreakEven();
    ck("more shipping lowers the final profit", fin83() < f0, f0 + " -> " + fin83());
    document.getElementById("be_ship").value = ""; renderBreakEven();
    ck("dashboard: 'NET PROFIT if I sell EVERYTHING today' card", (renderDash(), document.getElementById("dashHero").innerHTML.indexOf("NET PROFIT if I sell EVERYTHING today") >= 0)
       && document.getElementById("dashHero").innerHTML.indexOf("11% VAT") >= 0);
    const nx83 = state.expenses.length;
    await addBatchShipping(); await addBatchShipping();
    const sx83 = state.expenses.filter(e => /^Shipping — invoice FA057555/.test(e.description || ""));
    ck("shipping FA057555: one Shipment expense of $3,430, never twice", state.expenses.length === nx83 + 1 && sx83.length === 1
       && sx83[0].category === "Shipment" && Math.abs(sx83[0].amount - Math.round(3430 / USD_RATE * 100) / 100) < 1e-9 && sx83[0].description.endsWith("($3430)"));
    // event fee $155 — every event except Art of Living + JM, never twice
    state.sales.push({ id: "aol-test", date: "2026-12-05", product_id: state.products[0].id, qty: 0, price_per_unit: 0, event: "Art of Living" });
    const fe0 = state.expenses.length;
    await addEventFees(); await addEventFees();
    const fees = state.expenses.filter(e => /^Event fee — /.test(e.description || ""));
    const feeEv = fees.map(e => e.event);
    ck("event fee: $155 on every event except Art of Living and JM, once each",
       fees.length === EVENT_SALES.length - 1 && state.expenses.length === fe0 + fees.length
       && !feeEv.includes("JM") && !feeEv.includes("Art of Living") && feeEv.includes("Jamhour") && feeEv.includes("SSCC")
       && fees.every(e => e.category === "Exhibitions" && e.description.endsWith("($155)") && Math.abs(e.amount - Math.round(155 / USD_RATE * 100) / 100) < 1e-9),
       fees.length + " fees: " + feeEv.join(","));
    state.sales = state.sales.filter(s => s.id !== "aol-test");
    renderExpenses();
    const cb = document.getElementById("expCatBtns").innerHTML;
    ck("expenses: big category buttons (All + every category with totals)", cb.indexOf('data-c=""') >= 0 && CATEGORIES.every(c => cb.indexOf('data-c="' + esc(c) + '"') >= 0) && cb.indexOf("Exhibitions") >= 0);
    setExpCat("Exhibitions");
    ck("expenses: clicking a category button filters the list", document.getElementById("el_cat").value === "Exhibitions"
       && document.getElementById("expensesTable").innerHTML.indexOf("TOTAL expenses — Exhibitions") >= 0);
    setExpCat("");
    // multi-line expense entry + event => Exhibitions
    const sv = (id, v) => { document.getElementById(id).value = v; };
    const ne0 = state.expenses.length;
    expDraft = []; saveExpDraft();
    sv("ex_date", "2026-12-20"); sv("ex_cat", "Marketing"); sv("ex_cur", "USD"); sv("ex_event", "");
    sv("ex_desc", "Flyers"); sv("ex_amount", "40"); addExpenseLine();
    sv("ex_event", "ZZ Test Event"); sv("ex_desc", "Table rent"); sv("ex_amount", "60"); addExpenseLine();
    sv("ex_event", ""); sv("ex_desc", "Taxi"); sv("ex_amount", "10"); addExpenseLine();
    ck("multi expenses: 3 pending lines, nothing saved yet, date/category kept between lines",
       expDraft.length === 3 && state.expenses.length === ne0 && expDraft[2].date === "2026-12-20" && expDraft[2].category === "Marketing"
       && document.getElementById("expDraftBox").innerHTML.indexOf("Save all expenses (3") >= 0);
    ck("multi expenses: a line with an event is forced to Exhibitions", expDraft[1].category === "Exhibitions");
    updExpLine(2, "event", "ZZ Test Event");
    ck("multi expenses: adding an event on a pending line switches it to Exhibitions", expDraft[2].category === "Exhibitions");
    await saveExpDraftAll();
    const nw = state.expenses.slice(ne0);
    ck("multi expenses: Save all books every line ($ -> EUR, $ in description) and empties the list",
       nw.length === 3 && expDraft.length === 0 && nw.some(e => e.description === "Flyers ($40)" && e.category === "Marketing" && Math.abs(e.amount - Math.round(40 / USD_RATE * 100) / 100) < 1e-9)
       && nw.some(e => e.description === "Table rent ($60)" && e.category === "Exhibitions" && e.event === "ZZ Test Event"));
    const wrong = state.expenses.find(e => e.description === "Table rent ($60)");
    wrong.category = "Marketing";
    await fixEventExpenseCats();
    ck("fix button moves existing event expenses to Exhibitions", wrong.category === "Exhibitions" && eventExpWrongCat().length === 0);
    for (const e of nw) await deleteRow("expenses", e.id);
    state.expenses = state.expenses.filter(e => !/^Event fee — /.test(e.description || ""));
    const t83 = sellAllToday();
    ck("sell-all-today math: cash = sales x 0.89, stock profit = cash - goods (shipping already in expenses)",
       Math.abs(t83.cashIn - t83.sales * 0.89) < 1e-6 && Math.abs(t83.profit - (t83.cashIn - t83.goods)) < 1e-6);
    ck("NET if I sell everything = lifetime net $ + stock profit", Math.abs(t83.total - (lifetimeNetEUR().net * USD_RATE + t83.profit)) < 1e-6);
    const nb84 = sellAllToday().total;
    await addRow("expenses", { date: "2026-12-29", description: "test exp", category: "Other", amount: 100 });
    ck("NET if I sell everything drops with a new expense", Math.abs(sellAllToday().total - (nb84 - 100 * USD_RATE)) < 1e-6);
    await deleteRow("expenses", state.expenses.find(e => e.description === "test exp").id);
    ck("live-site prices: serum $75, donkey soap $13, RETAIL aligned to WEB", WEB_USD.SERUM30 === 75 && RETAIL_USD.SAVONANE === 13 && RETAIL_USD.CRNAT200 === 35);
    await syncLivePrices();
    ck("match-prices button: no gaps left, resellers at -15%", livePriceGaps().length === 0
       && state.pos.filter(x => x.id !== homePos().id).every(x => priceFor(x.id, serum.id) === 63.75));
    // ===== v61: transfer-sheet import → pending list (review before save) =====
    const teta61 = state.pos.find(x => normPosName(x.name) === "teta");
    document.getElementById("ti_to").value = teta61 ? teta61.id : "";
    const preT61 = trfDraft.length;
    const tStock61 = posStockOf(serum.id, teta61.id);
    document.getElementById("ti_paste").value = "SERUM30, 2\nSavon Rond Monoï; 1; Pharma\nUnknown Product XYZ, 5";
    importTransferPaste();
    ck("sheet import: 2 matched rows pending (ref + fuzzy name), unmatched reported",
       trfDraft.length === preT61 + 2
       && trfDraft[preT61].qty === 2 && (prodById(trfDraft[preT61].product_id) || {}).ref === "SERUM30"
       && (globalThis.__alerts || []).some(a => a.indexOf("Unknown Product XYZ") >= 0));
    const lastT61 = trfDraft[trfDraft.length - 1];
    ck("sheet import: reseller column overrides the default destination",
       (posById(lastT61.to) || {}).name === "Pharma St.Rita" && lastT61.from === ""
       && (prodById(lastT61.product_id) || {}).ref === "SAVONMONOI");
    ck("sheet import: stock NOT moved before Save all", posStockOf(serum.id, teta61.id) === tStock61);
    trfDraft.length = preT61; saveTrfDraft(); renderTrfDraft();
    globalThis.__alerts = [];
    // ===== v65: gap summary + sales-sheet import + website price realignment =====
    toggleSmGaps();
    ck("gap summary shows per-seller + everywhere counts",
       document.getElementById("sellerMatrix").innerHTML.indexOf("Gap summary:") >= 0
       && document.getElementById("sellerMatrix").innerHTML.indexOf("every</b> seller") >= 0);
    toggleSmGaps();
    const teta65 = state.pos.find(x => normPosName(x.name) === "teta");
    document.getElementById("si_to").value = teta65.id;
    const preS65 = state.sales.length;
    const tStock65 = posStockOf(serum.id, teta65.id);
    globalThis.__alerts = [];
    await siAddRows(tiSplitText("SERUM30, 2\nSavon Rond Monoï; 1; Pharma; 9.5\nMystery Thing, 4"));
    const s65a = state.sales[state.sales.length - 2], s65b = state.sales[state.sales.length - 1];
    ck("sales sheet: 2 sales imported (list price / line price), unmatched reported",
       state.sales.length === preS65 + 2
       && (prodById(s65a.product_id) || {}).ref === "SERUM30" && s65a.pos_id === teta65.id
       && Number(s65a.price_per_unit) === (priceFor(teta65.id, s65a.product_id) ?? 0)
       && (prodById(s65b.product_id) || {}).ref === "SAVONMONOI" && Number(s65b.price_per_unit) === 9.5
       && (globalThis.__alerts || []).some(a => a.indexOf("Mystery Thing") >= 0));
    ck("sales sheet: stock deducted at the seller", posStockOf(serum.id, teta65.id) === tStock65 - 2);
    // photo-scan path: date override lands on the sale (invoice date, not today)
    const preS74 = state.sales.length;
    await siAddRows(tiSplitText("SAVONKARI, 1, Pharma, 8.5"), { date: "2026-09-30" });
    const s74 = state.sales[state.sales.length - 1];
    ck("sales sheet: opts.date books the invoice's real date",
       state.sales.length === preS74 + 1 && s74.date === "2026-09-30" && Number(s74.price_per_unit) === 8.5);
    // WhatsApp-style paste: timestamp date, "name qty price", "name price" (qty 1), sums + expenses skipped
    globalThis.__alerts = [];
    const preS75 = state.sales.length;
    document.getElementById("si_to").value = homePos().id;
    await siAddRows(tiSplitText(
      "[11:23 AM, 10/25/2026] Mam: Shampooing solide 2 30\nSérum 70\n70+30+30=130\n[12:10 PM, 10/25/2026] Mam: I paid supermarket + food 16+ 24=40"));
    const wa1 = state.sales[state.sales.length - 2], wa2 = state.sales[state.sales.length - 1];
    ck("WhatsApp paste: qty+price and price-only lines parsed, dated from the timestamp",
       state.sales.length === preS75 + 2
       && (prodById(wa1.product_id) || {}).ref === "SHAMPOSOLIDE" && Number(wa1.qty) === 2 && Number(wa1.price_per_unit) === 30
       && (prodById(wa2.product_id) || {}).ref === "SERUM30" && Number(wa2.qty) === 1 && Number(wa2.price_per_unit) === 70
       && wa1.date === "2026-10-25");
    ck("WhatsApp paste: sum line skipped, paid line flagged as expense",
       (globalThis.__alerts || []).some(a => a.indexOf("EXPENSE") >= 0 && a.indexOf("supermarket") >= 0));
    globalThis.__alerts = [];
    // scanSalesPhoto with no key: must reach the key prompt (no TDZ crash from
    // a local const shadowing window.prompt) and bail quietly on cancel
    localStorage.removeItem(LS_GMKEY);
    let askedKey = false;
    globalThis.prompt = (msg) => { askedKey = /gemini/i.test(msg || ""); return null; };
    let photoErr = null;
    try { await scanSalesPhoto({ type: "image/jpeg" }); } catch (e) { photoErr = e; }
    globalThis.prompt = () => null;
    ck("photo scan without a key: asks for it inline, cancel = clean exit",
       photoErr === null && askedKey && !localStorage.getItem(LS_GMKEY));
    // Gemini model discovery: ranks live models (newest flash first), falls back to GM_MODELS offline
    const noFetch = await gmModelsFor("k");                       // fetch undefined here
    globalThis.fetch = async () => ({ ok: true, json: async () => ({ models: [
      { name: "models/gemini-2.5-flash", supportedGenerationMethods: ["generateContent"] },
      { name: "models/gemini-3.5-pro", supportedGenerationMethods: ["generateContent"] },
      { name: "models/gemini-3.5-flash", supportedGenerationMethods: ["generateContent"] },
      { name: "models/gemini-3.6-flash-preview", supportedGenerationMethods: ["generateContent"] },
      { name: "models/gemini-3.5-flash-lite", supportedGenerationMethods: ["generateContent"] },
      { name: "models/gemini-embedding-001", supportedGenerationMethods: ["embedContent"] },
    ] }) });
    const live = await gmModelsFor("k");
    delete globalThis.fetch;
    ck("Gemini models: discovered list ranked newest-flash-first, GM_MODELS fallback offline",
       noFetch.join() === GM_MODELS.join()
       && live[0] === "gemini-3.5-flash" && live[1] === "gemini-3.5-flash-lite"
       && live.indexOf("gemini-embedding-001") < 0);
    // gmGenerate: a 503 (model busy) is retried on the SAME model, then succeeds
    let genCalls = 0;
    globalThis.fetch = async (url) => {
      if (url.indexOf(":generateContent") < 0)
        return { ok: true, json: async () => ({ models: [
          { name: "models/gemini-3.7-flash", supportedGenerationMethods: ["generateContent"] } ] }) };
      genCalls++;
      if (genCalls < 3) return { ok: false, status: 503, json: async () => ({ error: { message: "high demand" } }) };
      return { ok: true, json: async () => ({ candidates: [{ content: { parts: [{ text: "{\"lines\":[]}" }] } }] }) };
    };
    const gen = await gmGenerate("k", {});
    delete globalThis.fetch;
    ck("gmGenerate: retries the busy model (503 x2 then OK on attempt 3)",
       genCalls === 3 && gen && Array.isArray(gen.lines));
    // gmGenerate: non-retryable 400 fails fast with the API message
    globalThis.fetch = async (url) => url.indexOf(":generateContent") < 0
      ? { ok: true, json: async () => ({ models: [
          { name: "models/gemini-3.7-flash", supportedGenerationMethods: ["generateContent"] } ] }) }
      : { ok: false, status: 400, json: async () => ({ error: { message: "API key not valid" } }) };
    let genErr = "";
    try { await gmGenerate("k", {}); } catch (e) { genErr = e.message || String(e); }
    delete globalThis.fetch;
    ck("gmGenerate: 400 fails fast and surfaces Google's message",
       genErr.indexOf("400") >= 0 && genErr.indexOf("API key not valid") >= 0);
    // v76: history panel describes what actually happened, undo greys it out
    await addRow("sales", { date: todayISO(), product_id: serum.id, pos_id: teta65.id, qty: 3, price_per_unit: 12.5 });
    const hh = histHtml();
    ck("history panel: newest action described in plain words (+ sale: 3× … 12.50)",
       hh.indexOf("sale: 3×") >= 0 && hh.indexOf("12.50") >= 0 && hh.indexOf("↶ Undo") >= 0
       && hh.indexOf("↷ Redo") < 0);
    ck("history panel: edits show field old → new",
       opDesc({ type: "update", kind: "sales", id: "x", prev: { qty: 3 }, next: { qty: 5 } }).indexOf("qty 3 → 5") >= 0);
    await appUndo();
    ck("history panel: undone group offered as Redo", histHtml().indexOf("↷ Redo") >= 0);
    await appRedo();
    ck("history roundtrip: redo restores the sale",
       state.sales.some(s => s.product_id === serum.id && s.pos_id === teta65.id && Number(s.qty) === 3 && Number(s.price_per_unit) === 12.5));
    globalThis.__alerts = [];
    await realignPrices();
    const sav65 = state.products.find(p => p.ref === "SAVONMONOI");
    const pharma65 = state.pos.find(x => normPosName(x.name).indexOf("pharma") >= 0);
    ck("realign: Home = website price, resellers = −15% (serum $70 → $59.50)",
       priceFor(homePos().id, serum.id) === RETAIL_USD[serum.ref]
       && priceFor(teta65.id, serum.id) === Math.round(RETAIL_USD[serum.ref] * 0.85 * 100) / 100);
    ck("realign: Pharma's existing sales re-priced to her list (9.5 → list = 0.85 x $11 site price)",
       state.sales.some(s => s.pos_id === pharma65.id && s.product_id === sav65.id
         && Number(s.price_per_unit) === priceFor(pharma65.id, sav65.id)) && priceFor(pharma65.id, sav65.id) === 9.35);
    ck("realign: LIVE site price wins (Bain Moussant $30, not the old $27)",
       priceFor(homePos().id, (state.products.find(p => p.ref === "BAINMOUSSANT500") || {}).id) === 30);
    // true-cost table + fixed vs loaded cost distinction
    document.getElementById("be_ship").value = "3430";
    renderBreakEven();
    const bp66 = document.getElementById("beProd").innerHTML;
    ck("TOTAL-cost table: goods + shipping + overhead + reseller column",
       ["TOTAL cost $/u", "Mkting + boost $/u", "FINAL net profit /u (direct)", "via reseller −15%"].every(c => bp66.indexOf(c) >= 0));
    ck("TOTAL-profit columns: stock cost + final profit direct/reseller, TOTAL row under header",
       ["Total cost", "TOTAL final profit (direct)", "(via reseller)", "TOTAL if the whole invoice sells"].every(c => bp66.indexOf(c) >= 0)
       && (bp66.split("<tr")[2] || "").indexOf("TOTAL if the whole invoice sells") >= 0);
    // v78.1: VAT/commission inside TOTAL cost + grand totals with the final %
    document.getElementById("be_comm").value = "11";
    renderBreakEven();
    const bp78 = document.getElementById("beProd").innerHTML;
    ck("TOTAL-cost table: VAT column, serum VAT = 8.25 (11% of the live $75)",
       bp78.indexOf("VAT $/u") >= 0 && bp78.indexOf("8.25") >= 0);
    const totRow78 = bp78.split("<tr")[2] || "";
    ck("TOTAL row: grand total cost + TOTAL final profit with overall final %",
       totRow78.indexOf("%") >= 0 && /·\s*-?\d/.test(totRow78.replace(/<[^>]*>/g, " ")));
    document.getElementById("be_comm").value = "11";
    renderBreakEven();
    // v80.1: CSV export of the profitability table
    const csvR = beProdRows();
    ck("profitability CSV: header + every priced invoice product + TOTAL row with %",
       csvR.length > 30 && csvR[0][0] === "Product" && csvR[0].length === 16
       && String(csvR[csvR.length - 1][0]).indexOf("TOTAL") === 0
       && String(csvR[csvR.length - 1][14]).indexOf("%") > 0);
    // v81: Total sale + % margin columns
    ck("CSV: Total sale $ and % margin columns, TOTAL row sale = sum of rows",
       csvR[0][11] === "Total sale $" && csvR[0][14] === "% margin"
       && Math.abs(Number(csvR[csvR.length - 1][11]) - csvR.slice(1, -1).reduce((a, r) => a + Number(r[11]), 0)) < 0.5);
    const bp81 = document.getElementById("beProd").innerHTML;
    ck("profitability table: Total sale column + % margin in TOTAL profit column",
       bp81.indexOf("Total sale $") >= 0 && bp81.indexOf("TOTAL final profit (direct) · % margin") >= 0
       && (bp81.split("<tr")[2] || "").split("<td").length === 15);
    // ===== v80: price simulator — instant what-if, nothing saved until Apply =====
    renderSim();
    const st80 = document.getElementById("simTable").innerHTML;
    ck("simulator: same columns, editable sale prices, TOTAL row",
       ["Sale $/u (type to test)", "FINAL net profit", "TOTAL cost $/u", "simSet(", "TOTAL if the whole invoice sells", "Total sale $"].every(c => st80.indexOf(c) >= 0));
    const simBase = priceFor(homePos().id, serum.id);
    simSet(serum.id, String(simBase + 10));
    ck("simulated price recalcs instantly, REAL list untouched",
       SIM[serum.id] === simBase + 10 && priceFor(homePos().id, serum.id) === simBase
       && document.getElementById("simSummary").innerHTML.indexOf("difference") >= 0
       && document.getElementById("simTable").innerHTML.indexOf("now") >= 0);
    simReset();
    ck("reset clears the simulation", Object.keys(SIM).length === 0);
    simSet(serum.id, String(simBase + 10));
    await simApply();
    ck("apply: Home price + all resellers at −15%, simulation cleared",
       priceFor(homePos().id, serum.id) === simBase + 10
       && priceFor(teta65.id, serum.id) === Math.round((simBase + 10) * 0.85 * 100) / 100
       && Object.keys(SIM).length === 0);
    UNDO_LAST = 0;
    await appUndo();
    ck("apply is undoable: prices back to before", priceFor(homePos().id, serum.id) === simBase);
    applyHideables();
    hideMnt("oldexp55");
    ck("data-hideable: 55-expenses import bar removable + persisted",
       HIDDEN.mnt.includes("oldexp55") && JSON.parse(localStorage.getItem("lanea-hidden")).mnt.includes("oldexp55"));
    HIDDEN.mnt = HIDDEN.mnt.filter(k => k !== "oldexp55"); saveHidden(); applyHideables();
    // real-profit column in the matrix (minimisable, default ON)
    renderSellerMatrix();
    const smRP = document.getElementById("sellerMatrix").innerHTML;
    ck("matrix: Real profit column for Home AND sellers (default ON)",
       SM_PROFIT === true && smRP.indexOf("Real profit ($)") >= 0 && smRP.indexOf("hreal") >= 0
       && document.getElementById("smBtns").innerHTML.indexOf("Minimise Real profit") >= 0);
    toggleSmProfit();
    ck("matrix: Real profit column minimises", SM_PROFIT === false
       && document.getElementById("sellerMatrix").innerHTML.indexOf("Real profit ($)") < 0);
    toggleSmProfit();
    document.getElementById("be_ship").value = "";
    renderBreakEven();
    // price-bar buttons removable with x
    renderPriceList();
    ck("price bar: Prefill + Set-ALL have remove-x", document.getElementById("plBar").innerHTML.indexOf("hideMnt('prefill')") >= 0
       && document.getElementById("plBar").innerHTML.indexOf("hideMnt('alignbar')") >= 0);
    HIDDEN.mnt.push("prefill"); renderPriceList();
    ck("x removes the Prefill button from the price bar", document.getElementById("plBar").innerHTML.indexOf("prefillPrices()") < 0);
    HIDDEN.mnt = HIDDEN.mnt.filter(k => k !== "prefill"); saveHidden(); renderPriceList();
    ck("realign: Invité soaps now priced $3 (not reported missing)",
       !(globalThis.__alerts || []).some(a => a.indexOf("NOT FOUND") >= 0 && a.indexOf("Invit") >= 0));
    globalThis.__alerts = [];
    // hide-$0 toggle: ON by default, échantillons hidden, présentoirs kept, click shows all
    renderSellerMatrix();
    const freeP65 = state.products.find(p => {
      const hp65 = homePos();
      const price = (priceFor(hp65.id, p.id) ?? ((p.ref && RETAIL_USD[p.ref]) || 0));
      return !(price > 0) && (productCalc(p).iq + productCalc(p).purQty) > 0
        && prodShort(p).toLowerCase().indexOf("présentoir") < 0 && prodShort(p).toLowerCase().indexOf("presentoir") < 0;
    });
    ck("hide-$0 is ON by default and hides a real $0 product", SM_HIDEFREE === true
       && (!freeP65 || document.getElementById("sellerMatrix").innerHTML.indexOf(prodLabel(freeP65)) < 0),
       freeP65 ? prodShort(freeP65) : "no $0 product in data");
    toggleSmFree();
    ck("toggle shows the $0 products again", SM_HIDEFREE === false
       && (!freeP65 || document.getElementById("sellerMatrix").innerHTML.indexOf(prodLabel(freeP65)) >= 0));
    toggleSmFree();
    // ===== v70: Oct placements — 2 new resellers, 91 units Home → consignment =====
    const hp70 = homePos();
    const preHome70 = state.products.reduce((a, p) => a + posStockOf(p.id, hp70.id), 0);
    const preTrf70 = state.transfers.length;
    await importNewPlacements();
    const rosy70 = state.pos.find(x => normPosName(x.name).indexOf("rosy") >= 0);
    const pasc70 = state.pos.find(x => normPosName(x.name).indexOf("pascale") >= 0);
    const sumAt70 = pid => state.products.reduce((a, p) => a + posStockOf(p.id, pid), 0);
    ck("placements: both resellers created, 20 + 71 units with them", !!rosy70 && !!pasc70
       && sumAt70(rosy70.id) === 20 && sumAt70(pasc70.id) === 71, (rosy70 && sumAt70(rosy70.id)) + "/" + (pasc70 && sumAt70(pasc70.id)));
    ck("placements: Home gave exactly 91 units, transfers dated 24–26 Oct",
       preHome70 - state.products.reduce((a, p) => a + posStockOf(p.id, hp70.id), 0) === 91
       && state.transfers.length === preTrf70 + 80
       && state.transfers.some(t => t.date === "2026-10-26" && t.pos_id === pasc70.id));
    await importNewPlacements();
    ck("placements re-run blocked", state.transfers.length === preTrf70 + 80
       && (globalThis.__alerts || []).some(a => a.indexOf("already imported") >= 0));
    globalThis.__alerts = [];
    // ===== v73: invoice-37 fixer + transfer history has its own renderer =====
    const pasc73 = state.pos.find(x => normPosName(x.name).indexOf("pascale") >= 0);
    ck("invoice 37 now lands as 2× Crème de Nuit (data fixed)",
       state.transfers.some(t => t.pos_id === pasc73.id && t.date === "2026-10-26"
         && (prodById(t.product_id) || {}).ref === "CRENUI100" && Number(t.qty) === 2)
       && !state.transfers.some(t => t.pos_id === pasc73.id && (prodById(t.product_id) || {}).ref === "ECOLCN500"));
    const eco73 = state.products.find(p => p.ref === "ECOLCN500");
    await addRow("transfers", { date: "2026-10-26", product_id: eco73.id, pos_id: pasc73.id, qty: 2 }); // simulate old wrong import
    const nuit73 = () => state.transfers.filter(t => t.pos_id === pasc73.id && (prodById(t.product_id) || {}).ref === "CRENUI100")
      .reduce((a, t) => a + Number(t.qty), 0);
    const preNuit73 = nuit73();
    await fixInv37();
    ck("fixer swaps the wrong recharge rows into Crème de Nuit",
       !state.transfers.some(t => t.pos_id === pasc73.id && t.product_id === eco73.id && t.date === "2026-10-26")
       && nuit73() === preNuit73 + 2);
    await deleteRow("transfers", state.transfers.filter(t => t.pos_id === pasc73.id
       && (prodById(t.product_id) || {}).ref === "CRENUI100").slice(-1)[0].id); // undo the simulated extra
    renderTransferLog();
    ck("transfer history renders again (own renderer)",
       document.getElementById("transfersLog").innerHTML.indexOf("<table>") >= 0
       && document.getElementById("transferCount").textContent.indexOf("transfer") >= 0);
    // ===== v74: prices automatically ON (website at Home, −15% at resellers) =====
    const freshPos74 = await addRow("pos", { name: "Fresh Seller 74" });
    const serumWeb74 = (typeof WEB_USD !== "undefined" && WEB_USD["SERUM30"] !== undefined) ? WEB_USD["SERUM30"] : RETAIL_USD["SERUM30"];
    ck("a brand-new reseller is priced automatically at −15%",
       priceFor(freshPos74.id, serum.id) === Math.round(serumWeb74 * 0.85 * 100) / 100
       && priceFor(homePos().id, serum.id) > 0);
    await upsertPosPrice(freshPos74.id, serum.id, 99);
    ck("a saved price always beats the automatic default", priceFor(freshPos74.id, serum.id) === 99);
    await deleteRow("pos", freshPos74.id);
    // ===== v71: tidy resellers + stock-holders sort before empty POS =====
    await addRow("pos", { name: "Pharmacie 9 Empty" });
    const empty71 = state.pos.find(x => x.name === "Pharmacie 9 Empty");
    const rosy71 = state.pos.find(x => normPosName(x.name).indexOf("rosy") >= 0);
    const ord71 = sortedPos().map(x => x.id);
    ck("resellers WITH stock sort before empty ones", ord71.indexOf(rosy71.id) < ord71.indexOf(empty71.id));
    await tidyResellers();
    ck("tidy: short names kept + empty resellers deleted",
       state.pos.some(x => x.name === "Rosy") && state.pos.some(x => x.name === "Pascale")
       && !state.pos.some(x => x.name === "Pharmacie 9 Empty"));
    // ===== v72: inventory grid per-location buttons =====
    renderInvGrid();
    ck("inventory grid: location buttons render", document.getElementById("igBtns").innerHTML.indexOf("All locations") >= 0
       && document.getElementById("igBtns").innerHTML.indexOf("setIgPos(") >= 0);
    const teta72 = state.pos.find(x => normPosName(x.name) === "teta");
    setIgPos(teta72.id);
    const ig72 = document.getElementById("invGrid").innerHTML;
    ck("inventory grid: single-location view shows only that column",
       IG_POS === teta72.id && ig72.indexOf(">Teta<") >= 0 && ig72.indexOf(">Home<") < 0);
    setIgPos("");
    ck("inventory grid: back to all locations", IG_POS === null
       && document.getElementById("invGrid").innerHTML.indexOf(">Home<") >= 0);
    // ===== v50: recurring end_date + the 3 payment rules (date-independent) =====
    const mc50 = (sYm, eYm) => {
      const t = todayISO().slice(0, 7);
      const hi = (eYm && eYm < t) ? eYm : t;
      const [sy, sm] = sYm.split("-").map(Number), [hy, hm] = hi.split("-").map(Number);
      return Math.max(0, (hy - sy) * 12 + (hm - sm) + 1);
    };
    await addMyRecurring();
    ck("3 recurring rules created", ["Shopify ($27.7)", "Ad Libitum ($700)", "Qudra ($800)"].every(d => state.recurring_expenses.some(r => r.description === d)));
    const ad50 = state.expenses.filter(e => e.description === "Ad Libitum ($700)");
    ck("Ad Libitum booked Oct 2025 – Jul 2026 only (end_date respected)",
       ad50.length === mc50("2025-10", "2026-07") && ad50.every(e => e.date >= "2025-10-01" && e.date <= "2026-07-31"), ad50.length + " rows");
    const qd50 = state.expenses.filter(e => e.description === "Qudra ($800)");
    ck("Qudra booked from Sept 2026, none after Dec", qd50.length === mc50("2026-09", "2026-12") && qd50.every(e => e.date >= "2026-09-01" && e.date <= "2026-12-31"), qd50.length + " rows");
    const mp50 = state.expenses.filter(e => e.description === "Shopify ($27.7)");
    ck("27.7 open-ended since Aug 2025", mp50.length === mc50("2025-08", null), mp50.length + " rows");
    await addMyRecurring();
    ck("recurring rules re-run blocked", state.recurring_expenses.filter(r => r.description === "Qudra ($800)").length === 1
       && (globalThis.__alerts || []).some(a => a.indexOf("already exist") >= 0));
    globalThis.__alerts = [];
    // ===== v50.1: dedupe old Adlibitum/Shopify rows + inline expense edit =====
    await addRow("expenses", { date: "2025-12-01", description: "Shopify Dec 2025 ($27.7)", category: "Shopify Website", amount: 24.09 });
    await addRow("expenses", { date: "2025-11-01", description: "Shopify November 2025 ($8.85)", category: "Shopify Website", amount: 7.7 });
    await addRow("expenses", { date: "2026-01-01", description: "Adlibitum (January 2026) ($1000)", category: "Marketing", amount: 869.57 });
    await addRow("expenses", { date: "2026-02-01", description: "Adlibitum (Fev 2026) ($700)", category: "Marketing", amount: 608.7 });
    const m1000n = new Set(state.expenses.filter(e => /^Adlibitum .*\(\$1000\)$/.test(e.description || "")).map(e => String(e.date).slice(0, 7))).size;
    await cleanRecurringDupes();
    ck("dedupe: old Shopify/Adlibitum rows gone (incl. the $8.85 one — all Shopify = 27.7)",
       !state.expenses.some(e => /^(Shopify .+\(\$[0-9.]+\)|Adlibitum .*\(\$(700|1000)\))$/.test(e.description || ""))
       && state.recurring_expenses.some(r => r.description === "Shopify ($27.7)"));
    ck("dedupe: one $300 extra per $1000 month", state.expenses.filter(e => (e.description || "").indexOf("Ad Libitum extra") === 0).length === m1000n, m1000n + " expected");
    ck("dedupe: 27.7 rule is Shopify / Shopify Website", state.recurring_expenses.some(r => r.description === "Shopify ($27.7)" && r.category === "Shopify Website"));
    await cleanRecurringDupes();
    ck("dedupe re-run reports clean", (globalThis.__alerts || []).some(a => a.indexOf("already clean") >= 0));
    globalThis.__alerts = [];
    const ex51 = state.expenses.find(e => e.description === "Qudra ($800)");
    expEditStart(ex51.id);
    ck("inline editor opens on the Expenses page", document.getElementById("expensesTable").innerHTML.indexOf("expEditSave") >= 0);
    // v81: supplier invoices visible in Expenses — read-only, NOT in the expense totals
    const exInv = document.getElementById("expensesTable").innerHTML;
    ck("Expenses page: goods invoices listed read-only (chip + ref + units, no Del button on them)",
       exInv.indexOf("Goods invoice") >= 0 && exInv.indexOf("FA050897") >= 0
       && exInv.indexOf("in COGS — not in totals") >= 0);
    const tInv81 = state.purchases.reduce((a, u) => a + Number(u.qty) * Number(u.unit_cost), 0);
    const tExp81 = state.expenses.reduce((a, e) => a + Number(e.amount), 0);
    ck("Expenses page: TOTAL expenses excludes invoices; TOTAL money out = expenses + goods",
       exInv.indexOf("TOTAL money out") >= 0 && exInv.indexOf(showE(tExp81 + tInv81)) >= 0
       && exInv.indexOf(showE(tExp81)) >= 0);
    document.getElementById("ee_desc").value = "Qudra renamed test";
    document.getElementById("ee_amt").value = "700";
    document.getElementById("ee_date").value = ex51.date;
    document.getElementById("ee_cat").value = "Marketing";
    await expEditSave(ex51.id);
    ck("inline save updates the row in place ($ entry → € booked, $ kept in description)", state.expenses.some(e => e.id === ex51.id && e.description === "Qudra renamed test ($700)" && Math.abs(Number(e.amount) - 700 / USD_RATE) < 0.01) && EXP_EDIT === null);
    await updateRow("expenses", ex51.id, { description: "Qudra ($800)", amount: 695.65 });
    expEditStart(ex51.id);
    ck("edit box shows the amount in $ (800, not €695.65) and description without the ($) tag",
       document.getElementById("expensesTable").innerHTML.indexOf('value="800"') >= 0
       && document.getElementById("expensesTable").innerHTML.indexOf('value="Qudra"') >= 0);
    document.getElementById("ee_desc").value = "Qudra"; document.getElementById("ee_amt").value = "800";
    document.getElementById("ee_date").value = ex51.date; document.getElementById("ee_cat").value = "Marketing";
    await expEditSave(ex51.id);
    ck("saving an unchanged $ amount keeps the booked € exactly", state.expenses.some(e => e.id === ex51.id && e.description === "Qudra ($800)" && Number(e.amount) === 695.65));
    await updateRow("expenses", ex51.id, { description: "Qudra ($800)", amount: 695.65 });
    // ===== v49: Apr–Jun pre-baseline history (records only, Home stock pinned) =====
    const h49 = homePos();
    const serum49 = state.products.find(p => p.ref === "SERUM30");
    const preH49 = posStockOf(serum49.id, h49.id);
    const preS49 = state.sales.length, preG49 = state.gifts.length, preE49 = state.expenses.length;
    await importOldMayJun();
    ck("Apr–Jun: 86 sales + 26 gifts imported", state.sales.length === preS49 + 86 && state.gifts.length === preG49 + 26,
       (state.sales.length - preS49) + " sales, " + (state.gifts.length - preG49) + " gifts");
    ck("Apr–Jun: 10 expenses totalling €1,447.78", state.expenses.length === preE49 + 10
       && Math.abs(OLD_SALES_MAYJUN.expenses.reduce((a, e) => a + e.amount, 0) - 1447.78) < 0.05);
    ck("Apr–Jun: revenue $2,409 at message prices", OLD_SALES_MAYJUN.sales.reduce((a, l) => a + l.qty * l.price, 0) === 2409);
    ck("Apr–Jun: Home stock PINNED (serum unchanged)", posStockOf(serum49.id, h49.id) === Math.max(preH49, 0),
       preH49 + "->" + posStockOf(serum49.id, h49.id));
    ck("Apr–Jun: gift notes carry the names (Joyce Maroun, Mr Saliba)",
       state.gifts.some(g => g.note === "Joyce Maroun") && state.gifts.some(g => g.note === "Mr Saliba"));
    await importOldMayJun();
    ck("Apr–Jun: re-run blocked", state.sales.length === preS49 + 86
       && (globalThis.__alerts || []).some(a => a.indexOf("already imported") >= 0));
    globalThis.__alerts = [];
    // ===== v48: delete-x on maintenance buttons + hide pages (order-independent) =====
    renderMaintenance();
    const mb48 = () => document.getElementById("mntBox").innerHTML;
    ck("maintenance buttons carry a remove-x", mb48().indexOf("hideMnt(") >= 0);
    hideMnt("consolidate");
    ck("x removes the consolidate button", mb48().indexOf("consolidateInventories()") < 0);
    hideMnt("fixteta");
    ck("x removes fixTeta too", mb48().indexOf("fixTetaPrices()") < 0);
    renderTabToggles();
    ck("Settings page toggles render", document.getElementById("tabToggles").innerHTML.indexOf("toggleTabVis") >= 0);
    toggleTabVis("los", false);
    ck("hidden page persisted to localStorage", JSON.parse(localStorage.getItem("lanea-hidden")).tabs.indexOf("los") >= 0);
    showEverything();
    const hid48 = JSON.parse(localStorage.getItem("lanea-hidden"));
    ck("restore clears pages + removed buttons", hid48.mnt.length === 0 && hid48.tabs.length === 0 && mb48().indexOf("fixTetaPrices()") >= 0);
    // v82 events: exhibition sales tagged with an event name
    {
      const nc82 = window.niceConfirm; window.niceConfirm = async () => true;
      const refs82 = new Set(state.products.map(p => p.ref));
      const need82 = EVENT_SALES.flatMap(ev => [...ev.lines, ...(ev.gifts || [])].map(l => l.ref)).filter(r => !refs82.has(r));
      for (const r of [...new Set(need82)]) await addRow("products", { name: r, ref: r });
      await importEventSales();
      const ev82 = n => state.sales.filter(s => s.event === n);
      const rev82 = n => ev82(n).reduce((a, s) => a + s.qty * s.price_per_unit, 0);
      const u82 = n => ev82(n).reduce((a, s) => a + s.qty, 0);
      ck("event import: TheSmallville 9 units $164", u82("TheSmallville") === 9 && Math.abs(rev82("TheSmallville") - 164) < 0.01, u82("TheSmallville") + "/" + rev82("TheSmallville"));
      ck("event import: SSCC 37 units $336", u82("SSCC") === 37 && Math.abs(rev82("SSCC") - 336) < 0.01, u82("SSCC") + "/" + rev82("SSCC"));
      ck("event import: Toi moi et le chien 19 units $475", u82("Toi moi et le chien") === 19 && Math.abs(rev82("Toi moi et le chien") - 475) < 0.01, u82("Toi moi et le chien") + "/" + rev82("Toi moi et le chien"));
      ck("event import: JM 35 units $734", u82("JM") === 35 && Math.abs(rev82("JM") - 734) < 0.01, u82("JM") + "/" + rev82("JM"));
      ck("event import: Yarziyyat 24 units $547", u82("Yarziyyat") === 24 && Math.abs(rev82("Yarziyyat") - 547) < 0.01, u82("Yarziyyat") + "/" + rev82("Yarziyyat"));
      const gTm = state.gifts.filter(g => /Toi moi et le chien/.test(g.note || ""));
      ck("event import: Toi moi et le chien 5 free items as gifts", gTm.reduce((a, g) => a + g.qty, 0) === 5, gTm.length);
      ck("event import: Backyard 114 units $1866", u82("Backyard") === 114 && Math.abs(rev82("Backyard") - 1866) < 0.01, u82("Backyard") + "/" + rev82("Backyard"));
      ck("event import never creates products", !state.products.some(p => p.ref === "CREMNAT200" || p.ref === "SAVBARBE75"));
      ck("Backyard sales keep their own day dates", new Set(ev82("Backyard").map(s => s.date)).size === 7);
      ck("Backyard broken gel douche logged as a loss", (state.losses || []).some(x => /Backyard/.test(x.reason || "") && (prodById(x.product_id) || {}).ref === "GELLIMFLEUR100"));
      ck("Backyard gift dated 13/12", state.gifts.some(g => g.note === "Cadeau \u2014 Backyard" && g.date === "2026-12-13"));
      ck("event import: Jamhour 72 units $1317", u82("Jamhour") === 72 && Math.abs(rev82("Jamhour") - 1317) < 0.01, u82("Jamhour") + "/" + rev82("Jamhour"));
      ck("Jamhour sales keep their 18/19/20 Dec dates", ["2026-12-18","2026-12-19","2026-12-20"].every(d => ev82("Jamhour").some(s => s.date === d)));
      ck("event import: Brumana 79 units $1540", u82("Brumana") === 79 && Math.abs(rev82("Brumana") - 1540) < 0.01, u82("Brumana") + "/" + rev82("Brumana"));
      ck("event import: The Good Thymes 6 units $101.15 (-15%)", u82("The Good Thymes") === 6 && Math.abs(rev82("The Good Thymes") - 101.15) < 0.01, u82("The Good Thymes") + "/" + rev82("The Good Thymes"));
      const bx82 = state.expenses.filter(x => x.event === "Brumana" && !/^Event fee/.test(x.description || ""));
      ck("Brumana food expenses booked ($34, tagged, $ suffix)", bx82.length === 3 && bx82.some(x => x.description === "Food \u2014 cr\u00eape \u2014 Brumana Day 1 ($12)"), bx82.map(x => x.description).join("|"));
      ck("Brumana 2 small-soap gifts", state.gifts.filter(g => /Brumana/.test(g.note || "")).length === 2);
      {
        const gt = state.sales.filter(s => s.event === "The Good Thymes");
        for (const s of gt) await deleteRow("sales", s.id);
        const hp = homePos(), byR = r => state.products.find(p => p.ref === r).id;
        for (const l of EVENT_SALES.find(e => e.event === "The Good Thymes").replaces)
          await addRow("sales", { date: "2026-12-26", pos_id: hp.id, product_id: byR(l.ref), qty: l.qty, price_per_unit: l.price, event: "The Good Thymes" });
        ck("old full-price Good Thymes = $119 before fix", Math.abs(rev82("The Good Thymes") - 119) < 0.01);
        await importEventSales();
        ck("re-import swaps old-price lines for -15% (no doubling)", u82("The Good Thymes") === 6 && Math.abs(rev82("The Good Thymes") - 101.15) < 0.01, u82("The Good Thymes") + "/" + rev82("The Good Thymes"));
      }
      const n82 = state.sales.length, g82 = state.gifts.length, x82 = state.expenses.length;
      await importEventSales();
      ck("event import is idempotent", state.sales.length === n82 && state.gifts.length === g82 && state.expenses.length === x82);
      await addRow("expenses", { date: "2026-12-26", description: "SSCC stand", category: "Exhibitions", amount: 50, event: "SSCC" });
      renderEvents();
      const et82 = document.getElementById("eventsTable").innerHTML;
      ck("Events table lists all events + TOTAL", et82.indexOf("SSCC") >= 0 && et82.indexOf("TheSmallville") >= 0 && et82.indexOf("Toi moi et le chien") >= 0 && et82.indexOf("JM") >= 0 && et82.indexOf("Yarziyyat") >= 0 && et82.indexOf("TOTAL — " + EVENT_SALES.length + " events") >= 0 && et82.indexOf("Backyard") >= 0);
      const names82 = () => eventNames();
      const top82 = document.getElementById("eventsTop").innerHTML;
      ck("event best-sellers: petits savons merged into one row", (top82.match(/Petit savon<\/b> \(all scents\)/g) || []).length === 1 && top82.indexOf("Savon Rond Invité") < 0);
      ck("event best-sellers: one column per event + ★ #1", names82().every(n => top82.indexOf(n) >= 0) && top82.indexOf("★") >= 0);
      ck("event best-sellers: top-3 chips per event", document.getElementById("eventsTopChips").innerHTML.indexOf("1. ") >= 0);
      ck("petit savon priced $3, cost 0", priceFor(homePos().id, state.products.find(p => p.ref === "SAVRIALOE").id) === 3);
      const st82 = eventStats("SSCC");
      const fee82 = state.expenses.filter(x => x.event === "SSCC" && /^Event fee/.test(x.description || "")).reduce((t, x) => t + Number(x.amount), 0);
      ck("event net = gross − event expenses", Math.abs(st82.net - (st82.gross - 50 - fee82)) < 1e-9 && Math.abs(st82.exp - 50 - fee82) < 1e-9);
      document.getElementById("sl_event").value = "SSCC"; renderSales();
      ck("sales log filters by event", document.getElementById("salesTable").innerHTML.indexOf("🎪 SSCC") >= 0
        && document.getElementById("salesTable").innerHTML.indexOf("🎪 TheSmallville") < 0);
      document.getElementById("sl_event").value = "";
      ck("maintenance event button disappears once imported", document.getElementById("mntBox").innerHTML.indexOf("importEventSales()") < 0 || (renderMaintenance(), document.getElementById("mntBox").innerHTML.indexOf("importEventSales()") < 0));
      // a line added later is booked alone (one more Coquelicot), never doubling the rest
      const coq83 = state.sales.find(s => s.event === "TheSmallville" && (prodById(s.product_id) || {}).ref === "SAVONCOQ");
      await deleteRow("sales", coq83.id);
      ck("deficit after dropping a line = just that line", eventDeficits().length === 1 && eventDeficits()[0].sales.length === 1 && eventDeficits()[0].sales[0].ref === "SAVONCOQ");
      await importEventSales();
      ck("re-import restores only the missing line", u82("TheSmallville") === 9 && Math.abs(rev82("TheSmallville") - 164) < 0.01 && !eventDeficits().length);
      // per-sale event picker in the daily report
      draft.sales.push({ date: selectedDay, pos_id: state.pos[0].id, product_id: state.products[0].id, qty: 1, price_per_unit: 10 });
      const di83 = draft.sales.length - 1;
      setSaleEvent(di83, "SSCC");
      ck("per-sale event set on the draft line", draft.sales[di83].event === "SSCC");
      ck("report shows the Event per sale section", document.getElementById("reportBody").innerHTML.indexOf("setSaleEvent(") >= 0);
      setSaleEvent(di83, "");
      ck("per-sale event cleared with none", !("event" in draft.sales[di83]));
      draft.sales.splice(di83, 1); saveDraft();
      window.niceConfirm = nc82;
    }
    __RESULTS.push("DONE");
  } catch (e) {
    __RESULTS.push("EXCEPTION: " + e + " | " + (e && e.stack ? e.stack : ""));
    __RESULTS.push("DONE");
  }
})();
"""

# static check: any direct property access on getElementById must target an id
# that exists in the HTML (the DOM stubs auto-create elements, a real browser
# returns null and the whole app goes blank — this caught us once)
ids_in_html = set(re.findall(r'id="([^"]+)"', html))
direct = re.findall(r'document\.getElementById\("([^"]+)"\)\s*\.\s*(?:value\s*=|addEventListener|textContent\s*=)', app_js)
missing = sorted(set(d for d in direct if d not in ids_in_html))
print(("PASS" if not missing else "FAIL") + " static: unguarded DOM access only on existing ids" + ("" if not missing else " -- MISSING: " + ", ".join(missing)))

ctx = quickjs.Context()
ctx.eval(stubs)
ctx.eval(data_js)
ctx.eval(app_js)
ctx.eval(test_js)
# flush microtasks
for _ in range(10000):
    if not ctx.execute_pending_job():
        break
res = json.loads(ctx.eval("JSON.stringify(__RESULTS)"))
for line in res:
    print(line)
