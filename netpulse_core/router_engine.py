"""
Automatic Router Fingerprinting & Pluggable Driver Engine.
Automatically detects gateway brand, model, firmware family, and capabilities.
Supports full automated read/fix/rollback for Altice Labs FGW (GR140IG / HOTbox 5F / etc.),
and rich detection + tailored guidance for Bezeq Be, Partner, TP-Link, ASUS, Xiaomi, Netgear, UniFi, etc.
"""

import hashlib
import hmac
import http.cookiejar
import json
import re
import ssl
import urllib.error
import urllib.request
from datetime import datetime

from .vendors import lookup_mac_vendor


def _http_probe(url, timeout=4.0):
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 WiFiDoctor/2.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            return resp.status, dict(resp.headers), resp.read(32768).decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        try:
            body = e.read(32768).decode("utf-8", errors="replace")
        except Exception:
            body = ""
        return e.code, dict(e.headers), body
    except Exception as e:
        return 0, {}, str(e)


def detect_router(gateway_ip: str, gateway_mac: str = ""):
    vendor, _ = lookup_mac_vendor(gateway_mac)
    base = f"http://{gateway_ip}"
    fp = {
        "gateway_ip": gateway_ip,
        "gateway_mac": gateway_mac,
        "vendor": vendor,
        "brand": vendor if vendor not in ("לא ידוע", "לא מזוהה") else "נתב כללי",
        "model": "",
        "driver": "generic",
        "supports_auto_fix": False,
        "admin_url": base,
        "http_reachable": False,
        "http_server": "",
        "page_title": "",
        "login_hint": "פרטי ההתחברות (שם משתמש וסיסמה) מופיעים לרוב על המדבקה בגב או בתחתית הנתב.",
        "probe_error": None,
    }

    status, headers, body = _http_probe(base)
    if status == 0:
        # Try HTTPS if HTTP refused
        status, headers, body = _http_probe(f"https://{gateway_ip}")
        if status > 0:
            fp["admin_url"] = f"https://{gateway_ip}"

    if status == 0:
        fp["probe_error"] = body
        return fp

    fp["http_reachable"] = True
    fp["http_server"] = headers.get("Server") or headers.get("server") or ""
    low = (body + " " + fp["http_server"]).lower()

    m_title = re.search(r"<title[^>]*>(.*?)</title>", body, re.IGNORECASE | re.DOTALL)
    if m_title:
        title = re.sub(r"\s+", " ", m_title.group(1)).strip()
        if "{{" not in title:
            fp["page_title"] = title

    # 1. Altice Labs FiberGateway (HOTbox 5F GR140IG / MEO / SFR / Optimum)
    if "fgwicons.css" in low or "require.login.js" in low or "uxfwk" in low:
        fp["driver"] = "altice_fgw"
        fp["supports_auto_fix"] = True
        fp["brand"] = "Altice Labs FiberGateway"
        # Read public session loader to detect exact model & operator (HOT / MEO / SFR / etc.)
        st_l, _, loader_js = _http_probe(f"{base}/uxfwk.session.loader.js")
        if st_l == 200:
            m_mod = re.search(r"model:\s*'([^']+)'", loader_js)
            m_cli = re.search(r"env\('client',\s*'([^']+)'\)", loader_js)
            if m_mod:
                fp["model"] = m_mod.group(1)
            if m_cli:
                cli = m_cli.group(1)
                if cli.upper() == "HOT":
                    fp["brand"] = "HOTbox 5F (Altice Labs)"
                else:
                    fp["brand"] = f"{cli} FiberGateway (Altice Labs)"
        fp["login_hint"] = "שם משתמש ברירת מחדל: admin (אותיות קטנות), והסיסמה הייחודית מופיעה על המדבקה בתחתית/גב הנתב הראשי."
        return fp

    # 2. Other major router families (Israel + Global)
    signatures = [
        (["bezeq", "be router", "b-fiber", "bfiber"], "בזק (Be / B-Fiber)", "בנתבי בזק Be הניהול מתבצע לרוב דרך אפליקציית Be או כתובת 10.0.0.138 / 192.168.1.1."),
        (["partner", "technicolor", "tg789", "dga"], "Partner / Technicolor", "בדוק על המדבקה בתחתית הנתב (לרוב admin / admin או Access Key ייחודי)."),
        (["asus", "asuswrt", "rt-ax", "rt-ac", "zenwifi"], "ASUS (ASUSWRT)", "היכנס ל-router.asus.com או לכתובת הנתב עם הסיסמה שהוגדרה בהתקנה."),
        (["tp-link", "tplink", "archer", "deco"], "TP-Link / Deco", "בדגמי Archer נכנסים דרך tplinkwifi.net; בדגמי Deco הניהול מתבצע דרך אפליקציית Deco."),
        (["xiaomi", "miwifi", "mi router"], "Xiaomi / Mi WiFi", "היכנס דרך miwifi.com או אפליקציית Mi Home עם סיסמת הניהול."),
        (["netgear", "orbi", "nighthawk"], "Netgear / Orbi", "ברירת מחדל נפוצה: admin / password (או הסיסמה שהוגדרה באפליקציה)."),
        (["unifi", "ubiquiti", "ubnt"], "Ubiquiti UniFi", "הניהול מתבצע דרך UniFi Network Controller / Console."),
        (["mikrotik", "routeros", "webfig"], "MikroTik RouterOS", "התחבר דרך WebFig או WinBox (לרוב admin)."),
        (["huawei", "hg8", "ax3"], "Huawei", "בדוק את מדבקת הנתב (לרוב telecomadmin / admin או סיסמת המכשיר)."),
        (["zte", "f660", "f670", "f680", "zxhome"], "ZTE Fiber", "בדוק את מדבקת הנתב (לרוב user/user או admin עם הסיסמה שעל המדבקה)."),
        (["sagemcom", "f@st"], "Sagemcom", "שם משתמש לרוב admin והסיסמה מופיעה על מדבקת הנתב."),
        (["fritz", "avm"], "FRITZ!Box", "הסיסמה מופיעה בתחתית הנתב תחת FRITZ!Box Password."),
        (["linksys", "velop"], "Linksys", "התחבר עם סיסמת הנתב או דרך אפליקציית Linksys."),
        (["d-link", "dlink"], "D-Link", "בדוק על המדבקה (לרוב admin וסיסמה ייחודית או ריקה)."),
        (["zyxel"], "Zyxel", "לרוב admin עם הסיסמה שעל המדבקה (או 1234 בדגמים ישנים)."),
    ]
    for keys, brand_name, hint in signatures:
        if any(k in low for k in keys):
            fp["brand"] = brand_name
            fp["model"] = fp["page_title"] or vendor
            fp["login_hint"] = hint
            return fp

    if fp["page_title"]:
        fp["model"] = fp["page_title"]
    return fp


