# NetPulse v2.0 — מאבחן ומתקן רשת Wi-Fi אוניברסלי (macOS + Windows)

אפליקציית שולחן עבודה מודרנית בעברית (RTL) בעיצוב **Dark Glassmorphism** (עם מתג מעבר למצב בהיר), שמזהה אוטומטית את **ספק התקשורת** ואת **דגם הנתב** שלך ועובדת גם ב-**macOS** וגם ב-**Windows**.

## מה חדש בגרסה 2.0
1. **זיהוי אוטומטי אוניברסלי של ספק ונתב:**
   * מזהה אוטומטית את ספק התקשורת (`ASN`, IP ציבורי, CGNAT, DNS, IPv6 — HOT, בזק, פרטנר, סלקום וכל ספק בעולם).
   * מזהה אוטומטית את יצרן ודגם הנתב לפי Gateway IP, כתובת MAC (OUI) וחתימת HTTP.
   * דרייבר מלא לנתבי **Altice Labs FiberGateway** (כולל `HOTbox 5F / GR140IG`) + אבחון מלא, מפת ARP, סריקת ערוצים, בדיקת DNS ומהירות, והנחיות/תיקונים מותאמים לכל נתב אחר (Bezeq Be, Partner, ASUS, TP-Link/Deco, Xiaomi, Netgear, UniFi, ZTE, Huawei ועוד).
2. **עיצוב מודרני (NetPulse Command Center):**
   * מד בריאות רשת מונפש, מפת טופולוגיה אינטראקטיבית של כל קפיצה (מחשב ← Wi-Fi ← נתב ← ספק ← אינטרנט), גרף פינגים חי (נתב מול אינטרנט), השוואת שרתי DNS, מפת רעש ערוצי 5GHz, ומתג מצב כהה/בהיר.
3. **תאימות מלאה ל-macOS ול-Windows:**
   * **macOS:** `dist/macOS/NetPulse.app` (וגם `dist/WiFiDoctor.app`) — אפליקציית macOS נייטיב (`arm64`, חתומה, עם מנוע מוטמע בפנים).
   * **Windows:** `dist/Windows/NetPulse-Windows/` ו-`dist/NetPulse-Windows.zip` — הרצה בלחיצה כפולה על `NetPulse.bat` בחלון אפליקציה נקי (Edge/Chrome App Mode), כולל `build_windows_exe.ps1` לבניית `NetPulse.exe` עצמאי ב-Windows.

## בנייה מחדש של שתי הפלטפורמות (מ-macOS)
```zsh
chmod +x build_all.sh
./build_all.sh
```
