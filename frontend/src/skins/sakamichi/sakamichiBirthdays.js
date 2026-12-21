/**
 * Curated Sakamichi 3-group member birthday map (normalized kanji name -> JST "MM-DD").
 */

export const SAKAMICHI_BIRTHDAYS = Object.freeze({
  // Nogizaka46
  秋元真夏: "08-20",
  生田絵梨花: "01-22",
  齋藤飛鳥: "08-10",
  白石麻衣: "08-20",
  西野七瀬: "05-25",
  伊藤理々杏: "10-08",
  岩本蓮加: "02-02",
  梅澤美波: "01-06",
  久保史緒里: "07-14",
  佐藤楓: "03-23",
  中村麗乃: "09-27",
  山下美月: "07-26",
  吉田綾乃クリスティー: "09-06",
  与田祐希: "05-05",
  遠藤さくら: "10-03",
  賀喜遥香: "08-08",
  金川紗耶: "10-31",
  黒見明香: "01-19",
  佐藤璃果: "08-09",
  柴田柚菜: "03-03",
  田村真佑: "01-12",
  筒井あやめ: "06-08",
  林瑠奈: "10-02",
  松尾美佑: "01-03",
  矢久保美緒: "08-14",
  弓木奈於: "02-03",
  五百城茉央: "07-29",
  池田瑛紗: "05-12",
  一ノ瀬美空: "05-24",
  井上和: "02-17",
  岡本姫奈: "12-17",
  小川彩: "06-27",
  奥田いろは: "08-20",
  川﨑桜: "04-17",
  川崎桜: "04-17",
  菅原咲月: "10-31",
  冨里奈央: "09-18",
  中西アルノ: "03-17",
  // Sakurazaka46
  井上梨名: "01-29",
  遠藤光莉: "04-17",
  大園玲: "04-18",
  大沼晶保: "10-12",
  幸阪茉里乃: "12-19",
  武元唯衣: "03-23",
  田村保乃: "10-21",
  藤吉夏鈴: "08-29",
  増本綺良: "01-12",
  松田里奈: "10-13",
  森田ひかる: "07-10",
  守屋麗奈: "01-02",
  山﨑天: "09-28",
  山崎天: "09-28",
  石森璃花: "01-13",
  遠藤理子: "01-09",
  小田倉麗奈: "07-25",
  小島凪紗: "07-07",
  谷口愛季: "04-12",
  中嶋優月: "02-17",
  的野美青: "11-08",
  向井純葉: "05-09",
  村井優: "08-18",
  村山美羽: "02-15",
  山下瞳月: "01-22",
  // Hinatazaka46
  加藤史帆: "02-02",
  齊藤京子: "09-05",
  佐々木久美: "01-22",
  佐々木美玲: "12-17",
  高瀬愛奈: "09-20",
  東村芽依: "08-23",
  金村美玖: "09-10",
  河田陽菜: "07-23",
  小坂菜緒: "09-07",
  富田鈴花: "01-18",
  丹生明里: "02-15",
  濱岸ひより: "09-28",
  松田好花: "04-27",
  上村ひなの: "04-12",
  髙橋未来虹: "09-27",
  高橋未来虹: "09-27",
  森本茉莉: "02-23",
  山口陽世: "02-23",
  石塚瑶季: "08-06",
  岸帆夏: "08-15",
  小西夏菜実: "10-03",
  清水理央: "01-15",
  正源司陽子: "02-14",
  竹内希来里: "02-20",
  平尾帆夏: "07-31",
  平岡海月: "04-09",
  藤嶌果歩: "08-07",
  宮地すみれ: "12-31",
  山下葉留花: "05-20",
  渡辺莉奈: "02-07",
  大野愛実: "05-05",
  佐藤優羽: "09-10",
});

export function normalizeBirthdayKey(name) {
  return String(name || "").replace(/[\s　_]+/g, "").trim();
}

export function getJstMmdd(nowDate = new Date()) {
  if (typeof window !== "undefined") {
    const hook = window.__SAKAMICHI_TEST_MMDD__;
    if (typeof hook === "string" && /^\d{2}-\d{2}$/.test(hook.trim())) {
      return hook.trim();
    }
  }
  const dt = nowDate instanceof Date ? nowDate : new Date(nowDate);
  const jstMs = dt.getTime() + 9 * 60 * 60 * 1000;
  const jst = new Date(jstMs);
  const mm = String(jst.getUTCMonth() + 1).padStart(2, "0");
  const dd = String(jst.getUTCDate()).padStart(2, "0");
  return `${mm}-${dd}`;
}

export function getMemberBirthday(name) {
  const key = normalizeBirthdayKey(name);
  return key ? (SAKAMICHI_BIRTHDAYS[key] || "") : "";
}

export function isMemberBirthdayToday(name, nowDate = new Date()) {
  const bday = getMemberBirthday(name);
  if (!bday) return false;
  return bday === getJstMmdd(nowDate);
}
