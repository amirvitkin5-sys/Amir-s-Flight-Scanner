# ✈️ מעקב טיסות — חיפוש, מעקב והתראות במייל

מערכת אישית לניהול חיפושי טיסות עצמאיים: לוח בקרה בווב (עברית, מותאם מובייל), בדיקה אוטומטית פעמיים ביום, והתראה **במייל בלבד** כשנמצא דיל אמיתי.

![לוח הבקרה](docs/dashboard.png)

**סטאק:** Python 3.11+ · FastAPI · SQLite · HTML/CSS/JS ללא build · Jinja2 (מיילים) · httpx (ספקים).

---

## התקנה והרצה מקומית (5 דקות)

```bash
git clone https://github.com/amirvitkin5-sys/Amir-s-Flight-Scanner.git
cd Amir-s-Flight-Scanner
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # Windows: copy .env.example .env
uvicorn app.main:app --port 8000
```

פתחו את http://localhost:8000. בהפעלה הראשונה נוצר אוטומטית חיפוש #1: **"טיסה לאיטליה אחרי החתונה"**
(TLV → רומא/מילאנו/ונציה/נאפולי, שדות סמוכים, Open-Jaw, שילוב כרטיסים, 2 נוסעים, ±2 ימים).
לחצו **ערוך** כדי לעדכן תאריכים ותקציב לפי מועד החתונה, ואז **חפש אפשרויות עכשיו**.

> בלי מפתחות API המערכת עובדת עם **ספק דמו (Mock)**. המחירים בו מדומים אבל ריאליסטיים, כדי שתוכלו לנסות את כל הזרימה (כולל מיילים) לפני שמחברים מקור אמיתי.

בדיקות: `pip install -r requirements-dev.txt && pytest -q`

---

## הגדרת מייל בפועל

המייל הוא ערוץ ההתראות היחיד. ההגדרה נעשית ב-`.env`. אחרי כל שינוי ב-`.env` יש להפעיל את השרת מחדש. לבדיקה לחצו בממשק על **"שלח מייל בדיקה"**, או הריצו `python -m app.cli test-email`.

