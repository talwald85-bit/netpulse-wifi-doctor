"""
Localhost-only Multi-Threaded HTTP API & UI Server for WiFiDoctor v2.0 (macOS + Windows).
Strictly binds to 127.0.0.1 — never exposes any port to the LAN.
"""

import json
import os
import sys
import threading
import time
import urllib.parse
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .analyzer import analyze_all, build_suggested_fix_plan, generate_report_text
from .os_diag import (
    benchmark_dns_servers,
    collect_os_network_info,
    detect_isp_info,
    flush_dns_cache,
    refresh_wifi_adapter,
    run_ping,
    run_speed_and_bufferbloat,
    set_local_ipv6_mode,
)
from .router_engine import AlticeFGWDriver, detect_router

LOCK = threading.Lock()
STATE = {
    "status": "מוכן לסריקה — המערכת תזהה אוטומטית את הנתב וספק התקשורת שלך.",
    "busy": False,
    "busy_task": "",
    "error": None,
    "os_info": None,
    "isp_info": None,
    "router_fp": None,
    "router_connected": False,
    "router_diag": None,
    "pings": {},
    "dns_bench": [],
    "speed": None,
    "score": 0,
    "issues": [],
    "topology": [],
    "fix_plan": build_suggested_fix_plan(),
    "backup_snapshot": None,
    "before_bench": None,
    "after_bench": None,
    "ipv6_test_result": None,
    "logs": [],
}

# Memory-only session credentials (cleared on disconnect / exit, never saved to disk)
CREDS = {"ip": "", "username": "", "password": ""}


def add_log(msg: str):
    ts = datetime.now().strftime("%H:%M:%S")
    with LOCK:
        STATE["logs"].insert(0, f"[{ts}] {msg}")
        STATE["logs"] = STATE["logs"][:120]


def set_status(msg: str, busy=None, task=None):
    with LOCK:
        STATE["status"] = msg
        if busy is not None:
            STATE["busy"] = busy
        if task is not None:
            STATE["busy_task"] = task


def recompute():
    with LOCK:
        score, issues, topo = analyze_all(
            STATE["os_info"],
            STATE["isp_info"],
            STATE["router_fp"],
            STATE["router_diag"],
            STATE["pings"],
            STATE["dns_bench"],
            STATE["speed"],
        )
        STATE["score"] = score
        STATE["issues"] = issues
        STATE["topology"] = topo


def capture_bench():
    os_i = STATE["os_info"] or {}
    rp = (STATE["pings"] or {}).get("router") or {}
    gp = (STATE["pings"] or {}).get("google") or {}
    sp = STATE["speed"] or {}
    return {
        "channel": os_i.get("channel", 0),
        "band": os_i.get("band", ""),
        "tx_rate_mbps": os_i.get("tx_rate_mbps", 0),
        "noise": os_i.get("noise", 0),
        "rssi": os_i.get("rssi", 0),
        "router_ping_avg": rp.get("avg_ms") if rp.get("reachable") else None,
        "router_jitter": rp.get("jitter_ms") if rp.get("reachable") else None,
        "google_ping_avg": gp.get("avg_ms") if gp.get("reachable") else None,
        "google_jitter": gp.get("jitter_ms") if gp.get("reachable") else None,
        "downlink_mbps": sp.get("downlink_mbps") if not sp.get("error") else None,
        "uplink_mbps": sp.get("uplink_mbps") if not sp.get("error") else None,
        "resp_rpm": sp.get("resp_rpm") if not sp.get("error") else None,
    }


