import type { Lang, Question, Text } from "./data";

export let lang: Lang = "en";

export function setLang(next: Lang): void {
  lang = next;
  document.documentElement.lang = next;
  document.documentElement.dir = next === "fa" ? "rtl" : "ltr";
  try {
    localStorage.setItem("lang", next);
  } catch { /* private browsing */ }
}

export function initialLang(): Lang {
  const asked = new URLSearchParams(location.search).get("lang");
  if (asked === "fa" || asked === "en") return asked;
  try {
    const saved = localStorage.getItem("lang");
    if (saved === "fa" || saved === "en") return saved;
  } catch { /* private browsing */ }
  return navigator.language.startsWith("fa") ? "fa" : "en";
}

export const pick = (text: Text) => text[lang];

export function num(value: number, digits = 0, signed = false): string {
  const rounded = Number(value.toFixed(digits)) || 0; // avoids "-0"
  const text = new Intl.NumberFormat(lang === "fa" ? "fa-IR" : "en-GB", {
    minimumFractionDigits: digits, maximumFractionDigits: digits,
    signDisplay: signed ? "exceptZero" : "auto",
  }).format(rounded).replace("-", "\u2212");
  // Isolated, so that signs stay on the left of the number inside right-to-left text.
  return signed && lang === "fa" ? `\u2066${text}\u2069` : text;
}

export function clock(seconds: number): string {
  const total = Math.floor(seconds / 60);
  const format = new Intl.NumberFormat(lang === "fa" ? "fa-IR" : "en-GB", {
    minimumIntegerDigits: 2, useGrouping: false,
  });
  return `${format.format(Math.floor(total / 60) % 24)}:${format.format(total % 60)}`;
}