### אפשרות א׳: Gmail עם App Password (הכי פשוט)
1. ב-[חשבון Google](https://myaccount.google.com/security) הפעילו **אימות דו-שלבי**.
2. היכנסו ל-[App Passwords](https://myaccount.google.com/apppasswords), צרו סיסמה בשם "Flight Tracker" והעתיקו את 16 התווים.
3. ב-`.env`:
   ```
   EMAIL_PROVIDER=smtp
   SMTP_HOST=smtp.gmail.com
   SMTP_PORT=587
   SMTP_USER=you@gmail.com
   SMTP_PASSWORD=abcdefghijklmnop
   EMAIL_FROM=you@gmail.com
   ALERT_EMAIL_TO=you@gmail.com
   ```

### אפשרות ב׳: Resend
1. נרשמים ב-[resend.com](https://resend.com) ויוצרים API Key.
2. לבדיקות אפשר לשלוח מ-`onboarding@resend.dev`, ורק לכתובת של בעל החשבון. לשליחה רגילה צריך לאמת דומיין.
3. ב-`.env`:
   ```
   EMAIL_PROVIDER=resend
   RESEND_API_KEY=re_xxx
   EMAIL_FROM=Flights <alerts@your-domain.com>
   ALERT_EMAIL_TO=you@gmail.com
   ```

אפשר גם להגדיר בכל חיפוש כתובת מייל משלו (שדה "מייל להתראות לחיפוש זה").

---

## הפעלת הבדיקה המתוזמנת פעמיים ביום

ברירת המחדל היא **08:30 ו-18:30 שעון ישראל** (`SCHEDULE_TIMES`, `TIMEZONE`). בכל ריצה מתוזמנת:
1. לכל חיפוש פעיל נבדק אם היום מוגדר אצלו כ"יום טוב לחיפוש". ברירת המחדל: ראשון, שלישי, רביעי, שישי. חיפוש שהיום לא מוגדר אצלו מדולג.
2. החיפושים רצים במקביל, וכל אחד עצמאי: כשל באחד לא משפיע על האחרים.
3. מייל נשלח **רק** אם נמצא דיל **חדש**: טיסה שעוד לא נשלחה עליה התראה, או שמחירה ירד לפחות ב-`REALERT_PRICE_DROP_PCT` (5%) מאז ההתראה הקודמת. אם אין דיל חדש, לא נשלח מייל.

בחרו **אחת** מהדרכים:

| דרך | מתי מתאים | איך |
|---|---|---|
| **מתזמן פנימי** (ברירת מחדל) | השרת רץ כל הזמן (מחשב ביתי, VPS, Docker) | `ENABLE_INTERNAL_SCHEDULER=true` ולהשאיר את `uvicorn` רץ |
| **cron** (Linux/macOS) | מחשב שדולק, בלי להשאיר שרת רץ | `deploy/crontab.example`, וב-`.env` להגדיר `ENABLE_INTERNAL_SCHEDULER=false` |
| **Windows Task Scheduler** | מחשב Windows | `powershell -ExecutionPolicy Bypass -File deploy\windows-task.ps1` |
| **systemd** | שרת Linux / Raspberry Pi | `deploy/flight-tracker.service` |
| **Docker** | כל שרת | `docker compose up -d --build` |
| **GitHub Actions** | בענן, בלי שרת | `.github/workflows/scheduled-check.yml` ו-Secrets בריפו. העריכה נעשית מקומית, כי אין אתר זמין בענן |

הפקודה ש-cron מריץ היא `python -m app.cli run-scheduled`. המערכת זוכרת איזה חלון זמן כבר רץ, ולכן לא תהיה ריצה כפולה גם אם גם המתזמן הפנימי וגם cron פעילים.

פקודות CLI נוספות:
```bash
python -m app.cli list                 # רשימת החיפושים
python -m app.cli run 1                # הפעלה ידנית של חיפוש 1 (עוקף ימים טובים)
python -m app.cli run 1 --email        # ...ושליחת התוצאות במייל
python -m app.cli run-all              # הפעלה ידנית לכל החיפושים
python -m app.cli run-scheduled --force
```

---

## ספקי נתונים (APIs)

שכבת `FlightProvider` אוספת מכל הספקים המוגדרים במקביל, מנרמלת את התוצאות, מאחדת כפילויות (אותה טיסה ממקורות שונים, נשמר המחיר הזול) ומוסיפה לכל תוצאה קישורי בדיקה.

| ספק | מצב (דצמבר 2026) | מה הוא נותן | משתנה |
|---|---|---|---|
| **SerpApi, Google Flights** | ✅ פתוח להרשמה, יש תוכנית חינמית | מחירי Google בזמן אמת, כמה שדות בשאילתה אחת, Multi-City, טווח מחיר טיפוסי (מחיר ייחוס עונתי) | `SERPAPI_API_KEY` |
| **Duffel** | ✅ פתוח להרשמה | תעריפי NDC ולואו-קוסט, Multi-City, פרטי כבודה | `DUFFEL_ACCESS_TOKEN` |
| **Amadeus** | ⚠️ פורטל ה-Self-Service **נסגר ב-2026**, נשארה רק גישת Enterprise בחוזה | Flight Offers, Multi-City, מדדי מחיר היסטוריים | `AMADEUS_CLIENT_ID/SECRET`, `AMADEUS_BASE_URL` |
| **Kiwi Tequila** | ⚠️ לשותפי B2B בלבד, אין הרשמה עצמית | טווחי תאריכים, שילובי לואו-קוסט, "קונקשן וירטואלי" | `KIWI_TEQUILA_API_KEY` |
| **Mock** | ✅ תמיד זמין | נתוני דמו ריאליסטיים לבדיקה | — |

**המלצה:** לחבר SerpApi. אם רוצים מקור נוסף, להוסיף Duffel. המתאמים ל-Amadeus ול-Kiwi כלולים ומוכנים, אבל יעבדו רק אם יש לכם גישה. מומלץ לבדוק את המצב העדכני של כל ספק לפני ההרשמה.

**חיסכון במכסות:** `MAX_API_CALLS_PER_PROVIDER_RUN` (ברירת מחדל 12) מגביל את מספר הקריאות לכל ספק בכל ריצה. גמישות של ±2 יוצרת 25 צירופי תאריכים, ולכן המערכת מתעדפת: קודם תאריכי הבסיס, אחר כך תאריכים קרובים, ואחר כך יציאה באמצע שבוע. Google Flights מקבל את כל השדות הסמוכים בשאילתה אחת. בתוכנית החינמית של SerpApi כדאי לשמור על גמישות ±1, או להוריד את המכסה.

הוספת ספק חדש: יוצרים מחלקה ב-`app/providers/` שיורשת מ-`FlightProvider`, מממשים בה `round_trip` ו-`one_way` (ואם אפשר גם `multi_city`), ורושמים אותה ב-`app/providers/__init__.py`.

---

## איך זה עובד

### כללי חיפוש
- **מוצא ברירת מחדל:** `TLV`.
- **קונקשנים (מצב "אוטומטי"):** ליעד באירופה (או עד `NEAR_DESTINATION_MAX_KM`) **רק טיסות ישירות**. ליעד רחוק **קונקשן מותר**, ועצירה של 1.5–4 שעות מועדפת בדירוג. עצירה מתחת ל-40 דקות או מעל 12 שעות נפסלת. אפשר לקבוע כלל אחר בכל חיפוש.
- **כבודה:** אם ביקשתם טרולי או מזוודה והתעריף לא כולל אותם (בדרך כלל בלואו-קוסט), נוספת למחיר הערכת עלות (`CABIN_BAG_FEE_ESTIMATE`, `CHECKED_BAG_FEE_ESTIMATE`) ומסומנת בבירור. כך ההשוואה בין לואו-קוסט לחברות רגילות הוגנת.

### טכניקות מתקדמות (מפעילים או מכבים בכל חיפוש)
1. **שדות סמוכים:** ‏ROM→`FCO,CIA` · MIL→`MXP,LIN,BGY` · VCE→`VCE,TSF,VRN,BLQ` · NAP→`NAP,BRI`. יש גם קודי אזור: `IT_NORTH`, `IT_SOUTH` (`NAP,BRI,CTA,PMO`), `IT_CENTER`.
2. **Open-Jaw:** נוחתים בעיר אחת וחוזרים מאחרת (למשל רומא ← → ונציה). נבדק גם ככרטיס אחד (Multi-City) וגם כשני כרטיסים.
3. **One-Way Mix (Hacker Fare):** הלוך בחברה אחת וחזור באחרת. מוצג המחיר המשולב, עם תג "שני כרטיסים". אין הגנת חיבור בין שני כרטיסים נפרדים.
4. **גמישות תאריכים ±1 עד ±3:** בממשק מוצגת **מטריצת תאריכים** עם המחיר הזול ביותר לכל צירוף של יציאה וחזרה.

### תקציב, ממוצע עונתי ודילים
- **תקציב יעד** (לנוסע או לכל הנוסעים, היחידה נשמרת ומוצגת): אופציה היא דיל אם היא **בתוך התקציב**.
- **בלי תקציב:** המערכת מחשבת **מחיר ממוצע עונתי** לנוסע, בשקלול של:
  - נתוני שוק מהספקים (טווח המחיר הטיפוסי של Google Flights, ומדדי Amadeus אם יש גישה);
  - היסטוריית המחירים שהמערכת עצמה אספה לחיפוש הזה ב-45 הימים האחרונים;
  - מודל עונתי: מרחק, חודש וחגים (קיץ, פסח, תשרי, סוף דצמבר), זמן עד הטיסה ויום בשבוע.

  אופציה היא דיל אם היא **לפחות 15% מתחת** לממוצע (`DEAL_THRESHOLD_PCT`).
- **בכל תוצאה מצוין מול מה היא הושוותה**, למשל: "18% מתחת לממוצע העונתי ($493 לנוסע)" או "12% מתחת לתקציב ($450 לנוסע)".
- בהתחלה הממוצע מבוסס בעיקר על המודל, ולכן רמת הוודאות שלו נמוכה. עם כל ריצה וכל ספק אמיתי שמחובר, הוא נעשה מדויק יותר. רמת הוודאות מוצגת בממשק.

### "איפה עוד לבדוק"
לכל תוצאה נוצרים קישורים ישירים, באותם תאריכים ובאותו מסלול, ל-**Google Flights**, **Skyscanner**, **Kayak**, **Momondo**, ולאתר חברת התעופה. ל-Ryanair, Wizz ו-easyJet הקישור פותח ישר את החיפוש. קישורי Open-Jaw נפתחים במצב Multi-City.

---

## מבנה הפרויקט

```
Amir-s-Flight-Scanner/
├── app/
│   ├── main.py            # FastAPI: API + הגשת הממשק
│   ├── config.py          # טעינת .env
│   ├── models.py          # מודלים: חיפוש, הצעה מנורמלת, ריצה
│   ├── db.py              # SQLite: חיפושים, ריצות, היסטוריית מחירים, התראות שנשלחו
│   ├── airports.py        # שדות, ערים/אזורים, שדות סמוכים, כלל קרוב/רחוק, אתרי חברות
│   ├── pricing.py         # ממוצע עונתי, תקציב, הגדרת דיל
│   ├── runner.py          # מנוע הריצה: תכנון, איסוף מקבילי, סינון, שילובים, התראות
│   ├── deeplinks.py       # קישורי Google Flights / Skyscanner / Kayak / Momondo / חברות
│   ├── emailer.py         # SMTP / Resend
│   ├── scheduler.py       # מתזמן פנימי + מניעת ריצה כפולה
│   ├── seed.py            # החיפוש "טיסה לאיטליה אחרי החתונה"
│   ├── cli.py             # פקודות ל-cron
│   ├── providers/         # base, mock, serpapi, duffel, amadeus, kiwi
│   └── templates/         # מייל HTML + טקסט
├── static/                # ממשק הווב (index.html, app.js, styles.css)
├── tests/                 # pytest
├── deploy/                # cron, systemd, Windows Task Scheduler
├── .github/workflows/     # בדיקה מתוזמנת ב-GitHub Actions (אופציונלי)
├── Dockerfile, docker-compose.yml
└── .env.example
```

### API עיקרי
| | |
|---|---|
| `GET/POST /api/searches` · `GET/PUT/DELETE /api/searches/{id}` | ניהול חיפושים |
| `POST /api/searches/{id}/toggle` | השהיה או הפעלה |
| `POST /api/searches/{id}/run` | חיפוש ידני מיידי (עוקף ימים טובים) |
| `POST /api/run-all` | חיפוש ידני בכל החיפושים |
| `POST /api/searches/{id}/email` | שליחת התוצאות האחרונות למייל |
| `GET /api/searches/{id}/email-preview` | תצוגה מקדימה של המייל |
| `POST /api/test-email` | מייל בדיקה |
| `GET /docs` | תיעוד אינטראקטיבי |

> ⚠️ אין בממשק התחברות. הריצו אותו מקומית, או מאחורי סיסמה או VPN, אם הוא חשוף לאינטרנט.