def do_local_scan():
    with LOCK:
        STATE["error"] = None
    set_status("מזהה אוטומטית Wi-Fi, נתב, ספק תקשורת, DNS ופינגים...", True, "local")
    add_log("מתחיל סריקה אוטומטית של הרשת, הנתב והספק...")

    os_info = collect_os_network_info()
    with LOCK:
        STATE["os_info"] = os_info
    gw = os_info.get("gateway_ip", "192.168.1.1")
    gw_mac = os_info.get("gateway_mac", "")
    add_log(f"זוהה שער ברירת מחדל: {gw} (MAC: {gw_mac or '—'}) | Wi-Fi: {os_info.get('band')} ערוץ {os_info.get('channel')} ({os_info.get('tx_rate_mbps')} Mbps).")

    with ThreadPoolExecutor(max_workers=7) as ex:
        f_fp = ex.submit(detect_router, gw, gw_mac)
        f_isp = ex.submit(detect_isp_info, os_info.get("dns_servers"), os_info.get("global_ipv6", ""))
        f_dns = ex.submit(benchmark_dns_servers, os_info.get("dns_servers"))
        f_pr = ex.submit(run_ping, gw, "נתב מקומי", 16, False)
        f_pg = ex.submit(run_ping, "8.8.8.8", "Google DNS", 16, False)
        f_p4 = ex.submit(run_ping, "1.1.1.1", "Cloudflare IPv4", 12, False)
        f_p6 = ex.submit(run_ping, "2606:4700:4700::1111", "Cloudflare IPv6", 8, True) if os_info.get("has_global_ipv6") else None

        router_fp = f_fp.result()
        isp_info = f_isp.result()
        dns_bench = f_dns.result()
        pings = {
            "router": f_pr.result(),
            "google": f_pg.result(),
            "cf4": f_p4.result(),
            "cf6": f_p6.result() if f_p6 else None,
        }

    with LOCK:
        STATE["router_fp"] = router_fp
        STATE["isp_info"] = isp_info
        STATE["dns_bench"] = dns_bench
        STATE["pings"] = pings
        STATE["fix_plan"] = build_suggested_fix_plan(STATE["router_diag"], os_info)

    add_log(f"זוהה ספק: {isp_info.get('isp')} ({isp_info.get('asn') or 'מקומי'}) | זוהה נתב: {router_fp.get('brand')} {router_fp.get('model')}.")
    recompute()
    if STATE["before_bench"] is None:
        with LOCK:
            STATE["before_bench"] = capture_bench()
    set_status("הסריקה והזיהוי האוטומטי הושלמו!", False, "")


def do_speed_test():
    with LOCK:
        STATE["error"] = None
    set_status("מריץ בדיקת מהירות ו-Bufferbloat (כ-15–35 שניות)...", True, "speed")
    add_log("מתחיל בדיקת מהירות ותגובתיות תחת עומס...")
    res = run_speed_and_bufferbloat()
    with LOCK:
        STATE["speed"] = res
        if res.get("error"):
            STATE["error"] = res["error"]
    if not res.get("error"):
        add_log(f"מהירות ({res['engine']}): הורדה {res['downlink_mbps']} Mbps | העלאה {res['uplink_mbps']} Mbps | תגובתיות {res['resp_rpm']} RPM ({res['resp_ms']} ms).")
    recompute()
    set_status("בדיקת המהירות וה-Bufferbloat הושלמה.", False, "")