const T = {
  tagline: {
    en: "A simulated city of 100,000 people. Change one thing and see who gains.",
    fa: "شهری شبیه‌سازی‌شده با ۱۰۰٬۰۰۰ نفر. یک چیز را عوض کنید و ببینید چه کسی سود می‌کند.",
  },
  otherLang: { en: "فارسی", fa: "English" },
  chooseQuestion: { en: "Pick a question", fa: "یک سؤال انتخاب کنید" },
  custom: { en: "Try your own change", fa: "تغییر خودتان را امتحان کنید" },
  before: { en: "Before", fa: "قبل" },
  after: { en: "After", fa: "بعد" },
  difference: { en: "Difference", fa: "تفاوت" },
  people: { en: "Who gains", fa: "چه کسی سود می‌کند" },
  mapView: { en: "Map view", fa: "نمای نقشه" },
  play: { en: "Play the day", fa: "پخش روز" },
  pause: { en: "Pause", fa: "توقف" },
  ribbon: { en: "Hours lost in queues, per half hour", fa: "ساعت‌های تلف‌شده در صف، هر نیم ساعت" },
  timeOfDay: { en: "Time of day", fa: "ساعت روز" },
  better: { en: "better", fa: "بهتر" },
  worse: { en: "worse", fa: "بدتر" },
  unclear: { en: "no clear change", fa: "تغییر روشنی ندارد" },
  changed: { en: "changed", fa: "تغییر کرد" },
  measure: { en: "Measure", fa: "شاخص" },
  baseline: { en: "Today", fa: "امروز" },
  change: { en: "Change", fa: "تغییر" },
  byIncome: { en: "By household income", fa: "به تفکیک درآمد خانوار" },
  byDistrict: { en: "By neighbourhood", fa: "به تفکیک محله" },
  burdenUnit: { en: "Travel burden, minutes per person per day", fa: "بار سفر، دقیقه برای هر نفر در روز" },
  low: { en: "Lower", fa: "پایین" },
  middle: { en: "Middle", fa: "متوسط" },
  high: { en: "Higher", fa: "بالا" },
  run: { en: "Simulate this change", fa: "این تغییر را شبیه‌سازی کن" },
  running: { en: "Simulating", fa: "در حال شبیه‌سازی" },
  preparing: { en: "Preparing the baseline city, once only", fa: "آماده‌سازی حالت پایه، فقط بار اول" },
  clear: { en: "Clear", fa: "پاک کردن" },
  needServer: {
    en: "This online demo shows prepared scenarios only. To simulate your own, run City Brain on your computer. You need Python 3.12 or newer and Node 22:",
    fa: "این نسخه‌ی آنلاین فقط سناریوهای آماده را نشان می‌دهد. برای شبیه‌سازی تغییر دلخواه، City Brain را روی رایانه‌ی خود اجرا کنید. به Python 3.12 یا بالاتر و Node 22 نیاز دارید:",
  },
  thenOpen: { en: "Then open {n} in your browser.", fa: "سپس {n} را در مرورگر باز کنید." },
  fullGuide: { en: "Full guide on GitHub, including Windows", fa: "راهنمای کامل در GitHub، از جمله برای ویندوز" },
  toolRoad: { en: "Close a street", fa: "بستن خیابان" },
  toolStation: { en: "Add a metro station", fa: "افزودن ایستگاه مترو" },
  toolCentre: { en: "Add a service centre", fa: "افزودن مرکز خدماتی" },
  hintRoad: { en: "Click a street on the map to close or reopen it.", fa: "روی یک خیابان در نقشه کلیک کنید تا بسته یا باز شود." },
  hintNode: { en: "Click a junction on the map to place or remove it.", fa: "روی یک تقاطع در نقشه کلیک کنید تا اضافه یا حذف شود." },
  schoolStart: { en: "School starts at", fa: "شروع مدرسه" },
  everyMin: { en: "every {n} min", fa: "هر {n} دقیقه" },
  frequency: { en: "Time between vehicles", fa: "فاصله‌ی حرکت وسیله‌ها" },
  metroLine: { en: "Metro", fa: "مترو" },
  busLine: { en: "Bus {n}", fa: "اتوبوس {n}" },
  oneRun: {
    en: "One simulated population, so small changes may be noise.",
    fa: "فقط یک جمعیت شبیه‌سازی شده است؛ تغییرهای کوچک ممکن است نویز باشند.",
  },
  manyRuns: {
    en: "Average of {n} simulated populations. Ranges are 95% confidence intervals.",
    fa: "میانگین {n} جمعیت شبیه‌سازی‌شده. بازه‌ها فاصله‌ی اطمینان ۹۵٪ هستند.",
  },
  assumptions: { en: "Assumptions and limits", fa: "فرض‌ها و محدودیت‌ها" },
  close: { en: "Close", fa: "بستن" },
  loadFailed: {
    en: "The scenario data could not be loaded. Check your connection and reload the page.",
    fa: "داده‌ی سناریو بارگذاری نشد. اتصال را بررسی و صفحه را دوباره باز کنید.",
  },
  legendSlow: { en: "Speed compared with an empty street", fa: "سرعت نسبت به خیابان خالی" },
  legendSlowEnds: { en: "slow|free", fa: "کند|روان" },
  legendDiff: { en: "Change in traffic, vehicles per hour", fa: "تغییر ترافیک، خودرو در ساعت" },
  legendPeople: { en: "Change in travel burden, minutes per person per day", fa: "تغییر بار سفر، دقیقه برای هر نفر در روز" },
  legendGrey: { en: "Grey: no clear change", fa: "خاکستری: بدون تغییر روشن" },
  car: { en: "car", fa: "خودرو" },
  bus: { en: "bus", fa: "اتوبوس" },
  metro: { en: "metro", fa: "مترو" },
  serviceCentre: { en: "Service centre", fa: "مرکز خدماتی" },
  station: { en: "Metro station", fa: "ایستگاه مترو" },
  school: { en: "School", fa: "مدرسه" },
  perHour: { en: "vehicles per hour", fa: "خودرو در ساعت" },
  ofFree: { en: "of free speed", fa: "از سرعت آزاد" },
  closedRoad: { en: "Closed to cars", fa: "بسته برای خودرو" },
} satisfies Record<string, Text>;

export type Key = keyof typeof T;
export const t = (key: Key, n?: string | number) =>
  T[key][lang].replace("{n}", n === undefined ? "" : String(n));

export const QUESTIONS: Record<Question, Text> = {
  metro: { en: "What if the metro gets a new station?", fa: "اگر یک ایستگاه مترو اضافه شود، چه می‌شود؟" },
  school: { en: "What if school starts at another time?", fa: "اگر ساعت شروع مدرسه عوض شود، ترافیک چه تغییری می‌کند؟" },
  service: { en: "Where should a new service centre go?", fa: "بهترین جای یک مرکز خدماتی جدید کجاست؟" },
  waiting: { en: "Can the same buses mean less waiting?", fa: "با همین اتوبوس‌ها می‌شود زمان انتظار را کم کرد؟" },
  closure: { en: "What if a bridge closes?", fa: "اگر یک پل بسته شود، مسیرها چگونه عوض می‌شوند؟" },
};

