const path = require("path");
const pptxgen = require("pptxgenjs");
const React = require("react");
const ReactDOMServer = require("react-dom/server");
const sharp = require("sharp");
const fa = require("react-icons/fa");
const { applyTheme } = require("/root/.claude/skills/synced/b02e7628-446f-4445-a7f0-b36f55258d91_0e32dd08-ad10-4d49-a421-77646872d41a/pptx/scripts/apply_theme.js");

const D = path.join(__dirname, "assets");  // 圖片、影片素材
const P = (f) => path.join(D, f);
const HEX = {
  dk1: "1B1F24", lt1: "FFFFFF", dk2: "39424C", lt2: "EEF1F3",
  accent1: "00A86B", accent2: "FF6B2C", accent3: "8A96A3", accent4: "3D7BD9", accent5: "FFC23D", accent6: "C0392B",
  hlink: "3D7BD9", folHlink: "8A96A3",
};
const THEME = { name: "Fire Evac", headFontFace: "Microsoft JhengHei", bodyFontFace: "Microsoft JhengHei", colors: HEX };

async function icon(Comp, color, size = 256) {
  const svg = ReactDOMServer.renderToStaticMarkup(React.createElement(Comp, { color: "#" + color, size: String(size) }));
  return "image/png;base64," + (await sharp(Buffer.from(svg)).png().toBuffer()).toString("base64");
}