def do_router_scan(ip, username, password):
    with LOCK:
        STATE["error"] = None
    set_status(f"מתחבר לנתב {ip} בקריאה בלבד...", True, "router")
    add_log(f"מתחיל זיהוי והתחברות בקריאה בלבד לנתב {ip}...")

    os_i = STATE["os_info"] or {}
    fp = detect_router(ip, os_i.get("gateway_mac", ""))
    with LOCK:
        STATE["router_fp"] = fp

    if fp["driver"] != "altice_fgw":
        msg = f"זוהה נתב מסוג {fp['brand']} ({fp['model'] or ip}). סריקת הרשת המקומית ותיקוני המערכת זמינים במלואם; שינוי הגדרות אוטומטי בנתב זה מתבצע דרך ממשק הנתב ({fp['admin_url']})."
        add_log(msg)
        with LOCK:
            STATE["router_connected"] = False
            STATE["error"] = msg
        recompute()
        set_status("זוהה נתב כללי — ראה הנחיות מותאמות במרכז התיקונים.", False, "")
        return

    try:
        drv = AlticeFGWDriver(ip)
        drv.login(username, password)
        CREDS["ip"], CREDS["username"], CREDS["password"] = ip, username, password
        set_status("אוסף נתוני סיב אופטי, ערוצי רעש, יציאות LAN ומכשירי Mesh...", True, "router")
        diag = drv.fetch_diagnostics()

        # Re-check ISP with router WAN IP for accurate CGNAT detection
        isp_info = detect_isp_info(os_i.get("dns_servers"), os_i.get("global_ipv6", ""), diag.get("wan_ipv4", ""))

        with LOCK:
            STATE["router_connected"] = True
            STATE["router_diag"] = diag
            STATE["isp_info"] = isp_info
            STATE["fix_plan"] = build_suggested_fix_plan(diag, STATE["os_info"])
        add_log(f"התחברות וסריקת נתב {diag['name']} הושלמו: 5GHz ערוץ {diag['active_ch_5']}, 2.4GHz ערוץ {diag['active_ch_24']}, {diag['mesh_units_count']} יחידות Mesh.")
        recompute()
        set_status("סריקת הנתב הושלמה בהצלחה (קריאה בלבד).", False, "")
    except Exception as e:
        with LOCK:
            STATE["router_connected"] = False
            STATE["error"] = str(e)
        add_log(f"שגיאת התחברות לנתב: {e}")
        set_status("ההתחברות לנתב נכשלה.", False, "")


def do_apply_fixes(plan):
    with LOCK:
        STATE["error"] = None
        diag = STATE["router_diag"]
    if not diag or not CREDS["password"]:
        with LOCK:
            STATE["error"] = "יש להתחבר לנתב נתמך לפני החלת שינויים."
        return

    set_status("שומר גיבוי (Snapshot) ומחיל את השינויים שאישרת...", True, "fixes")
    drv = AlticeFGWDriver(CREDS["ip"])
    try:
        drv.login(CREDS["username"], CREDS["password"])
        with LOCK:
            if STATE["before_bench"] is None:
                STATE["before_bench"] = capture_bench()
            if STATE["backup_snapshot"] is None:
                STATE["backup_snapshot"] = drv.make_snapshot(diag)
                add_log("נשמר גיבוי אוטומטי של הגדרות הנתב לצורך שחזור (Undo).")

        if plan.get("fix_dhcp"):
            new_dhcp = dict(diag["dhcp"])
            new_dhcp["leaseTime"] = int(plan.get("target_dhcp", 86400))
            drv.apply_dhcp(new_dhcp)
            add_log(f"DHCP Lease Time עודכן ל-{new_dhcp['leaseTime']} שניות.")

        if plan.get("fix_5ghz") or plan.get("fix_24ghz"):
            r24 = dict(diag["radio_24"])
            r5 = dict(diag["radio_5"])
            if plan.get("fix_24ghz"):
                r24["channel"] = int(plan.get("target_24ghz", 11))
                r24["bandwidth"] = 1
            if plan.get("fix_5ghz"):
                r5["channel"] = int(plan.get("target_5ghz", 44))
                r5["bandwidth"] = 7
            set_status(f"מחיל ערוצי Wi-Fi (5GHz={r5['channel']}, 2.4GHz={r24['channel']}) — ניתוק רגעי של כ-15 שניות...", True, "fixes")
            add_log(f"מחיל שינוי ערוצים בנתב: 5GHz→{r5['channel']}, 2.4GHz→{r24['channel']}...")
            drv.apply_wifi_channels(diag["is_smart_mesh"], r24, r5)
            time.sleep(16)

        set_status("מאמת הגדרות חדשות ובודק חיבור Wi-Fi...", True, "fixes")
        do_router_scan(CREDS["ip"], CREDS["username"], CREDS["password"])

        os_check = collect_os_network_info()
        if os_check.get("band") == "2.4GHz":
            add_log("המחשב עבר זמנית ל-2.4GHz — מרענן Wi-Fi לחזרה ל-5GHz...")
            refresh_wifi_adapter(os_check.get("interface", "en0"), os_check.get("ssid", ""))
            time.sleep(5)

        do_local_scan()
        with LOCK:
            STATE["after_bench"] = capture_bench()
        add_log("כל התיקונים שאושרו הוחלו ואומתו בהצלחה!")
        set_status("כל התיקונים הוחלו ואומתו בהצלחה!", False, "")
    except Exception as e:
        with LOCK:
            STATE["error"] = f"שגיאה בהחלת תיקונים: {e}"
        add_log(f"שגיאה בהחלת תיקונים: {e}")
        set_status("שגיאה בהחלת התיקונים.", False, "")