/** good: -1 lower is better, 1 higher is better, 0 neither */
export const MEASURES: Record<string, { label: Text; unit: Text; digits: number; scale: number; good: number }> = {
  person_cost: { label: { en: "Travel burden per person", fa: "بار سفر هر نفر" }, unit: { en: "min", fa: "دقیقه" }, digits: 1, scale: 1, good: -1 },
  car_delay_h: { label: { en: "Time lost in queues", fa: "زمان تلف‌شده در صف" }, unit: { en: "hours", fa: "ساعت" }, digits: 0, scale: 1, good: -1 },
  worst_hour_delay_h: { label: { en: "Lost in the worst hour", fa: "تلف‌شده در بدترین ساعت" }, unit: { en: "hours", fa: "ساعت" }, digits: 0, scale: 1, good: -1 },
  trip_time: { label: { en: "Average trip", fa: "میانگین هر سفر" }, unit: { en: "min", fa: "دقیقه" }, digits: 1, scale: 1, good: -1 },
  wait_time: { label: { en: "Wait per transit trip", fa: "انتظار در هر سفر عمومی" }, unit: { en: "min", fa: "دقیقه" }, digits: 1, scale: 1, good: -1 },
  left_behind: { label: { en: "Left behind by full vehicles", fa: "جامانده از وسیله‌ی پر" }, unit: { en: "people", fa: "نفر" }, digits: 0, scale: 1, good: -1 },
  metro_riders: { label: { en: "Metro boardings", fa: "سوارشدن به مترو" }, unit: { en: "people", fa: "نفر" }, digits: 0, scale: 1, good: 0 },
  service_time: { label: { en: "Trip to a service centre", fa: "سفر تا مرکز خدماتی" }, unit: { en: "min", fa: "دقیقه" }, digits: 1, scale: 1, good: -1 },
  late_share: { label: { en: "Late for work or school", fa: "دیر رسیدن به کار یا مدرسه" }, unit: { en: "%", fa: "٪" }, digits: 1, scale: 100, good: -1 },
  job_access: { label: { en: "Jobs within 30 min without a car", fa: "شغل‌های در دسترس تا ۳۰ دقیقه، بدون خودرو" }, unit: { en: "%", fa: "٪" }, digits: 1, scale: 100, good: 1 },
  share_car: { label: { en: "Trips by car", fa: "سفر با خودرو" }, unit: { en: "%", fa: "٪" }, digits: 1, scale: 100, good: 0 },
  car_km: { label: { en: "Distance driven", fa: "مسافت طی‌شده با خودرو" }, unit: { en: "km", fa: "کیلومتر" }, digits: 0, scale: 1, good: 0 },
};

export const SHOWN: Record<Question | "custom", string[]> = {
  metro: ["metro_riders", "job_access", "wait_time", "left_behind", "car_delay_h", "share_car"],
  school: ["car_delay_h", "worst_hour_delay_h", "late_share", "left_behind", "trip_time"],
  service: ["service_time", "trip_time", "car_delay_h", "share_car"],
  waiting: ["wait_time", "left_behind", "job_access", "share_car", "car_delay_h"],
  closure: ["car_delay_h", "trip_time", "car_km", "metro_riders", "late_share", "share_car"],
  custom: ["car_delay_h", "trip_time", "wait_time", "service_time", "metro_riders", "job_access", "late_share", "share_car"],
};

export const ASSUMPTIONS: Text[] = [
  { en: "The city is invented. Results show how this model behaves, not what a real city would do.", fa: "این شهر ساختگی است. نتایج رفتار همین مدل را نشان می‌دهند، نه پیش‌بینی یک شهر واقعی." },
  { en: "20,000 simulated people stand for 100,000 residents.", fa: "۲۰٬۰۰۰ عامل شبیه‌سازی‌شده نماینده‌ی ۱۰۰٬۰۰۰ نفرند." },
  { en: "Travel burden adds up travel time, with walking and waiting counted double, plus fares, fuel and parking converted to minutes. A minute is worth more money to richer households.", fa: "بار سفر یعنی زمان سفر (پیاده‌روی و انتظار دوبرابر حساب می‌شود) به‌علاوه‌ی کرایه، سوخت و پارکینگ که به دقیقه تبدیل شده‌اند. ارزش پولی هر دقیقه برای خانوار پردرآمد بیشتر است." },
  { en: "People switch between walking, driving and transit, change routes and leave earlier or later. They do not cancel trips, move house or change jobs.", fa: "مردم بین پیاده‌روی، خودرو و حمل‌ونقل عمومی جابه‌جا می‌شوند، مسیر را عوض می‌کنند و زودتر یا دیرتر راه می‌افتند. ولی سفری حذف نمی‌شود و محل زندگی و کار ثابت است." },
  { en: "Traffic lights are averaged into junction delays. Buses get stuck in traffic but do not add to it.", fa: "چراغ‌های راهنمایی به‌صورت تأخیر میانگین تقاطع‌ها آمده‌اند. اتوبوس در ترافیک می‌ماند ولی خودش به ترافیک نمی‌افزاید." },
  { en: "Preferences and street capacities are plausible assumptions, not estimates from surveys or counts.", fa: "ترجیح‌ها و ظرفیت خیابان‌ها فرض‌های معقول‌اند، نه برآورد از پیمایش یا شمارش ترافیک." },
  { en: "Building and running costs are not included.", fa: "هزینه‌ی ساخت و بهره‌برداری حساب نشده است." },
];