(async () => {
  const pres = new pptxgen();
  pres.layout = "LAYOUT_16x9";
  pres.title = "火場避難動態指引系統";
  pres.author = "小心炎上";
  pres.company = "國立中央大學";
  pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
  const C = pres.SchemeColor;

  pres.defineSlideMaster({
    title: "COVER_DARK",
    background: { color: HEX.dk1 },
    objects: [
      { placeholder: { options: { name: "title", type: "title", x: 0.5, y: 1.55, w: 4.75, h: 1.2, fontSize: 32, bold: true, color: C.background1, valign: "top", align: "left", margin: 0 }, text: "" } },
      { placeholder: { options: { name: "body", type: "body", x: 0.5, y: 2.85, w: 4.4, h: 0.8, fontSize: 16, color: C.accent1, valign: "top", margin: 0 }, text: "" } },
    ],
  });
  const footer = (dark) => ([
    { text: { text: "小心炎上｜火場避難動態指引系統", options: { x: 0.5, y: 5.22, w: 5, h: 0.28, fontSize: 9, color: C.accent3, margin: 0, isTextBox: true } } },
  ]);
  pres.defineSlideMaster({
    title: "CONTENT",
    background: { color: HEX.lt1 },
    objects: [
      { placeholder: { options: { name: "title", type: "title", x: 0.5, y: 0.3, w: 9.0, h: 0.75, fontSize: 26, bold: true, color: C.text1, valign: "middle", align: "left", margin: 0 }, text: "" } },
      ...footer(false),
    ],
    slideNumber: { x: 9.0, y: 5.22, w: 0.5, h: 0.28, fontSize: 9, color: C.accent3, align: "right" },
  });
  pres.defineSlideMaster({
    title: "CONTENT_DARK",
    background: { color: HEX.dk1 },
    objects: [
      { placeholder: { options: { name: "title", type: "title", x: 0.5, y: 0.3, w: 9.0, h: 0.75, fontSize: 26, bold: true, color: C.background1, valign: "middle", align: "left", margin: 0 }, text: "" } },
      ...footer(true),
    ],
    slideNumber: { x: 9.0, y: 5.22, w: 0.5, h: 0.28, fontSize: 9, color: C.accent3, align: "right" },
  });

  const card = (s, name, x, y, w, h, fill) =>
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { objectName: name, x, y, w, h, rectRadius: 0.08, fill: { color: fill || C.background2 }, line: { type: "none" } });
  const circleIcon = async (s, name, Comp, x, y, d, bg, fg) => {
    s.addShape(pres.shapes.OVAL, { objectName: name + " 圓底", x, y, w: d, h: d, fill: { color: bg }, line: { type: "none" } });
    s.addImage({ data: await icon(Comp, fg), x: x + d * 0.24, y: y + d * 0.24, w: d * 0.52, h: d * 0.52, altText: name });
  };
  const hole = async (s, name, x, y, w, h, title, hint, Comp) => {
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { objectName: "待補 " + name, x, y, w, h, rectRadius: 0.08, fill: { color: C.background2 }, line: { color: C.accent2, width: 1.5, dashType: "dash" } });
    const d = Math.min(0.55, h * 0.3);
    s.addImage({ data: await icon(Comp || fa.FaCamera, HEX.accent2), x: x + w / 2 - d / 2, y: y + h * 0.16, w: d, h: d, altText: "待補圖示" });
    s.addText([
      { text: "待補：" + title, options: { bold: true, fontSize: 12, color: C.accent2, breakLine: true } },
      { text: hint, options: { fontSize: 10, color: C.text2 } },
    ], { x: x + 0.15, y: y + h * 0.16 + d + 0.08, w: w - 0.3, h: h - (h * 0.16 + d + 0.15), margin: 0, align: "center", valign: "top", isTextBox: true });
  };
  const cap = (s, t, x, y, w, h = 0.3, color) => s.addText(t, { x, y, w, h, fontSize: 10, color: color || C.text2, margin: 0, valign: "top", isTextBox: true });
  const rows = async (s, items, x, y, w, step, dark, iconBg) => {
    for (let i = 0; i < items.length; i++) {
      const yy = y + i * step;
      await circleIcon(s, items[i][1] + " 圖示", items[i][0], x, yy, 0.56, iconBg || (dark ? C.accent1 : C.text1), HEX.lt1);
      s.addText([
        { text: items[i][1], options: { bold: true, fontSize: 14, color: dark ? C.background1 : C.text1, breakLine: true } },
        { text: items[i][2], options: { fontSize: 11, color: dark ? C.background2 : C.text2 } },
      ], { x: x + 0.72, y: yy - 0.04, w: w - 0.72, h: step - 0.08, margin: 0, valign: "top", paraSpaceAfter: 2, isTextBox: true });
    }
  };

  // 1 cover
  pres.addSection({ title: "封面" });
  let s = pres.addSlide({ masterName: "COVER_DARK", sectionTitle: "封面" });
  s.addImage({ path: P("view_corridor.jpg"), x: 5.3, y: 0, w: 4.7, h: 5.625, sizing: { type: "cover", w: 4.7, h: 5.625 }, altText: "模型走廊內部渲染：天花板 OLED 顯示方向" });
  s.addText("Microsoft × NCU AI Innovation Demo Day｜AI 創新應用主題挑戰賽", { x: 0.5, y: 0.6, w: 4.7, h: 0.5, fontSize: 10, color: C.accent3, margin: 0, isTextBox: true });
  s.addText("火場避難動態指引系統", { placeholder: "title" });
  s.addText("用邊緣 AI 看懂火場，讓每個路口即時指出安全方向", { placeholder: "body" });
  s.addText([
    { text: "隊名　小心炎上", options: { bold: true, color: C.background1, breakLine: true } },
    { text: "國立中央大學 土木工程學系三年級", options: { color: C.accent3, breakLine: true } },
    { text: "楊恩祈 113302059｜許仲愷 113302062｜張桄翰 113302523", options: { color: C.accent3 } },
  ], { x: 0.5, y: 4.0, w: 4.7, h: 1.0, fontSize: 11, margin: 0, valign: "top", paraSpaceAfter: 4, isTextBox: true });
  s.addText("模型走廊內部示意：天花板 OLED 顯示該往哪走", { x: 5.45, y: 5.2, w: 4.4, h: 0.3, fontSize: 9, color: C.background1, margin: 0, isTextBox: true });
  s.addNotes("我們是小心炎上，土木系三年級。我們做的是火場避難動態指引系統：用 AI 鏡頭看懂火場，讓每個路口即時指出安全的方向。");

  // 2 problem
  pres.addSection({ title: "問題與需求" });
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "問題與需求" });
  s.addText("逃生指示是固定的，火場卻一直在變", { placeholder: "title" });
  const probs = [
    [fa.FaSignOutAlt, "固定標示只指最近的出口", "逃生方向在裝設時就決定了，不知道那條路已經被煙或雜物擋住。"],
    [fa.FaSmog, "濃煙會擴散、遮住視線", "煙沿走廊和樓梯蔓延，人在煙裡看不到前方，走錯一次就可能受困。"],
    [fa.FaHardHat, "救援方也看不到裡面", "消防人員進場前，不知道哪些通道已經不能走、哪裡可能有人受困。"],
  ];
  for (let i = 0; i < 3; i++) {
    const y = 1.3 + i * 1.22;
    await circleIcon(s, "問題圖示" + (i + 1), probs[i][0], 0.5, y, 0.72, C.accent2, HEX.lt1);
    s.addText([
      { text: probs[i][1], options: { bold: true, fontSize: 16, color: C.text1, breakLine: true } },
      { text: probs[i][2], options: { fontSize: 13, color: C.text2 } },
    ], { x: 1.4, y: y - 0.05, w: 4.4, h: 0.95, margin: 0, valign: "top", paraSpaceAfter: 3, isTextBox: true });
  }
  card(s, "校園情境卡", 6.2, 1.3, 3.3, 3.55, C.text1);
  s.addText("+30%", { x: 6.45, y: 1.4, w: 2.9, h: 0.75, fontSize: 40, bold: true, color: C.accent2, margin: 0, valign: "middle", isTextBox: true });
  s.addText([
    { text: "主要出口被封鎖時，商場全棟疏散時間 782 → 1013 秒", options: { fontSize: 12, color: C.background1, breakLine: true } },
    { text: "Tian 等，Ain Shams Eng. J.，2026", options: { fontSize: 9, color: C.accent3 } },
  ], { x: 6.45, y: 2.15, w: 2.85, h: 0.85, margin: 0, valign: "top", isTextBox: true });
  s.addText([
    { text: "在校園裡更常見", options: { bold: true, fontSize: 14, color: C.background1, breakLine: true } },
    { text: "教學大樓、實驗室走廊常堆著櫃子、紙箱、桌椅。需要的是：知道「現在」哪條路能走。", options: { fontSize: 12, color: C.background2 } },
  ], { x: 6.45, y: 3.15, w: 2.85, h: 1.6, margin: 0, valign: "top", paraSpaceAfter: 4, isTextBox: true });
  s.addNotes("傳統逃生標示是固定的，只會指向最近的出口，但火場裡煙和雜物會讓那條路不能走。校園的走廊、實驗室常堆放櫃子、紙箱、桌椅，所以我們要的是：知道現在哪條路能走。文獻指出，商場主要出口被封鎖時，疏散時間會多三成。");

  // 2b related work
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "問題與需求" });
  s.addText("現有做法：會改方向的標誌，還看不到障礙物", { placeholder: "title" });
  const hd = (t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: C.text1 } } });
  const cell = (t, i, o = {}) => ({ text: t, options: { color: C.text1, fill: { color: i % 2 ? C.background1 : C.background2 }, ...o } });
  const rw = [
    ["固定逃生標示", "裝設時決定，永遠指最近出口", "否", "路被擋住也不會改"],
    ["動態標誌（Galea 等，2017）", "人工切換「此路不通」", "否", "實尺度試驗中 66% 受測者照新方向走；但要人來決定"],
    ["感測器驅動（Yen & Lin，2024）", "溫度、煙霧感測器回傳後自動選路", "否", "點式感測器只知道有沒有煙和熱，看不到倒下的家具"],
    ["本組：AI 鏡頭", "鏡頭辨識障礙物與煙，自動算出每個路口的方向", "是", "換到新場景需補拍實景照片微調"],
  ];
  const tb2 = [[hd("做法"), hd("怎麼決定方向"), hd("看得到障礙物"), hd("限制／證據")]];
  rw.forEach((r, i) => tb2.push(r.map((t, j) => cell(t, i, (i === 3 ? { bold: true, color: j === 2 ? C.accent1 : C.text1 } : j === 2 ? { color: C.accent2, bold: true } : {})))));
  s.addTable(tb2, { x: 0.5, y: 1.25, w: 9.0, colW: [2.3, 2.6, 1.2, 2.9], fontSize: 11, rowH: [0.38, 0.72, 0.72, 0.72, 0.72], margin: [4, 8, 4, 8], border: { type: "none" }, valign: "middle" });
  s.addText("動態指示確實有人會照著走；缺的是「自動知道路被什麼擋住」，這正是影像 AI 擅長的。", { x: 0.5, y: 4.65, w: 9.0, h: 0.4, fontSize: 12, bold: true, color: C.accent1, margin: 0, isTextBox: true });
  s.addNotes("研究顯示，會改方向的動態標誌真的有人照著走；感測器驅動的系統可以自動選路，但只知道有沒有煙和熱，看不到倒下的家具。我們用影像 AI 補上這一塊。");

  // 3 overview
  pres.addSection({ title: "解決方案" });
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "解決方案" });
  s.addText("我們的做法：看 → 算 → 指", { placeholder: "title" });
  const steps = [
    [fa.FaEye, "看", "每個路口上方的鏡頭，用 AI 即時辨識煙與障礙物"],
    [fa.FaRoute, "算", "伺服器整合兩層樓的結果，避開被擋住的走廊，算出每個路口的安全方向"],
    [fa.FaLightbulb, "指", "天花板 OLED 顯示箭頭；中控台同步給管理者與消防人員"],
  ];
  for (let i = 0; i < 3; i++) {
    const x = 0.5 + i * 3.1;
    card(s, "步驟卡" + (i + 1), x, 1.25, 2.8, 2.1, C.background2);
    await circleIcon(s, "步驟圖示" + (i + 1), steps[i][0], x + 0.25, 1.45, 0.66, C.accent1, HEX.lt1);
    s.addText(steps[i][1], { x: x + 1.05, y: 1.45, w: 1.5, h: 0.66, fontSize: 26, bold: true, color: C.accent1, valign: "middle", margin: 0, isTextBox: true });
    s.addText(steps[i][2], { x: x + 0.25, y: 2.25, w: 2.35, h: 1.0, fontSize: 13, color: C.text1, valign: "top", margin: 0, isTextBox: true });
    if (i < 2) s.addShape(pres.shapes.CHEVRON, { objectName: "箭頭" + (i + 1), x: x + 2.86, y: 2.15, w: 0.18, h: 0.3, fill: { color: C.accent3 }, line: { type: "none" } });
  }
  s.addText("OLED 實際顯示的圖示", { x: 0.5, y: 3.6, w: 3, h: 0.3, fontSize: 11, color: C.text2, margin: 0, isTextBox: true });
  const oled = [["oled_ARROW_UP.png", "往前走"], ["oled_ARROW_LEFT.png", "左轉"], ["oled_STAIRS_UP.png", "上樓梯"], ["oled_BLOCKED.png", "無安全路線，原地待援"]];
  for (let i = 0; i < 4; i++) {
    const x = 0.5 + i * 2.3;
    s.addImage({ path: P(oled[i][0]), x, y: 3.95, w: 1.7, h: 0.85, altText: "OLED 圖示：" + oled[i][1] });
    cap(s, oled[i][1], x, 4.85, 2.2, 0.28);
  }
  s.addNotes("系統分三步：鏡頭用 AI 看、伺服器算出每個路口的安全方向、天花板 OLED 指給人看。完全沒有安全路線時，會顯示 X，提醒原地待援。");

  // 4 architecture
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "解決方案" });
  s.addText("系統架構：鏡頭、伺服器、指示螢幕", { placeholder: "title" });
  const boxes = [
    [0.5, "8 台鏡頭節點", "HUB-8735 Ultra 開發板 × 8\n每層 4 台（東西南北）\n板上 AI 晶片直接跑辨識", fa.FaCamera, C.text1],
    [3.55, "筆電伺服器", "經 Wi-Fi 收 8 台的辨識結果\n判斷每段走廊狀態\n算出每個路口的方向", fa.FaServer, C.accent1],
    [6.6, "輸出", "天花板 OLED × 18\n每台鏡頭板驅動 2～3 塊\n中控台網頁即時顯示", fa.FaLightbulb, C.text1],
  ];
  for (let i = 0; i < 3; i++) {
    const [x, t, b, ic, col] = boxes[i];
    card(s, t + "卡", x, 1.3, 2.9, 2.2, C.background2);
    await circleIcon(s, t, ic, x + 0.22, 1.48, 0.6, col, HEX.lt1);
    s.addText(t, { x: x + 0.95, y: 1.48, w: 1.85, h: 0.6, fontSize: 15, bold: true, color: C.text1, valign: "middle", margin: 0, isTextBox: true });
    s.addText(b, { x: x + 0.22, y: 2.22, w: 2.55, h: 1.15, fontSize: 12, color: C.text2, valign: "top", margin: 0, paraSpaceAfter: 2, isTextBox: true });
  }
    s.addShape(pres.shapes.CHEVRON, { objectName: "箭頭 鏡頭到伺服器", x: 3.27, y: 2.75, w: 0.18, h: 0.3, fill: { color: C.accent3 }, line: { type: "none" } });
  s.addShape(pres.shapes.CHEVRON, { objectName: "箭頭 伺服器到輸出", x: 6.32, y: 2.75, w: 0.18, h: 0.3, fill: { color: C.accent3 }, line: { type: "none" } });
  s.addText("讓 8 台板子穩定運作的工程細節", { x: 0.5, y: 3.75, w: 9, h: 0.32, fontSize: 14, bold: true, color: C.text1, margin: 0, isTextBox: true });
  const eng = [["無線更新（OTA）", "透過 Wi-Fi 更新板子程式，8 台共用同一個檔案，不用逐台接線燒錄"], ["自動復原", "看門狗計時器（嵌入式系統常用的保護機制）：程式卡住就自動重開；Wi-Fi 斷線會自動重連"], ["回報時一併取得方向", "板子每次回報辨識結果，伺服器就在同一個回應裡告訴它該顯示的方向"]];
  for (let i = 0; i < 3; i++) {
    const x = 0.5 + i * 3.05;
    s.addText([
      { text: eng[i][0], options: { bold: true, fontSize: 12, color: C.accent1, breakLine: true } },
      { text: eng[i][1], options: { fontSize: 11, color: C.text2 } },
    ], { x, y: 4.12, w: 2.85, h: 0.9, margin: 0, valign: "top", isTextBox: true });
  }
  s.addNotes("系統由 8 台 AI 鏡頭板、1 台筆電伺服器和 18 塊天花板 OLED 組成。板子只回傳辨識結果，伺服器在同一個回應裡把方向傳回去。為了讓 8 台長時間穩定運作，我們做了無線更新、看門狗自動重開和斷線重連。");

  // 5 AI recognition
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "解決方案" });
  s.addText("AI 辨識：每台鏡頭自己就能看懂畫面", { placeholder: "title" });
  s.addText("一個模型辨識 7 類", { x: 0.5, y: 1.25, w: 4, h: 0.35, fontSize: 15, bold: true, color: C.text1, margin: 0, isTextBox: true });
  const cls = [["櫃子", "障礙物"], ["紙箱", "障礙物"], ["桌椅", "障礙物"], ["瓦礫", "障礙物"], ["閘門", "封閉通道"], ["煙", "危險區域"], ["人偶", "人員偵測、分流"]];
  const clsCol = [C.accent2, C.accent2, C.accent2, C.accent2, C.accent4, C.accent3, C.accent1];
  for (let i = 0; i < 7; i++) {
    const x = 0.5 + (i % 2) * 2.05, y = 1.7 + Math.floor(i / 2) * 0.82;
    card(s, "類別 " + cls[i][0], x, y, 1.9, 0.68, C.background2);
    s.addShape(pres.shapes.OVAL, { objectName: "類別色點 " + cls[i][0], x: x + 0.15, y: y + 0.24, w: 0.2, h: 0.2, fill: { color: clsCol[i] }, line: { type: "none" } });
    s.addText([
      { text: cls[i][0], options: { bold: true, fontSize: 14, color: C.text1, breakLine: true } },
      { text: cls[i][1], options: { fontSize: 10, color: C.text2 } },
    ], { x: x + 0.45, y: y + 0.06, w: 1.4, h: 0.58, margin: 0, valign: "middle", isTextBox: true });
  }
  await rows(s, [
    [fa.FaMicrochip, "邊緣運算：在現場的裝置上直接算", "板子內建 AI 晶片（NPU），直接跑 YOLOv7-tiny（常用的輕量物件辨識模型），不依賴網路與雲端。"],
    [fa.FaWifi, "只回傳結果", "平時只回報類別與位置，不需要一直傳影像，頻寬小、也較保護隱私。"],
    [fa.FaCubes, "合成＋實拍兩階段訓練", "先用 3D 軟體 Blender 產生的模擬畫面打底，再用實拍照片微調（在既有模型上用新資料繼續訓練）。"],
  ], 4.95, 1.3, 4.55, 1.22, false);
  s.addNotes("AI 放在每一台鏡頭上。板子內建 NPU，直接跑 YOLOv7-tiny，一個模型辨識 7 類。模型先用合成畫面打底，再用實拍照片微調。");

  // 6 routing
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "解決方案" });
  s.addText("從辨識框到方向：路徑規劃", { placeholder: "title" });
  s.addImage({ path: P("c_maps.jpg"), x: 0.5, y: 1.2, w: 5.4, h: 2.87, altText: "中控台路網圖：兩層樓的阻塞、煙霧與每個路口的方向" });
  cap(s, "中控台路網圖（以實拍畫面與模型辨識結果重播）：紅色斜線＝不可通行，黃／橘＝煙或預測擴散，綠色箭頭＝各路口方向", 0.5, 4.12, 5.4, 0.55);
  const route = [
    ["1", "框 → 走廊位置", "用鏡頭的安裝角度，把框的底邊投影回地板，判斷在哪一段走廊"],
    ["2", "估計阻塞率", "障礙物佔走廊寬度的比例；多台鏡頭看到同一段就合併"],
    ["3", "決定能不能走", "阻塞 ≥ 55% 或有閘門＝不可通行；有煙的走廊算成「比較遠」，能避就避，並預測煙往相鄰走廊擴散"],
    ["4", "從出口反推方向", "用 Dijkstra 最短路徑演算法，從出口往回算每個路口最省成本的方向；往上樓走火場是最後手段；無路可走就顯示 X"],
  ];
  for (let i = 0; i < 4; i++) {
    const y = 1.2 + i * 0.97;
    s.addShape(pres.shapes.OVAL, { objectName: "步驟編號" + (i + 1), x: 6.15, y, w: 0.4, h: 0.4, fill: { color: C.accent1 }, line: { type: "none" } });
    s.addText(route[i][0], { x: 6.15, y, w: 0.4, h: 0.4, fontSize: 13, bold: true, color: C.background1, align: "center", valign: "middle", margin: 0, isTextBox: true });
    s.addText([
      { text: route[i][1], options: { bold: true, fontSize: 13, color: C.text1, breakLine: true } },
      { text: route[i][2], options: { fontSize: 10, color: C.text2 } },
    ], { x: 6.7, y: y - 0.04, w: 2.8, h: 0.92, margin: 0, valign: "top", isTextBox: true });
  }
  s.addNotes("辨識框要變成方向，有四步：用鏡頭角度把框投影回地板、估計每段走廊被擋多少、決定能不能走並把煙加重成本、最後從出口反推每個路口該往哪走。");

  // 6b people
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "解決方案" });
  s.addText("人員偵測與人流分流", { placeholder: "title" });
  s.addImage({ path: P("ff_1f.jpg"), x: 0.5, y: 1.2, w: 3.25, h: 3.5, altText: "中控台消防員模式：1F 路網上標出鏡頭偵測到的人員" });
  cap(s, "消防員模式：地圖上的「鏡頭偵測 1F-1、1F-2」是鏡頭辨識到的人偶（實拍畫面重播）", 0.5, 4.75, 3.45, 0.42);
  await rows(s, [
    [fa.FaRunning, "鏡頭也認得「人」", "人偶是模型的第 7 類；實拍驗收精確率 1.00、召回率 0.99（36 個人偶）"],
    [fa.FaRoute, "從畫面到地圖位置", "用框的底邊（腳的位置）換算成樓層座標；兩台鏡頭看到同一人只算一次"],
    [fa.FaUserShield, "受困自動標出", "每個人都配上所在路口的建議方向；那裡已無路可走，就標成「受困」並閃紅提醒消防員"],
    [fa.FaUsers, "人流分流", "每段走廊的人數也加進 Dijkstra 的路線成本（每人 +35%）：人越多的路算得越「遠」，路口方向會改指人較少、成本較低的路線"],
  ], 4.25, 1.2, 5.25, 0.95, false, C.accent1);
  s.addNotes("模型的第 7 類是人偶。鏡頭看到人，就把腳的位置換算到地圖上，消防員模式會列出每個偵測到的人、他所在路口的方向；如果那裡已經無路可走，就標成受困。系統也會數每段走廊上有幾個人，把人數加進 Dijkstra 的路線成本，人越多的路成本越高，路口就改指人少的路線，達到分流。");

  // 7 platform
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "解決方案" });
  s.addText("用 1:40 兩層樓實體模型驗證", { placeholder: "title" });
  if (require("fs").existsSync(P("turntable.mp4"))) {
    s.addMedia({ type: "video", path: P("turntable.mp4"), x: 0.5, y: 1.25, w: 4.6, h: 2.59, cover: "image/png;base64," + require("fs").readFileSync(P("tt_still.png")).toString("base64") });
    cap(s, "實體模型的 3D 設計檔旋轉展示（放映時點一下播放；Blender 建模，3D 列印製作）", 0.5, 3.92, 4.6, 0.5);
  } else {
    s.addImage({ path: P("view_overview.jpg"), x: 0.5, y: 1.25, w: 4.6, h: 3.29, altText: "模型天花板與九塊 OLED 的 3D 示意" });
    cap(s, "天花板 OLED 位置示意（Blender 模型，3D 列印製作）", 0.5, 4.6, 4.6);
  }
  const stats = [["2", "層樓，每層 9 個路口"], ["8", "台 AI 鏡頭（每層 4 台）"], ["18", "塊天花板 OLED 指示"], ["7", "類可辨識的目標"]];
  for (let i = 0; i < 4; i++) {
    const x = 5.45 + (i % 2) * 2.1, y = 1.25 + Math.floor(i / 2) * 1.75;
    card(s, "數字卡" + (i + 1), x, y, 1.95, 1.55, C.background2);
    s.addText(stats[i][0], { x: x + 0.2, y: y + 0.12, w: 1.6, h: 0.75, fontSize: 40, bold: true, color: C.accent1, margin: 0, valign: "middle", isTextBox: true });
    s.addText(stats[i][1], { x: x + 0.2, y: y + 0.9, w: 1.6, h: 0.55, fontSize: 12, color: C.text1, margin: 0, valign: "top", isTextBox: true });
  }
  s.addNotes("我們做了一個 1:40 的兩層樓模型：每層 9 個路口、4 台 AI 鏡頭，天花板共 18 塊 OLED。障礙物、閘門和人偶都是縮小比例的道具。");

  // 7b photos
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "解決方案" });
  s.addText("實體模型", { placeholder: "title" });
  await hole(s, "模型外觀", 0.5, 1.25, 4.4, 3.75, "模型整體外觀照", "兩層疊好、側面看得到窗戶與梯塔；背景單純、光線充足，橫式拍攝");
  await hole(s, "走廊內部", 5.1, 1.25, 4.4, 1.8, "走廊內部＋OLED 亮著箭頭", "從窗戶或拆開天花板拍，能同時看到障礙物與 OLED 箭頭最好");
  await hole(s, "鏡頭安裝", 5.1, 3.2, 4.4, 1.8, "鏡頭與板子安裝", "天花板上方設備層：麵包板座、HUB 板、接線");
  s.addNotes("（待補照片）這是我們 3D 列印的兩層樓模型、走廊內的 OLED 指示，以及天花板上方的鏡頭與開發板。");

  // 8 console wall
  pres.addSection({ title: "中控台與資料" });
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "中控台與資料" });
  s.addText("中控台：一個網頁看完整棟建築", { placeholder: "title" });
  s.addImage({ path: P("c_wall.jpg"), x: 0.5, y: 1.2, w: 5.75, h: 2.48, altText: "中控台鏡頭牆：8 台鏡頭畫面與辨識框" });
  cap(s, "鏡頭牆：8 台鏡頭的畫面並排，直接疊上 AI 辨識框（實拍畫面重播）", 0.5, 3.72, 5.75);
  card(s, "線上中控台卡", 0.5, 4.05, 5.75, 1.05, C.text1);
  s.addImage({ path: P("qr_console.png"), x: 0.62, y: 4.13, w: 0.89, h: 0.89, altText: "線上中控台 QR code", hyperlink: { url: "https://waipjy.github.io/fire-evac-presentation/" } });
  s.addText([
    { text: "線上操作中控台（掃描或點擊）", options: { bold: true, fontSize: 13, color: C.accent1, breakLine: true } },
    { text: "waipjy.github.io/fire-evac-presentation", options: { fontSize: 11, color: C.background1, hyperlink: { url: "https://waipjy.github.io/fire-evac-presentation/" }, breakLine: true } },
    { text: "點地圖放障礙物、加煙、新增人員，路線即時重算", options: { fontSize: 10, color: C.background2 } },
  ], { x: 1.68, y: 4.12, w: 4.45, h: 0.92, margin: 0, valign: "middle", paraSpaceAfter: 2, isTextBox: true });
  await rows(s, [
    [fa.FaRoute, "即時路網", "兩層樓的阻塞、煙、各路口方向同步顯示"],
    [fa.FaUserShield, "避難者／消防員模式", "避難者看自己的路線；消防員看全部人員與受困位置"],
    [fa.FaCamera, "拖曳指派鏡頭", "把畫面拖到位置上就完成設定，換板子不用改程式"],
    [fa.FaTachometerAlt, "火場狀況面板", "自動估計起火點、煙霧範圍與擴散、堵塞路段、可用出口"],
  ], 6.5, 1.25, 3.0, 0.97, false, C.accent1);
  s.addNotes("中控台是一個網頁，管理者和消防人員可以同時看到兩層樓的路網、每台鏡頭的畫面和 AI 辨識框，也有火場狀況面板。評審可以掃 QR code，直接在瀏覽器操作線上版中控台。");

  // 9 data collection
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "中控台與資料" });
  s.addText("資料收集也做進中控台：錄製與標記", { placeholder: "title" });
  s.addImage({ path: P("l_lab.jpg"), x: 0.5, y: 1.2, w: 5.6, h: 3.36, altText: "中控台標記頁：在實拍畫面上修正辨識框" });
  cap(s, "標記頁：模型先自動畫框，人只要修正（實拍畫面）", 0.5, 4.62, 5.6);
  await rows(s, [
    [fa.FaCamera, "8 台同時錄", "按一次「抓一輪」，8 台各存一張；通煙時可連續錄製、按鍵記下點香與換燈光的時間"],
    [fa.FaTags, "預先標註＋人工修正", "模型先畫框，人刪錯框、補漏框；同一個擺位標一張就能套用整組"],
    [fa.FaDatabase, "一鍵匯出", "直接匯出成訓練程式讀得懂的標註檔（YOLO 格式）"],
  ], 6.35, 1.25, 3.15, 1.2, false, C.accent1);
  s.addNotes("我們把收集訓練資料的流程也做進中控台。8 台鏡頭同時錄，模型先自動畫框，人只要修正，同一個擺位標一張就能套用整組，最後一鍵匯出。");

  // 10 training
  pres.addSection({ title: "成果" });
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "成果" });
  s.addText("模型訓練：合成資料打底，實拍資料微調", { placeholder: "title" });
  s.addImage({ path: P("synth_obst.jpg"), x: 0.5, y: 1.25, w: 2.75, h: 1.53, altText: "Blender 合成的訓練畫面" });
  s.addImage({ path: P("real_obst.jpg"), x: 0.5, y: 3.1, w: 2.75, h: 1.53, altText: "模型內實際鏡頭畫面" });
  cap(s, "合成畫面：亮、乾淨", 0.5, 2.8, 2.75);
  cap(s, "實際鏡頭：偏暗、雜訊多、魚眼變形", 0.5, 4.65, 2.75);
  const flow = [
    [fa.FaCubes, "階段 1：合成資料", "用 3D 軟體 Blender 產生 510 張，煙用流體模擬（依物理計算煙怎麼擴散）；不用真的放火"],
    [fa.FaCamera, "階段 2：實拍微調", "空場景 52、障礙物 340、真實煙 36 張，和合成資料一起再訓練 60 輪（整批資料看 60 遍）"],
    [fa.FaCheckCircle, "實拍驗收", "另外 72 張實拍完全不進訓練，只用來打分數"],
  ];
  for (let i = 0; i < 3; i++) {
    const y = 1.25 + i * 1.17;
    card(s, "訓練流程卡" + (i + 1), 3.55, y, 5.95, 1.02, C.background2);
    await circleIcon(s, flow[i][1], flow[i][0], 3.75, y + 0.2, 0.6, i === 2 ? C.accent1 : C.text1, HEX.lt1);
    s.addText([
      { text: flow[i][1], options: { bold: true, fontSize: 14, color: C.text1, breakLine: true } },
      { text: flow[i][2], options: { fontSize: 11, color: C.text2 } },
    ], { x: 4.55, y: y + 0.1, w: 4.8, h: 0.85, margin: 0, valign: "middle", isTextBox: true });
  }
  s.addText("只做階段 1 時，實景畫面又暗又雜，誤判很多；加上實拍微調，才是最終上板的模型。", { x: 3.55, y: 4.78, w: 5.95, h: 0.4, fontSize: 11, color: C.accent2, bold: true, margin: 0, isTextBox: true });
  s.addNotes("實際鏡頭畫面又暗又雜，所以模型分兩階段訓練：先用大量合成畫面打底，再用 428 張實拍照片微調。另外 72 張實拍完全不進訓練，專門用來驗收。");

  // 11 results
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "成果" });
  s.addText("成果：最終模型在實拍驗收的表現", { placeholder: "title" });
  const kpi = [["0.85", "精確率 Precision", "框出來的東西，85% 是對的"], ["0.75", "召回率 Recall", "實際存在的目標，找到 75%"], ["0.80", "mAP@0.5", "綜合精確與召回的整體分數"]];
  for (let i = 0; i < 3; i++) {
    const y = 1.2 + i * 1.22;
    card(s, kpi[i][1] + "卡", 0.5, y, 3.0, 1.07, C.background2);
    s.addText(kpi[i][0], { x: 0.65, y: y + 0.1, w: 1.15, h: 0.87, fontSize: 32, bold: true, color: C.accent1, margin: 0, valign: "middle", isTextBox: true });
    s.addText([
      { text: kpi[i][1], options: { bold: true, fontSize: 13, color: C.text1, breakLine: true } },
      { text: kpi[i][2], options: { fontSize: 10, color: C.text2 } },
    ], { x: 1.85, y: y + 0.08, w: 1.6, h: 0.92, margin: 0, valign: "middle", isTextBox: true });
  }
  s.addChart(pres.charts.BAR, [
    { name: "精確率 Precision", labels: ["人偶", "瓦礫", "櫃子", "紙箱", "桌椅"], values: [1.00, 0.94, 0.91, 0.86, 0.51] },
    { name: "召回率 Recall", labels: ["人偶", "瓦礫", "櫃子", "紙箱", "桌椅"], values: [0.99, 0.92, 0.75, 0.47, 0.61] },
  ], {
    objectName: "各類別表現圖",
    x: 3.75, y: 1.15, w: 5.75, h: 3.5, barDir: "col", barGapWidthPct: 55,
    chartColors: [HEX.accent1, HEX.dk2],
    showValue: true, dataLabelPosition: "outEnd", dataLabelFontSize: 9, dataLabelColor: HEX.dk1, dataLabelFormatCode: "0.00", dataLabelFontFace: "+mn-lt",
    valAxisMinVal: 0, valAxisMaxVal: 1.1, valAxisHidden: true, valGridLine: { style: "none" },
    catAxisLabelColor: HEX.dk2, catAxisLabelFontSize: 11, catAxisLabelFontFace: "+mn-lt", catGridLine: { style: "none" },
    showLegend: true, legendPos: "b", legendFontSize: 10, legendFontFace: "+mn-lt", legendColor: HEX.dk2,
    showTitle: true, title: "各類別（實拍驗收 72 張、207 個目標，未參與訓練）", titleFontSize: 11, titleColor: HEX.dk1, titleFontFace: "+mn-lt",
  });
  s.addText("對照：只用合成資料（階段 1）時精確率 0.30、召回率 0.24。實拍時沒有擺閘門；煙的結果見下一頁。名詞解釋見附錄。", { x: 3.75, y: 4.72, w: 5.75, h: 0.42, fontSize: 10, color: C.text2, margin: 0, valign: "top", isTextBox: true });
  s.addNotes("最終模型在完全沒參與訓練的實拍資料上，Precision 0.85、Recall 0.75。人偶、瓦礫、櫃子最穩定，紙箱和桌椅相對較弱。只用合成資料時只有 0.30 和 0.24，實拍微調是關鍵。");

  // 12 detection examples
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "成果" });
  s.addText("實拍辨識畫面", { placeholder: "title" });
  s.addImage({ path: P("val1_gt.jpg"), x: 0.5, y: 1.25, w: 2.9, h: 2.175, altText: "人工標註的正確答案" });
  s.addImage({ path: P("val1_real1.jpg"), x: 3.55, y: 1.25, w: 2.9, h: 2.175, altText: "最終模型的辨識結果" });
  s.addImage({ path: P("smoke_2S_57_real1.jpg"), x: 6.6, y: 1.25, w: 2.9, h: 2.175, altText: "最終模型在有煙畫面的結果" });
  cap(s, "正確答案（人工標註）", 0.5, 3.48, 2.9);
  cap(s, "最終模型：櫃子、瓦礫都框對", 3.55, 3.48, 2.9, 0.3, C.accent1);
  cap(s, "煙：這台鏡頭沒進訓練，仍框到左側煙柱（信心 0.71＝模型有多確定，0～1）；上方是燈光邊緣的誤判", 6.6, 3.48, 2.9, 0.55);
  card(s, "煙的現況卡", 0.5, 4.15, 9.0, 0.9, C.background2);
  s.addText([
    { text: "煙的現況　", options: { bold: true, color: C.text1 } },
    { text: "空場景與障礙物畫面 0 次誤判成煙；通煙錄影中，煙冒出後才開始框。真實線香煙較淡，煙的辨識以流體模擬的合成資料為主、實拍為輔。", options: { color: C.text1 } },
  ], { x: 0.7, y: 4.2, w: 8.6, h: 0.8, fontSize: 11, margin: 0, valign: "middle", isTextBox: true });
  s.addNotes("左邊是人工標的正確答案，中間是最終模型，框得幾乎一樣。右邊是一台完全沒參與訓練的鏡頭，模型抓到了煙柱。沒有煙的畫面也不會誤報成煙。");

  // 12b system test
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "成果" });
  s.addText("系統實測：放下障礙物，箭頭跟著改", { placeholder: "title" });
  await hole(s, "運作影片", 0.5, 1.2, 4.5, 3.0, "系統運作影片（15～30 秒）", "放下障礙物 → 中控台框出、路網變紅 → 路口 OLED 改方向；中控台與模型同框或分兩段", fa.FaPhotoVideo);
  await hole(s, "上板截圖", 0.5, 4.3, 4.5, 0.78, "最終模型上板的中控台截圖", "", fa.FaCamera);
  const mt = [
    ["障礙物辨識（實拍 mAP@0.5）", "≥ 0.70", "0.80 ✓"],
    ["人員辨識（實拍召回率）", "≥ 0.90", "0.99 ✓"],
    ["路口方向正確率", "≥ 95%", "模擬 4 情境 100%；實機 ＿＿%"],
    ["放下障礙物到箭頭改變", "≤ 1 秒", "＿＿ 秒"],
    ["走廊可否通行的判斷", "≥ 90%", "＿＿%"],
  ];
  const tb3 = [[hd("指標"), hd("目標"), hd("實測結果")]];
  mt.forEach((r, i) => tb3.push([cell(r[0], i, { bold: true }), cell(r[1], i), cell(r[2], i, { color: r[2].includes("✓") ? C.accent1 : C.accent2, bold: true })]));
  s.addTable(tb3, { x: 5.25, y: 1.2, w: 4.25, colW: [1.95, 0.8, 1.5], fontSize: 10, rowH: 0.5, margin: [3, 6, 3, 6], border: { type: "none" }, valign: "middle" });
  cap(s, "實測方式：錄影逐格計時 10 次取平均；隨機擺放障礙物 20 次，逐段、逐路口與人工判斷比對", 5.25, 4.35, 4.25, 0.6);
  s.addNotes("（待補影片）放下障礙物後，中控台框出障礙物、路網變紅，路口的 OLED 箭頭跟著改方向。右邊是驗證指標與實測結果。");

  // 13 collaboration
  pres.addSection({ title: "團隊協作" });
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "團隊協作" });
  s.addText("團隊協作：用 GitHub 管理整個專案", { placeholder: "title" });
  cap(s, "GitHub 為 Microsoft 旗下的程式碼協作平台", 0.5, 4.95, 4.0, 0.25);
  const gh = [["82", "次 commit（提交修改紀錄）\n11/18 至 12/3"], ["45", "份說明文件（設計、測試、決策紀錄）"], ["3", "位組員＋AI 助理共同開發"]];
  for (let i = 0; i < 3; i++) {
    const y = 1.2 + i * 1.22;
    card(s, "協作數字卡" + (i + 1), 0.5, y, 3.0, 1.07, C.text1);
    s.addText(gh[i][0], { x: 0.7, y: y + 0.1, w: 1.0, h: 0.87, fontSize: 30, bold: true, color: C.accent1, margin: 0, valign: "middle", isTextBox: true });
    s.addText(gh[i][1], { x: 1.6, y: y + 0.12, w: 1.8, h: 0.85, fontSize: 11, color: C.background1, margin: 0, valign: "middle", isTextBox: true });
  }
  await rows(s, [
    [fa.FaDatabase, "一個程式庫（repo）放全部", "模型、板子程式、伺服器、中控台、實體模型檔、訓練紀錄都在同一處，接手的人照說明文件就能重現"],
    [fa.FaCheckCircle, "每一步留下證據", "任務板記錄進度；每次修改附上截圖、板子的執行紀錄或測試結果，並寫清楚改了什麼、為什麼"],
    [fa.FaUserShield, "保護上板環境", "Wi-Fi 密碼不上傳；新模型另存檔名，實測通過才替換板上的模型"],
    [fa.FaLightbulb, "善用生成式 AI", "用 AI 助理協助寫程式、處理資料、整理文件，組員負責決策、實作驗證與實拍"],
  ], 3.8, 1.2, 5.7, 0.92, false, C.accent1);
  s.addNotes("我們用 GitHub 管理整個專案：兩週多累積 82 次 commit、45 份文件。每一步都留下證據，也用生成式 AI 助理協助寫程式和整理資料，組員負責決策和實際驗證。");

  // 14 division of labor
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "團隊協作" });
  s.addText("分工", { placeholder: "title" });
  const ppl = [
    [fa.FaCubes, "許仲愷", "實體模型建置", "Blender 建模：兩層樓、走廊、障礙物與 OLED 配置"],
    [fa.FaCamera, "楊恩祈", "實拍與重訓", "實拍空場景、障礙物與通煙，標註並重新訓練模型"],
    [fa.FaBoxes, "張桄翰", "模型列印", "3D 列印兩層樓模型、天花板與障礙物道具"],
  ];
  for (let i = 0; i < 3; i++) {
    const x = 0.5 + i * 3.1;
    card(s, ppl[i][1] + "卡", x, 1.25, 2.85, 2.0, C.background2);
    await circleIcon(s, ppl[i][1], ppl[i][0], x + 0.25, 1.45, 0.62, C.accent1, HEX.lt1);
    s.addText([
      { text: ppl[i][1], options: { bold: true, fontSize: 16, color: C.text1, breakLine: true } },
      { text: ppl[i][2], options: { fontSize: 12, color: C.accent1, bold: true } },
    ], { x: x + 1.0, y: 1.43, w: 1.8, h: 0.68, margin: 0, valign: "middle", isTextBox: true });
    s.addText(ppl[i][3], { x: x + 0.25, y: 2.3, w: 2.4, h: 1.15, fontSize: 12, color: C.text2, margin: 0, valign: "top", isTextBox: true });
  }
  card(s, "共同分工卡", 0.5, 3.55, 9.0, 1.15, C.text1);
  s.addText([
    { text: "全組共同負責", options: { bold: true, fontSize: 14, color: C.accent1, breakLine: true } },
    { text: "文獻蒐集、AI 模型訓練、路徑規劃與中控台、韌體與接線（8 台鏡頭板、18 塊 OLED）", options: { fontSize: 12, color: C.background1 } },
  ], { x: 0.75, y: 3.65, w: 8.5, h: 0.95, margin: 0, valign: "middle", paraSpaceAfter: 3, isTextBox: true });
  s.addNotes("我們三位都是土木系，分工上許仲愷負責實體模型建置、張桄翰負責列印、楊恩祈負責實拍與重訓；訓練、路徑規劃、中控台和韌體接線則是全組一起完成。");

  // 15 summary
  pres.addSection({ title: "成果總結" });
  s = pres.addSlide({ masterName: "CONTENT_DARK", sectionTitle: "成果總結" });
  s.addText("成果總結：讓逃生指示看得見現場", { placeholder: "title" });
  await rows(s, [
    [fa.FaRunning, "避難者", "每個路口的天花板直接顯示該往哪走，路被擋住或煙擴散時即時改道；人多的路線會自動分流"],
    [fa.FaUserShield, "消防人員", "中控台即時看到哪些走廊被擋、煙往哪裡擴散、誰還在建築裡、誰受困"],
    [fa.FaSchool, "校園管理", "裝置在現場自己運算、只傳結果；換一棟建築，補拍一輪照片微調就能使用"],
  ], 0.5, 1.3, 4.9, 1.2, true);
  card(s, "成果數字卡", 5.7, 1.3, 3.8, 3.55, C.text2);
  const sum = [["0.85／0.75", "障礙物辨識精確率／召回率（實拍）"], ["0.99", "人員偵測召回率（實拍）"], ["0 次", "沒有煙的實拍畫面誤判成煙"]];
  for (let i = 0; i < 3; i++) {
    const y = 1.6 + i * 1.05;
    s.addText(sum[i][0], { x: 5.95, y, w: 1.75, h: 0.7, fontSize: 20, bold: true, color: C.accent5, margin: 0, valign: "middle", isTextBox: true });
    s.addText(sum[i][1], { x: 7.75, y, w: 1.65, h: 0.7, fontSize: 11, color: C.background1, margin: 0, valign: "middle", isTextBox: true });
  }
  s.addNotes("總結：避難者在每個路口看到即時的方向，人多的路會自動分流；消防人員在中控台看到障礙、煙和受困人員；裝置在現場運算，換建築只要補拍微調。這就是我們讓逃生指示看得見現場的方法。謝謝。");

  // 15b references
  pres.addSection({ title: "附錄" });
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "附錄" });
  s.addText("參考資料", { placeholder: "title" });
  s.addText([
    { text: "Tian, D., et al. (2026). Study on personnel movement and evacuation time in large shopping mall fires. Ain Shams Engineering Journal, 17, 103905.", options: { bullet: true, breakLine: true } },
    { text: "Galea, E. R., Xie, H., Deere, S., Cooney, D., & Filippidis, L. (2017). Evaluating the effectiveness of an improved active dynamic signage system using full scale evacuation trials. Fire Safety Journal, 91, 908–917. doi:10.1016/j.firesaf.2017.03.022", options: { bullet: true, breakLine: true } },
    { text: "Yen, H.-H., & Lin, C.-H. (2024). Intelligent evacuation sign control mechanism in IoT-enabled multi-floor multi-exit buildings. Sensors, 24(4), 1115. doi:10.3390/s24041115", options: { bullet: true, breakLine: true } },
    { text: "Wang, C.-Y., Bochkovskiy, A., & Liao, H.-Y. M. (2023). YOLOv7: Trainable bag-of-freebies sets new state-of-the-art for real-time object detectors. CVPR 2023.", options: { bullet: true, breakLine: true } },
    { text: "Ameba IoT. AmebaPro2 開發板規格（含 HUB-8735 Ultra）. amebaiot.com/zh/amebapro2", options: { bullet: true } },
  ], { x: 0.5, y: 1.25, w: 9.0, h: 3.7, fontSize: 11, color: C.text1, margin: 0, valign: "top", paraSpaceAfter: 10, isTextBox: true });
  s.addNotes("參考資料。");

  // 16 glossary
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "附錄" });
  s.addText("附錄：名詞解釋", { placeholder: "title" });
  const G = [
    ["邊緣運算", "在現場的裝置上直接計算，不用把影像傳到雲端"],
    ["NPU（AI 晶片）", "專門跑 AI 模型的處理器；本專題的開發板 HUB-8735 Ultra 內建"],
    ["YOLOv7-tiny", "常用的輕量物件辨識模型，一次就能找出畫面中所有目標的類別與位置"],
    ["合成資料／流體模擬", "用 3D 軟體 Blender 產生訓練畫面；煙依物理計算擴散，不用真的放火"],
    ["微調", "在已經訓練好的模型上，用新資料（實拍照片）繼續訓練"],
    ["精確率 Precision", "模型框出來的東西中，真的是對的比例（越高＝誤判越少）"],
    ["召回率 Recall", "實際存在的目標中，被模型找到的比例（越高＝漏抓越少）"],
    ["mAP@0.5", "綜合精確率與召回率的整體分數；框和正確答案重疊一半以上才算對"],
    ["mAP@0.5:0.95", "同上，但要求重疊得更準，用來衡量「框得準不準」"],
    ["信心分數", "模型對一個框有多確定，0～1；上板時低於 0.4 的框不採用"],
    ["阻塞率", "障礙物佔走廊寬度的比例；55% 以上視為不可通行"],
    ["Dijkstra 演算法", "找最短路徑的方法；從出口往回擴散，煙、障礙、人多都會讓那段路的成本變高而被繞開"],
    ["人流分流", "依每段走廊上的人數提高那段的成本，把後到的人導向人少的路線"],
    ["OTA 無線更新", "透過 Wi-Fi 更新板子上的程式，不用逐台接線"],
    ["看門狗計時器", "嵌入式系統常用的保護機制：程式一段時間沒回應就自動重開"],
    ["GitHub／repo／commit", "程式碼協作平台／專案程式庫／一次提交的修改紀錄"],
  ];
  const tb = [[{ text: "名詞", options: { bold: true, color: C.background1, fill: { color: C.text1 } } }, { text: "說明", options: { bold: true, color: C.background1, fill: { color: C.text1 } } }]];
  G.forEach((r, i) => tb.push([{ text: r[0], options: { bold: true, color: C.text1, fill: { color: i % 2 ? C.background1 : C.background2 } } }, { text: r[1], options: { color: C.text2, fill: { color: i % 2 ? C.background1 : C.background2 } } }]));
  s.addTable(tb, { x: 0.5, y: 1.1, w: 9.0, colW: [2.3, 6.7], fontSize: 10, rowH: 0.228, margin: [1, 6, 1, 6], border: { type: "none" }, valign: "middle" });
  s.addNotes("附錄：簡報中用到的專有名詞解釋。");

  const out = path.join(__dirname, "..", "火場避難動態指引系統_小心炎上.pptx");
  await pres.writeFile({ fileName: out });
  await applyTheme(out, THEME);
  console.log("wrote", out);
})();