def do_rollback():
    with LOCK:
        snap = STATE["backup_snapshot"]
        STATE["error"] = None
    if not snap or not CREDS["password"]:
        return
    set_status("משחזר את הגדרות הנתב מהגיבוי...", True, "rollback")
    try:
        drv = AlticeFGWDriver(CREDS["ip"])
        drv.login(CREDS["username"], CREDS["password"])
        drv.apply_dhcp(snap["dhcp"])
        drv.apply_wifi_channels(snap["is_smart_mesh"], snap["radio_24"], snap["radio_5"])
        time.sleep(14)
        do_router_scan(CREDS["ip"], CREDS["username"], CREDS["password"])
        do_local_scan()
        add_log("הגדרות הנתב שוחזרו בהצלחה מהגיבוי המקורי.")
        set_status("הגדרות הנתב שוחזרו בהצלחה.", False, "")
    except Exception as e:
        with LOCK:
            STATE["error"] = f"שגיאה בשחזור: {e}"
        add_log(f"שגיאה בשחזור: {e}")
        set_status("השחזור נכשל.", False, "")


def do_ipv6_ab_test():
    set_status("שלב 1/3: מודד ביצועים עם IPv6 דולק...", True, "ipv6")
    add_log("מתחיל בדיקת השוואת IPv6 מקומית (מוחזר אוטומטית בסיום)...")
    with_v6 = run_speed_and_bufferbloat()
    set_status("שלב 2/3: מעביר זמנית ל-IPv4 בלבד (מקומי במחשב) ומודד...", True, "ipv6")
    iface = (STATE["os_info"] or {}).get("interface", "Wi-Fi")
    ok, err = set_local_ipv6_mode("linklocal", iface)
    v4_only = None
    try:
        if ok:
            time.sleep(2)
            v4_only = run_speed_and_bufferbloat()
    finally:
        set_status("שלב 3/3: מחזיר אוטומטית ל-IPv6 Automatic...", True, "ipv6")
        set_local_ipv6_mode("automatic", iface)
        time.sleep(2)

    if v4_only and not v4_only.get("error") and not with_v6.get("error"):
        rec = (
            "להשאיר IPv6 דולק (מהיר ויציב יותר תחת עומס)."
            if with_v6["downlink_mbps"] >= v4_only["downlink_mbps"] * 0.9
            else "IPv4 בלבד היה מהיר יותר בבדיקה זו (ודא שלא היה עומס מקביל בבית)."
        )
        res = {
            "with_v6": with_v6,
            "v4_only": v4_only,
            "recommendation": rec,
        }
    else:
        res = {"error": err or "לא ניתן היה להשלים את הבדיקה (ייתכן שנדרשות הרשאות מנהל ב-Windows). המחשב הוחזר ל-Automatic."}
    with LOCK:
        STATE["ipv6_test_result"] = res
    add_log("בדיקת IPv6 הסתיימה והמחשב הוחזר אוטומטית למצב המקורי.")
    set_status("בדיקת IPv6 הסתיימה — ההגדרה הוחזרה אוטומטית.", False, "")