# ---------------------------------------------------------------------------
# Altice Labs FGW Driver (GR140IG / HOTbox 5F / Compatible Gateways)
# ---------------------------------------------------------------------------

class AlticeFGWDriver:
    def __init__(self, gateway_ip: str):
        self.base = f"http://{gateway_ip}"
        self.cj = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cj))
        self.xsrf = ""

    def _req(self, method, path, headers=None, json_body=None, timeout=12):
        url = f"{self.base}/{path.lstrip('/')}"
        hdrs = {
            "Referer": f"{self.base}/index.html",
            "Accept": "application/json, text/plain, */*",
        }
        if self.xsrf:
            hdrs["X-XSRF-TOKEN"] = self.xsrf
        if headers:
            hdrs.update(headers)
        data = None
        if json_body is not None:
            data = json.dumps(json_body).encode("utf-8")
            hdrs["Content-Type"] = "application/json;charset=UTF-8"
        req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
        with self.opener.open(req, timeout=timeout) as resp:
            return resp.status, dict(resp.headers), resp.read().decode("utf-8", errors="replace")

    def _get_json(self, path, timeout=12):
        try:
            st, _, txt = self._req("GET", path, timeout=timeout)
            if st != 200:
                return None
            clean = txt.lstrip("\ufeff").strip()
            if not clean:
                return None
            try:
                return json.loads(clean)
            except json.JSONDecodeError:
                clean = re.sub(r",\s*([}\]])", r"\1", clean)
                return json.loads(clean)
        except Exception:
            return None

    def login(self, username: str, password: str):
        try:
            self._req("GET", "", headers={"Referer": f"{self.base}/"})
        except urllib.error.HTTPError:
            pass
        except Exception as e:
            raise RuntimeError(f"לא ניתן להגיע לראוטר ({e}). ודא שיש הרשאת Local Network.")

        st, _, loader = self._req("GET", "uxfwk.session.loader.js", headers={"Referer": f"{self.base}/"})
        m = re.search(r"nonce:\s*'([^']+)'", loader)
        if not m:
            raise RuntimeError("לא נמצא nonce של התחברות בראוטר.")
        nonce = m.group(1)

        u_hash = hashlib.sha256(username.encode("utf-8")).hexdigest()
        p_hash = hashlib.sha256(password.encode("utf-8")).hexdigest()
        h_u = hmac.new(nonce.encode("utf-8"), u_hash.encode("utf-8"), hashlib.sha256).hexdigest()
        h_p = hmac.new(nonce.encode("utf-8"), p_hash.encode("utf-8"), hashlib.sha256).hexdigest()
        creds = hashlib.sha256((h_u + h_p).encode("utf-8")).hexdigest()

        try:
            st, hdrs, body = self._req(
                "GET",
                "index.html",
                headers={"Authorization": f"Digest {creds}", "Referer": f"{self.base}/"},
            )
        except urllib.error.HTTPError as e:
            rem = None
            lj = self._get_json("ss-json/fgw.login.json")
            if lj and lj.get("remAttempts"):
                rem = lj["remAttempts"]
            if rem is not None:
                raise PermissionError(f"שם המשתמש או הסיסמה שגויים (נותרו {rem} ניסיונות).")
            raise PermissionError(f"התחברות נכשלה (HTTP {e.code}).")

        if st != 200 or "loginForm" in body:
            raise PermissionError("שם המשתמש או הסיסמה שגויים.")

        for k, v in hdrs.items():
            if k.lower() == "x-xsrf-token":
                self.xsrf = v

    def fetch_diagnostics(self):
        diag = {
            "driver": "altice_fgw",
            "supports_auto_fix": True,
            "name": "",
            "model": "",
            "sw_version": "",
            "mac": "",
            "uptime": "",
            "ssid": "",
            "is_smart_mesh": True,
            "optical_status": "",
            "optical_rx_dbm": None,
            "optical_tx_dbm": None,
            "wan_ipv4": "",
            "wan_ipv6_prefix": "",
            "wan_rx_gb": 0.0,
            "wan_tx_gb": 0.0,
            "wan_errors": 0,
            "wan_drops": 0,
            "lan_ports": [],
            "host_counts": {"24": 0, "5": 0, "lan": 0},
            "active_ch_24": 0,
            "active_ch_5": 0,
            "radio_24": {"bandwidth": 1, "channel": 0, "transmitPower": 100},
            "radio_5": {"bandwidth": 7, "channel": 0, "transmitPower": 100},
            "dhcp": {
                "enabled": True,
                "gateway": "192.168.1.1",
                "mask": "255.255.255.0",
                "ipStart": "192.168.1.2",
                "ipEnd": "192.168.1.253",
                "primaryDNS": "",
                "secondaryDNS": "",
                "leaseTime": 3600,
                "bridge": "brlan0",
            },
            "wifi5_drops": 0,
            "wifi24_drops": 0,
            "noise_5": [],
            "noise_24": [],
            "wifi_clients": [],
            "eth_devices": [],
            "mesh_units_count": 0,
        }

        r = self._get_json("ss-json/fgw.router.json") or {}
        di = r.get("deviceInfo") or {}
        diag["name"] = di.get("name", "")
        diag["model"] = di.get("model", "")
        diag["sw_version"] = di.get("swVersion", "")
        diag["mac"] = di.get("mac", "")
        diag["uptime"] = di.get("uptime", "")
        opt = str(r.get("opticalInterface", "")).split("|")
        if len(opt) >= 3:
            diag["optical_status"] = opt[0]
            try:
                diag["optical_rx_dbm"] = float(opt[1].replace("dBm", "").strip())
                diag["optical_tx_dbm"] = float(opt[2].replace("dBm", "").strip())
            except ValueError:
                pass

        h = self._get_json("ss-json/fgw.home.json") or {}
        tds = re.findall(r"<td>([^<]*)</td>", str(h.get("internet", "")))
        if len(tds) >= 18:
            diag["wan_ipv4"] = tds[12]
            diag["wan_ipv6_prefix"] = tds[17]

        pstatus = str((h.get("lan") or {}).get("portStatus", "")).split("|")
        for idx in range(4):
            b = idx * 3
            if b + 2 < len(pstatus):
                diag["lan_ports"].append({
                    "port": idx + 1,
                    "intf": f"eth{idx}",
                    "up": pstatus[b] == "1",
                    "speed_mbps": int(pstatus[b + 1]) if pstatus[b + 1].isdigit() else 0,
                    "duplex": pstatus[b + 2],
                    "rx_gb": 0.0,
                    "tx_gb": 0.0,
                    "rx_drops": 0,
                    "tx_drops": 0,
                })

        hc = str((h.get("devices") or {}).get("hostCount", "")).split()
        if len(hc) == 3 and all(x.isdigit() for x in hc):
            diag["host_counts"] = {"24": int(hc[0]), "5": int(hc[1]), "lan": int(hc[2])}

        ws = self._get_json("ss-json/fgw.wan/fgw.wanstatistics.json") or {}
        wstats = ws.get("statistics") or []
        if wstats:
            w0 = wstats[0]
            diag["wan_rx_gb"] = round(float(w0.get("rx_b", 0)) / 1e9, 2)
            diag["wan_tx_gb"] = round(float(w0.get("tx_b", 0)) / 1e9, 2)
            diag["wan_errors"] = int(w0.get("rx_e", 0)) + int(w0.get("tx_e", 0))
            diag["wan_drops"] = int(w0.get("rx_d", 0)) + int(w0.get("tx_d", 0))

        ls = self._get_json("ss-json/fgw.lan/fgw.lanstatistics.json") or {}
        for item in ls.get("stats") or []:
            for p in diag["lan_ports"]:
                if p["intf"] == item.get("intf"):
                    p["rx_gb"] = round(float(item.get("rx_b", 0)) / 1e9, 2)
                    p["tx_gb"] = round(float(item.get("tx_b", 0)) / 1e9, 2)
                    p["rx_drops"] = int(item.get("rx_d", 0))
                    p["tx_drops"] = int(item.get("tx_d", 0))

        lan = self._get_json("ss-json/fgw.lan/fgw.lan.json") or {}
        d = (lan.get("dhcpServer") or {}).get("dhcpServer") or {}
        if d:
            dns_parts = [x for x in str(d.get("dns", "")).split(",") if x and x != "255.255.255.255"]
            diag["dhcp"] = {
                "enabled": str(d.get("dhcpEnable", "1")) == "1",
                "gateway": d.get("defaultGateway") or "192.168.1.1",
                "mask": d.get("mask") or "255.255.255.0",
                "ipStart": d.get("ipStart") or "192.168.1.2",
                "ipEnd": d.get("ipEnd") or "192.168.1.253",
                "primaryDNS": dns_parts[0] if len(dns_parts) >= 1 else "",
                "secondaryDNS": dns_parts[1] if len(dns_parts) >= 2 else "",
                "leaseTime": int(d.get("leaseTime") or 3600),
                "bridge": d.get("bridge") or "brlan0",
            }

        wm = self._get_json("fwmngt.cmd?request=wifi-mode") or {}
        diag["is_smart_mesh"] = bool(wm.get("smwSupport")) and bool(wm.get("single"))

        wst = self._get_json("fwmngt.cmd?request=wifi-status") or {}
        diag["active_ch_24"] = int((wst.get("2_4ghz") or {}).get("channel", 0))
        diag["active_ch_5"] = int((wst.get("5ghz") or {}).get("channel", 0))

        wrad = self._get_json("fwmngt.cmd?request=wifi-radio") or {}
        if "2_4ghz" in wrad:
            diag["radio_24"] = wrad["2_4ghz"]
        if "5ghz" in wrad:
            diag["radio_5"] = wrad["5ghz"]

        s24 = self._get_json("locallmngt.cmd?request=/2_4ghz/globalsettings")
        s5 = self._get_json("locallmngt.cmd?request=/5ghz/globalsettings")
        if s24:
            diag["radio_24"] = s24
        if s5:
            diag["radio_5"] = s5

        wset = self._get_json("fwmngt.cmd?request=wifi-settings") or {}
        diag["ssid"] = ((wset.get("5ghz") or {}).get("privateNetwork") or {}).get("ssid", "")

        wstats_j = self._get_json("ss-json/fgw.wifi/fgw.wifistatistics.json", timeout=15) or {}
        for s in wstats_j.get("stats") or []:
            intf = str(s.get("intf", ""))
            if "2.4" in intf or intf.startswith("wl0"):
                diag["wifi24_drops"] = int(s.get("tx_d", 0)) + int(s.get("rx_d", 0))
            elif "5GHz" in intf or intf.startswith("wl1"):
                diag["wifi5_drops"] = int(s.get("tx_d", 0)) + int(s.get("rx_d", 0))

        n5 = self._get_json("ss-json/fgw.wifi/fgw.channelNoise5.json", timeout=15) or {}
        for item in n5.get("data") or []:
            ch = int(item.get("channel", 0))
            if ch > 0:
                diag["noise_5"].append({
                    "channel": ch,
                    "noise": int(item.get("noise", -94)),
                    "ocup": int(item.get("ocup", 0)),
                    "intf": int(item.get("intf", 0)),
                    "is_dfs": 52 <= ch <= 144,
                })

        n24 = self._get_json("ss-json/fgw.wifi/fgw.channelNoise24.json", timeout=15) or {}
        for item in n24.get("data") or []:
            ch = int(item.get("channel", 0))
            if ch > 0:
                diag["noise_24"].append({
                    "channel": ch,
                    "noise": int(item.get("noise", -95)),
                    "ocup": int(item.get("ocup", 0)),
                    "intf": int(item.get("intf", 0)),
                })

        det = self._get_json("ss-json/fgw.devicesDetailed.json") or {}
        for band_key, band_lbl in (("data5", "5GHz"), ("data2_4", "2.4GHz")):
            for c in det.get(band_key) or []:
                lost = int(c.get("tx_pkts_lost", 0))
                tx = int(c.get("total_tx_pkts", 0))
                mac = str(c.get("mac", "")).upper()
                vendor, kind = lookup_mac_vendor(mac)
                diag["wifi_clients"].append({
                    "mac": mac,
                    "vendor": vendor,
                    "is_mesh": kind == "mesh" or mac.startswith("C8:70:23:"),
                    "band": band_lbl,
                    "channel": str(c.get("channel", "")),
                    "rssi": int(c.get("rssi", 0)),
                    "noise": int(c.get("noise", 0)),
                    "cnr": int(c.get("cnr", 0)),
                    "mcs": int(c.get("mcs", 0)),
                    "phy_mbps": int(c.get("phy_rate", 0)) // 1000,
                    "last_mbps": int(c.get("tx_rate_last_pkt", 0)) // 1000,
                    "lost": lost,
                    "tx": tx,
                    "loss_pct": round((lost / tx * 100.0) if tx > 0 else 0.0, 1),
                })

        eth = self._get_json("ss-json/fgw.common/fgw.common.devicesEth.json") or {}
        for d_item in eth.get("devices") or []:
            mac = str(d_item.get("mac", "")).upper()
            name = str(d_item.get("name", ""))
            vendor, kind = lookup_mac_vendor(mac)
            is_mesh = kind == "mesh" or "D2260" in name.upper() or mac.startswith("C8:70:23:")
            diag["eth_devices"].append({
                "name": name or vendor,
                "mac": mac,
                "ipv4": str(d_item.get("ipv4", "")),
                "intf": str(d_item.get("intf", "")),
                "vendor": vendor,
                "is_mesh": is_mesh,
            })
        diag["mesh_units_count"] = sum(1 for x in diag["eth_devices"] if x["is_mesh"])
        return diag

    def make_snapshot(self, diag):
        return {
            "timestamp": datetime.now().strftime("%H:%M:%S"),
            "is_smart_mesh": diag["is_smart_mesh"],
            "radio_24": dict(diag["radio_24"]),
            "radio_5": dict(diag["radio_5"]),
            "dhcp": dict(diag["dhcp"]),
        }

    def apply_dhcp(self, dhcp):
        if dhcp.get("primaryDNS"):
            manual = "1"
            dns = f"{dhcp['primaryDNS']},{dhcp['secondaryDNS']}" if dhcp.get("secondaryDNS") else dhcp["primaryDNS"]
        else:
            manual = "0"
            dns = "0.0.0.0"
        en = "1" if dhcp.get("enabled", True) else "0"
        q = (
            f"lancfg2.cgi?ethIpAddress={dhcp['gateway']}&LANdefaultGW={dhcp['gateway']}"
            f"&ethSubnetMask={dhcp['mask']}&enblDhcpSrv={en}"
            f"&dhcpEthStart={dhcp['ipStart']}&dhcpEthEnd={dhcp['ipEnd']}"
            f"&LANdnsPrimary={dns}&ManualDNS={manual}"
            f"&dhcpLeasedTime={dhcp['leaseTime']}&brName={dhcp['bridge']}"
        )
        st, _, _ = self._req("GET", q, timeout=15)
        if st != 200:
            raise RuntimeError(f"שגיאה בעדכון DHCP (HTTP {st})")

    def apply_wifi_channels(self, is_smart_mesh, radio_24, radio_5):
        payload = {}
        if is_smart_mesh:
            payload["version"] = "1.0"
        if radio_24:
            payload["2_4ghz"] = {
                "bandwidth": int(radio_24["bandwidth"]),
                "channel": int(radio_24["channel"]),
                "transmitPower": int(radio_24.get("transmitPower", 100)),
            }
        if radio_5:
            payload["5ghz"] = {
                "bandwidth": int(radio_5["bandwidth"]),
                "channel": int(radio_5["channel"]),
                "transmitPower": int(radio_5.get("transmitPower", 100)),
            }
        ep = "locallmngt.cmd?request=/generic-wifi" if is_smart_mesh else "fwmngt.cmd?request=wifi-settings"
        try:
            self._req("PUT", ep, json_body=payload, timeout=22)
        except Exception:
            # Expected timeout/drop while Wi-Fi changes channels mid-request
            pass