class AppHandler(BaseHTTPRequestHandler):
    ui_dir = ""

    def log_message(self, format, *args):
        pass  # Keep stdout clean

    def _send_json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body_json(self):
        ln = int(self.headers.get("Content-Length", "0") or 0)
        if ln <= 0:
            return {}
        raw = self.rfile.read(ln).decode("utf-8", errors="replace")
        return json.loads(raw) if raw else {}

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/api/state":
            with LOCK:
                snap = dict(STATE)
            self._send_json(snap)
            return

        if path == "/api/report":
            with LOCK:
                txt = generate_report_text(STATE)
            self._send_json({"report": txt})
            return

        # Serve static UI files
        rel = "index.html" if path in ("/", "/index.html") else path.lstrip("/")
        if ".." in rel:
            self.send_error(403)
            return
        full = os.path.join(self.ui_dir, rel)
        if not os.path.isfile(full):
            self.send_error(404)
            return
        ctype = "text/html; charset=utf-8"
        if rel.endswith(".css"):
            ctype = "text/css; charset=utf-8"
        elif rel.endswith(".js"):
            ctype = "application/javascript; charset=utf-8"
        elif rel.endswith(".svg"):
            ctype = "image/svg+xml"
        with open(full, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        body = self._read_body_json()

        def spawn(fn, *args):
            if STATE["busy"]:
                self._send_json({"ok": False, "error": "פעולה אחרת כבר רצה ברקע."}, 409)
                return
            t = threading.Thread(target=fn, args=args, daemon=True)
            t.start()
            self._send_json({"ok": True})

        if path == "/api/scan/local":
            spawn(do_local_scan)
        elif path == "/api/scan/speed":
            spawn(do_speed_test)
        elif path == "/api/scan/router":
            ip = str(body.get("ip") or (STATE["os_info"] or {}).get("gateway_ip") or "192.168.1.1").strip()
            user = str(body.get("username") or "admin").strip()
            pw = str(body.get("password") or "")
            spawn(do_router_scan, ip, user, pw)
        elif path == "/api/router/disconnect":
            CREDS["ip"] = CREDS["username"] = CREDS["password"] = ""
            with LOCK:
                STATE["router_connected"] = False
                STATE["router_diag"] = None
            add_log("החיבור לנתב נותק והסיסמה נוקתה מהזיכרון.")
            recompute()
            self._send_json({"ok": True})
        elif path == "/api/fixes/apply":
            spawn(do_apply_fixes, body)
        elif path == "/api/fixes/rollback":
            spawn(do_rollback)
        elif path == "/api/tools/refresh-wifi":
            def _ref():
                set_status("מרענן את כרטיס ה-Wi-Fi במחשב...", True, "wifi")
                os_i = STATE["os_info"] or {}
                refresh_wifi_adapter(os_i.get("interface", "en0"), os_i.get("ssid", ""))
                time.sleep(5)
                do_local_scan()
            spawn(_ref)
        elif path == "/api/tools/flush-dns":
            ok, err = flush_dns_cache()
            add_log("מטמון ה-DNS נוקה בהצלחה." if ok else f"ניקוי DNS נכשל: {err}")
            self._send_json({"ok": ok, "error": err})
        elif path == "/api/tools/ipv6-test":
            spawn(do_ipv6_ab_test)
        elif path == "/api/tools/open-router":
            url = (STATE["router_fp"] or {}).get("admin_url") or f"http://{(STATE['os_info'] or {}).get('gateway_ip', '192.168.1.1')}"
            webbrowser.open(url)
            add_log(f"נפתח ממשק הנתב בדפדפן: {url}")
            self._send_json({"ok": True, "url": url})
        else:
            self.send_error(404)


def run_server(ui_dir: str, port: int = 0):
    AppHandler.ui_dir = ui_dir
    server = ThreadingHTTPServer(("127.0.0.1", port), AppHandler)
    actual_port = server.server_address[1]
    add_log("המנוע הופעל (מאזין מקומית בלבד על 127.0.0.1). לא יבוצע שום שינוי ללא אישור.")
    print(f"NETPULSE_READY http://127.0.0.1:{actual_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ui_path = os.path.join(base_dir, "ui")
    req_port = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 0
    run_server(ui_path, req_port)
