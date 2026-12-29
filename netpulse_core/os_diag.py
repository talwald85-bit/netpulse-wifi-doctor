"""
Cross-platform OS Network & Wi-Fi Diagnostics (macOS + Windows + Linux fallback).
Pure Python standard library — zero external dependencies.
"""

import json
import platform
import re
import socket
import ssl
import subprocess
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from .vendors import infer_isp_from_dns, lookup_mac_vendor

IS_MAC = platform.system() == "Darwin"
IS_WIN = platform.system() == "Windows"


def run_cmd(cmd, timeout=20):
    try:
        creationflags = 0x08000000 if IS_WIN else 0  # CREATE_NO_WINDOW on Windows
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
        )
        return proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired:
        return -2, "", "Timeout"
    except Exception as e:
        return -1, "", str(e)


def _first(pattern, text, flags=0):
    m = re.search(pattern, text, flags)
    return m.group(1).strip() if m else None


# ---------------------------------------------------------------------------
# System / Wi-Fi / LAN Info (macOS + Windows)
# ---------------------------------------------------------------------------

def collect_os_network_info():
    if IS_MAC:
        return _collect_macos()
    elif IS_WIN:
        return _collect_windows()
    return _collect_generic()


def _collect_macos():
    info = {
        "os": "macOS",
        "os_version": platform.mac_ver()[0] or platform.release(),
        "interface": "en0",
        "gateway_ip": "192.168.1.1",
        "gateway_mac": "",
        "local_ipv4": "",
        "has_global_ipv6": False,
        "global_ipv6": "",
        "dns_servers": [],
        "dns_query_ms": None,
        "dns_server_used": "",
        "ssid": "",
        "bssid": "",
        "phy_mode": "",
        "channel": 0,
        "band": "",
        "width_mhz": 0,
        "is_dfs": False,
        "rssi": 0,
        "noise": 0,
        "snr": 0,
        "tx_rate_mbps": 0,
        "mcs_index": None,
        "security": "",
        "country_code": "",
        "in_errors": 0,
        "out_errors": 0,
        "other_networks": [],
        "arp_devices": [],
    }

    with ThreadPoolExecutor(max_workers=6) as ex:
        f_route = ex.submit(run_cmd, ["/sbin/route", "-n", "get", "default"], 8)
        f_if = ex.submit(run_cmd, ["/sbin/ifconfig", "en0"], 8)
        f_dns = ex.submit(run_cmd, ["/usr/sbin/scutil", "--dns"], 8)
        f_dig = ex.submit(run_cmd, ["/usr/bin/dig", "google.com"], 8)
        f_sp = ex.submit(run_cmd, ["/usr/sbin/system_profiler", "SPAirPortDataType"], 15)
        f_arp = ex.submit(run_cmd, ["/usr/sbin/arp", "-a"], 8)
        f_net = ex.submit(run_cmd, ["/usr/sbin/netstat", "-ib", "-I", "en0"], 8)

        _, route_out, _ = f_route.result()
        gw = _first(r"gateway:\s*([0-9.]+)", route_out)
        iface = _first(r"interface:\s*(\S+)", route_out)
        if gw:
            info["gateway_ip"] = gw
        if iface:
            info["interface"] = iface

        _, if_out, _ = f_if.result()
        ip4 = _first(r"\binet\s+([0-9.]+)\s+netmask", if_out)
        if ip4:
            info["local_ipv4"] = ip4
        for addr in re.findall(r"inet6\s+([0-9a-fA-F:]+)", if_out):
            if not addr.lower().startswith("fe80:") and addr != "::1":
                info["has_global_ipv6"] = True
                info["global_ipv6"] = addr
                break

        _, dns_out, _ = f_dns.result()
        res1 = dns_out.split("resolver #2")[0]
        info["dns_servers"] = re.findall(r"nameserver\[\d+\]\s*:\s*(\S+)", res1)

        _, dig_out, _ = f_dig.result()
        q = _first(r"Query time:\s*(\d+)\s*msec", dig_out)
        srv = _first(r"SERVER:\s*([^\s#]+)", dig_out)
        if q:
            info["dns_query_ms"] = int(q)
        if srv:
            info["dns_server_used"] = srv

        _, net_out, _ = f_net.result()
        for line in net_out.splitlines():
            if "<Link#" in line:
                cols = line.split()
                if len(cols) >= 9:
                    info["in_errors"] = int(cols[5]) if cols[5].isdigit() else 0
                    info["out_errors"] = int(cols[8]) if cols[8].isdigit() else 0

        _, arp_out, _ = f_arp.result()
        _parse_arp_table(arp_out, info)

        _, sp_out, _ = f_sp.result()
        _parse_macos_airport(sp_out, info)

    return info


def _parse_macos_airport(sp_out, info):
    section = ""
    other = None

    def flush():
        nonlocal other
        if other and other["channel"] > 0:
            info["other_networks"].append(other)
        other = None

    for raw in sp_out.splitlines():
        line = raw.strip()
        if line.startswith("Current Network Information:"):
            section = "current"
            continue
        if line.startswith("Other Local Wi-Fi Networks:"):
            section = "other"
            continue
        if line.startswith("awdl0:"):
            flush()
            break

        if section == "current":
            if line.endswith(":") and not any(
                line.startswith(k)
                for k in ("PHY Mode", "Channel", "Country", "Network Type", "Security", "Signal", "Transmit", "MCS")
            ):
                cand = line[:-1].strip()
                if cand and cand != "<redacted>":
                    info["ssid"] = cand
            elif line.startswith("PHY Mode:"):
                info["phy_mode"] = line.split(":", 1)[1].strip()
            elif line.startswith("Country Code:"):
                info["country_code"] = line.split(":", 1)[1].strip()
            elif line.startswith("Security:"):
                info["security"] = line.split(":", 1)[1].strip()
            elif line.startswith("Channel:"):
                ch, band, w = _parse_ch(line)
                info["channel"], info["band"], info["width_mhz"] = ch, band, w
                info["is_dfs"] = 52 <= ch <= 144
            elif line.startswith("Signal / Noise:"):
                nums = re.findall(r"(-?\d+)\s*dBm", line)
                if len(nums) >= 2:
                    info["rssi"], info["noise"] = int(nums[0]), int(nums[1])
                    info["snr"] = info["rssi"] - info["noise"]
            elif line.startswith("Transmit Rate:"):
                v = _first(r"Transmit Rate:\s*([0-9.]+)", line)
                if v:
                    info["tx_rate_mbps"] = int(float(v))
            elif line.startswith("MCS Index:"):
                v = _first(r"MCS Index:\s*(\d+)", line)
                if v:
                    info["mcs_index"] = int(v)
        elif section == "other":
            if line.endswith(":") and not any(
                line.startswith(k)
                for k in ("PHY Mode", "Channel", "Network Type", "Security", "Signal")
            ):
                flush()
                name = line[:-1].strip()
                other = {
                    "ssid": "" if name == "<redacted>" else name,
                    "channel": 0,
                    "band": "",
                    "width_mhz": 20,
                    "rssi": 0,
                    "noise": 0,
                    "phy_mode": "",
                }
            elif other is not None:
                if line.startswith("PHY Mode:"):
                    other["phy_mode"] = line.split(":", 1)[1].strip()
                elif line.startswith("Channel:"):
                    ch, band, w = _parse_ch(line)
                    other["channel"], other["band"], other["width_mhz"] = ch, band, w
                elif line.startswith("Signal / Noise:"):
                    nums = re.findall(r"(-?\d+)\s*dBm", line)
                    if len(nums) >= 2:
                        other["rssi"], other["noise"] = int(nums[0]), int(nums[1])
    flush()


def _parse_ch(line):
    ch = int(_first(r"Channel:\s*(\d+)", line) or 0)
    band = "5GHz" if ("5GHz" in line or ch > 14) else "2.4GHz"
    w = int(_first(r"(\d+)MHz", line) or 20)
    return ch, band, w


def _collect_windows():
    info = {
        "os": "Windows",
        "os_version": platform.version(),
        "interface": "Wi-Fi",
        "gateway_ip": "192.168.1.1",
        "gateway_mac": "",
        "local_ipv4": "",
        "has_global_ipv6": False,
        "global_ipv6": "",
        "dns_servers": [],
        "dns_query_ms": None,
        "dns_server_used": "",
        "ssid": "",
        "bssid": "",
        "phy_mode": "",
        "channel": 0,
        "band": "",
        "width_mhz": 0,
        "is_dfs": False,
        "rssi": 0,
        "noise": -92,
        "snr": 0,
        "tx_rate_mbps": 0,
        "mcs_index": None,
        "security": "",
        "country_code": "",
        "in_errors": 0,
        "out_errors": 0,
        "other_networks": [],
        "arp_devices": [],
    }

    with ThreadPoolExecutor(max_workers=5) as ex:
        f_wlan = ex.submit(run_cmd, ["netsh", "wlan", "show", "interfaces"], 10)
        f_nets = ex.submit(run_cmd, ["netsh", "wlan", "show", "networks", "mode=bssid"], 12)
        f_ip = ex.submit(run_cmd, ["ipconfig", "/all"], 10)
        f_arp = ex.submit(run_cmd, ["arp", "-a"], 8)
        f_dns = ex.submit(_measure_dns_socket, "google.com")

        _, wlan_out, _ = f_wlan.result()
        _parse_windows_wlan(wlan_out, info)

        _, nets_out, _ = f_nets.result()
        _parse_windows_neighbors(nets_out, info)

        _, ip_out, _ = f_ip.result()
        _parse_windows_ipconfig(ip_out, info)

        _, arp_out, _ = f_arp.result()
        _parse_arp_table(arp_out, info)

        dns_ms = f_dns.result()
        info["dns_query_ms"] = dns_ms
        if info["dns_servers"]:
            info["dns_server_used"] = info["dns_servers"][0]

    return info


def _parse_windows_wlan(out, info):
    for line in out.splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        kl = k.strip().lower()
        val = v.strip()
        if kl in ("name", "שם"):
            info["interface"] = val
        elif kl == "ssid":
            info["ssid"] = val
        elif kl == "bssid":
            info["bssid"] = val.upper()
        elif kl in ("radio type", "סוג רדיו"):
            info["phy_mode"] = val
        elif kl in ("authentication", "אימות"):
            info["security"] = val
        elif kl in ("channel", "ערוץ"):
            ch = int(_first(r"(\d+)", val) or 0)
            info["channel"] = ch
            info["band"] = "5GHz" if ch > 14 else "2.4GHz"
            info["is_dfs"] = 52 <= ch <= 144
            info["width_mhz"] = 80 if ch > 14 else 20
        elif "transmit rate" in kl or "קצב שידור" in kl:
            r = _first(r"([0-9.]+)", val)
            if r:
                info["tx_rate_mbps"] = int(float(r))
        elif kl in ("signal", "אות"):
            pct = int(_first(r"(\d+)", val) or 0)
            if pct > 0:
                # Windows reports signal % (0..100); approximate dBm = (pct/2) - 100
                info["rssi"] = int(pct / 2) - 100
                info["snr"] = info["rssi"] - info["noise"]


def _parse_windows_neighbors(out, info):
    cur_ssid = ""
    cur_entry = None

    def flush():
        nonlocal cur_entry
        if cur_entry and cur_entry["channel"] > 0:
            info["other_networks"].append(cur_entry)
        cur_entry = None

    for line in out.splitlines():
        s = line.strip()
        if re.match(r"^SSID\s+\d+\s*:", s):
            flush()
            cur_ssid = s.split(":", 1)[1].strip()
        elif re.match(r"^BSSID\s+\d+\s*:", s):
            flush()
            cur_entry = {
                "ssid": cur_ssid,
                "channel": 0,
                "band": "",
                "width_mhz": 20,
                "rssi": -70,
                "noise": -92,
                "phy_mode": "",
            }
        elif cur_entry is not None and ":" in s:
            k, v = s.split(":", 1)
            kl = k.strip().lower()
            val = v.strip()
            if kl in ("signal", "אות"):
                pct = int(_first(r"(\d+)", val) or 0)
                cur_entry["rssi"] = int(pct / 2) - 100
            elif kl in ("radio type", "סוג רדיו"):
                cur_entry["phy_mode"] = val
            elif kl in ("channel", "ערוץ"):
                ch = int(_first(r"(\d+)", val) or 0)
                cur_entry["channel"] = ch
                cur_entry["band"] = "5GHz" if ch > 14 else "2.4GHz"
                cur_entry["width_mhz"] = 80 if ch > 14 else 20
    flush()


def _parse_windows_ipconfig(out, info):
    # Extract IPv4, Default Gateway, IPv6, DNS Servers
    gws = re.findall(r"(?:Default Gateway|שער ברירת מחדל)[^\n:]*:\s*([0-9.]+)", out)
    for g in gws:
        if g and g != "0.0.0.0":
            info["gateway_ip"] = g
            break

    ip4s = re.findall(r"(?:IPv4 Address|כתובת IPv4)[^\n:]*:\s*([0-9.]+)", out)
    for ip in ip4s:
        if ip and not ip.startswith("169.254."):
            info["local_ipv4"] = ip
            break

    ip6s = re.findall(r"(?:IPv6 Address|כתובת IPv6)[^\n:]*:\s*([0-9a-fA-F:]+)", out)
    for a in ip6s:
        if not a.lower().startswith("fe80:") and a != "::1":
            info["has_global_ipv6"] = True
            info["global_ipv6"] = a
            break

    dns_block = re.findall(r"(?:DNS Servers|שרתי DNS)[^\n:]*:\s*([0-9a-fA-F.:]+)", out)
    info["dns_servers"] = list(dict.fromkeys(dns_block))


def _collect_generic():
    return {
        "os": platform.system(),
        "os_version": platform.release(),
        "interface": "wlan0",
        "gateway_ip": "192.168.1.1",
        "gateway_mac": "",
        "local_ipv4": "",
        "has_global_ipv6": False,
        "global_ipv6": "",
        "dns_servers": [],
        "dns_query_ms": _measure_dns_socket("google.com"),
        "dns_server_used": "",
        "ssid": "",
        "bssid": "",
        "phy_mode": "",
        "channel": 0,
        "band": "",
        "width_mhz": 0,
        "is_dfs": False,
        "rssi": 0,
        "noise": 0,
        "snr": 0,
        "tx_rate_mbps": 0,
        "mcs_index": None,
        "security": "",
        "country_code": "",
        "in_errors": 0,
        "out_errors": 0,
        "other_networks": [],
        "arp_devices": [],
    }


def _parse_arp_table(arp_out, info):
    gw = info.get("gateway_ip", "")
    seen = set()
    # macOS format: ? (192.168.1.1) at d8:78:7f:59:cb:7f on en0 ...
    # Windows format: 192.168.1.1   d8-78-7f-59-cb-7f   dynamic
    for line in arp_out.splitlines():
        m_mac = re.search(r"\((\d+\.\d+\.\d+\.\d+)\)\s+at\s+([0-9a-fA-F:]+)", line)
        m_win = re.search(r"(\d+\.\d+\.\d+\.\d+)\s+([0-9a-fA-F]{2}(?:-[0-9a-fA-F]{2}){5})", line)
        ip, mac = None, None
        if m_mac:
            ip, mac = m_mac.group(1), m_mac.group(2)
        elif m_win:
            ip, mac = m_win.group(1), m_win.group(2).replace("-", ":")
        if not ip or not mac or mac.lower() in ("ff:ff:ff:ff:ff:ff", "(incomplete)"):
            continue
        if ip.startswith("224.") or ip.startswith("239.") or ip.endswith(".255"):
            continue
        # Normalize MAC bytes
        mac_norm = ":".join(p.zfill(2).upper() for p in mac.split(":"))
        if ip == gw:
            info["gateway_mac"] = mac_norm
        if ip in seen:
            continue
        seen.add(ip)
        vendor, kind = lookup_mac_vendor(mac_norm)
        info["arp_devices"].append({
            "ip": ip,
            "mac": mac_norm,
            "vendor": vendor,
            "kind": kind,
            "is_gateway": ip == gw,
        })


def _measure_dns_socket(host):
    t0 = time.perf_counter()
    try:
        socket.getaddrinfo(host, 443)
        return int((time.perf_counter() - t0) * 1000)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Cross-Platform Ping & Ping6
# ---------------------------------------------------------------------------

def run_ping(target, label, count=15, ipv6=False):
    if IS_WIN:
        cmd = ["ping", "-6" if ipv6 else "-4", "-n", str(count), "-w", "1500", target]
    else:
        bin_path = "/sbin/ping6" if ipv6 else "/sbin/ping"
        cmd = [bin_path, "-c", str(count), "-i", "0.2", target]

    code, out, err = run_cmd(cmd, timeout=max(12, count * 0.6 + 8))
    combined = out + "\n" + err

    # Parse individual RTT samples (works across macOS, English Windows, AND Hebrew Windows!)
    samples = [float(x) for x in re.findall(r"(?:time|זמן)[=<]\s*([0-9.]+)\s*ms", combined, re.IGNORECASE)]
    # Fallback for "<1ms" on Windows
    if not samples and re.search(r"(?:time|זמן)<1ms", combined, re.IGNORECASE):
        samples = [0.5] * len(re.findall(r"(?:time|זמן)<1ms", combined, re.IGNORECASE))

    if samples:
        mn = min(samples)
        mx = max(samples)
        avg = sum(samples) / len(samples)
        var = sum((x - avg) ** 2 for x in samples) / len(samples)
        jitter = var ** 0.5
        loss = max(0.0, (count - len(samples)) / count * 100.0)
        return {
            "target": target,
            "label": label,
            "sent": count,
            "received": len(samples),
            "loss_pct": round(loss, 1),
            "min_ms": round(mn, 2),
            "avg_ms": round(avg, 2),
            "max_ms": round(mx, 2),
            "jitter_ms": round(jitter, 2),
            "samples": [round(x, 1) for x in samples],
            "reachable": True,
            "error": None,
        }

    err_msg = (
        "אין הרשאת Local Network ב-macOS (הגדרות מערכת → פרטיות ואבטחה → רשת מקומית)"
        if "No route to host" in combined
        else f"אין תגובה מ-{target}"
    )
    return {
        "target": target,
        "label": label,
        "sent": count,
        "received": 0,
        "loss_pct": 100.0,
        "min_ms": 0,
        "avg_ms": 0,
        "max_ms": 0,
        "jitter_ms": 0,
        "samples": [],
        "reachable": False,
        "error": err_msg,
    }


# ---------------------------------------------------------------------------
# Cross-Platform DNS Server Benchmark
# ---------------------------------------------------------------------------

def benchmark_dns_servers(current_dns=None):
    """Compare ISP DNS vs Cloudflare (1.1.1.1) vs Google (8.8.8.8) using UDP DNS query."""
    targets = []
    if current_dns:
        targets.append(("DNS נוכחי (ספק)", current_dns[0]))
    targets.append(("Cloudflare", "1.1.1.1"))
    targets.append(("Google", "8.8.8.8"))
    targets.append(("Quad9", "9.9.9.9"))

    results = []
    # Minimal DNS A-record query for example.com
    txid = b"\xab\xcd"
    header = txid + b"\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00"
    qname = b"\x06google\x03com\x00"
    qtype = b"\x00\x01\x00\x01"
    packet = header + qname + qtype

    for label, ip in targets:
        if not ip:
            continue
        times = []
        family = socket.AF_INET6 if ":" in ip else socket.AF_INET
        for _ in range(3):
            s = socket.socket(family, socket.SOCK_DGRAM)
            s.settimeout(2.0)
            t0 = time.perf_counter()
            try:
                s.sendto(packet, (ip, 53))
                s.recvfrom(512)
                times.append((time.perf_counter() - t0) * 1000.0)
            except Exception:
                pass
            finally:
                s.close()
        avg_ms = round(sum(times) / len(times), 1) if times else None
        results.append({"label": label, "ip": ip, "avg_ms": avg_ms})
    return results


# ---------------------------------------------------------------------------
# Cross-Platform Automatic ISP & Public IP Detection
# ---------------------------------------------------------------------------

def detect_isp_info(dns_servers=None, ipv6_addr="", router_wan_ip=""):
    isp_name, country = infer_isp_from_dns(dns_servers, ipv6_addr)
    info = {
        "isp": isp_name or "לא זוהה עדיין",
        "org": "",
        "asn": "",
        "public_ip": "",
        "city": "",
        "country": country or "",
        "is_cgnat": bool(router_wan_ip and router_wan_ip.startswith("100.")),
        "detection_source": "DNS/IPv6 מקומי" if isp_name else "מקומי",
    }

    ctx = ssl.create_default_context()
    endpoints = [
        ("https://ipwho.is/", "ipwho"),
        ("https://ipapi.co/json/", "ipapi"),
    ]
    for url, kind in endpoints:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "WiFiDoctor/2.0"})
            with urllib.request.urlopen(req, timeout=5, context=ctx) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            if kind == "ipwho" and data.get("success", True):
                conn = data.get("connection") or {}
                info["public_ip"] = data.get("ip", "")
                info["isp"] = conn.get("isp") or conn.get("org") or info["isp"]
                info["org"] = conn.get("org", "")
                asn = conn.get("asn")
                info["asn"] = f"AS{asn}" if asn else ""
                info["city"] = data.get("city", "")
                info["country"] = data.get("country", info["country"])
                info["detection_source"] = "זיהוי אוטומטי (ASN + IP ציבורי)"
                break
            elif kind == "ipapi" and data.get("ip"):
                info["public_ip"] = data.get("ip", "")
                info["isp"] = data.get("org") or info["isp"]
                info["org"] = data.get("org", "")
                info["asn"] = data.get("asn", "")
                info["city"] = data.get("city", "")
                info["country"] = data.get("country_name", info["country"])
                info["detection_source"] = "זיהוי אוטומטי (ASN + IP ציבורי)"
                break
        except Exception:
            continue

    if router_wan_ip and info["public_ip"] and router_wan_ip != info["public_ip"]:
        if router_wan_ip.startswith(("100.", "10.", "172.", "192.168.")):
            info["is_cgnat"] = True
    return info


# ---------------------------------------------------------------------------
# Cross-Platform Speed & Bufferbloat Test (macOS networkQuality + Windows/Universal)
# ---------------------------------------------------------------------------

def run_speed_and_bufferbloat():
    if IS_MAC:
        res = _run_macos_network_quality()
        if not res.get("error"):
            return res
    return _run_universal_speed_test()


def _run_macos_network_quality():
    code, out, err = run_cmd(["/usr/bin/networkQuality", "-v"], timeout=75)
    down = float(_first(r"Downlink capacity:\s*([0-9.]+)\s*Mbps", out) or 0)
    up = float(_first(r"Uplink capacity:\s*([0-9.]+)\s*Mbps", out) or 0)

    idle_rpm = int(
        _first(r"Idle Latency:[^\n]*\n\s*(\d+)\s*RPM", out)
        or _first(r"Idle Latency:\s*[0-9.]+\s*milliseconds\s*\|\s*(\d+)\s*RPM", out)
        or 0
    )
    idle_ms = float(
        _first(r"Idle Latency:\s*([0-9.]+)\s*milliseconds", out)
        or _first(r"Idle Latency:[^\n]*\n\s*\d+\s*RPM\s*\(([0-9.]+)\s*milliseconds\)", out)
        or 0
    )
    rating = _first(r"Responsiveness:\s*(Low|Medium|High)", out) or "Unknown"
    resp_rpm = int(
        _first(r"Responsiveness:[^\n]*\|\s*(\d+)\s*RPM", out)
        or _first(r"Responsiveness:\s*(?:Low|Medium|High)[^\n]*\n\s*(\d+)\s*RPM", out)
        or 0
    )
    resp_ms = float(
        _first(r"Responsiveness:\s*(?:Low|Medium|High)\s*\(([0-9.]+)\s*milliseconds", out)
        or _first(r"Responsiveness:[^\n]*\n\s*\d+\s*RPM\s*\(([0-9.]+)\s*milliseconds\)", out)
        or 0
    )
    endpoint = _first(r"Test Endpoint:\s*(\S+)", out) or "Apple Edge"
    if down == 0 and up == 0:
        return {"error": err or "בדיקת networkQuality נכשלה"}
    return {
        "engine": "Apple networkQuality",
        "downlink_mbps": round(down, 1),
        "uplink_mbps": round(up, 1),
        "idle_ms": round(idle_ms, 1),
        "idle_rpm": idle_rpm,
        "resp_ms": round(resp_ms, 1),
        "resp_rpm": resp_rpm,
        "rating": rating,
        "endpoint": endpoint,
        "error": None,
    }


def _run_universal_speed_test():
    """Cross-platform download, upload, and loaded-latency (Bufferbloat) test using Cloudflare Speed endpoints."""
    ctx = ssl.create_default_context()
    idle_ping = run_ping("1.1.1.1", "Idle", count=8, ipv6=False)
    idle_ms = idle_ping["avg_ms"] if idle_ping["reachable"] else 20.0

    # Parallel download (3 streams x 15MB) + concurrent ping to measure Bufferbloat!
    def dl_worker():
        url = "https://speed.cloudflare.com/__down?bytes=15000000"
        req = urllib.request.Request(url, headers={"User-Agent": "WiFiDoctor/2.0"})
        total = 0
        with urllib.request.urlopen(req, timeout=20, context=ctx) as resp:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                total += len(chunk)
        return total

    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=4) as ex:
        f_dl = [ex.submit(dl_worker) for _ in range(3)]
        f_lp = ex.submit(run_ping, "1.1.1.1", "Loaded", 10, False)
        dl_bytes = sum(f.result() for f in f_dl)
        loaded_dl_ping = f_lp.result()
    dl_sec = max(0.1, time.perf_counter() - t0)
    down_mbps = (dl_bytes * 8.0) / dl_sec / 1e6

    # Parallel upload (2 streams x 4MB) + concurrent ping
    payload = b"\x00" * 4_000_000

    def ul_worker():
        req = urllib.request.Request(
            "https://speed.cloudflare.com/__up",
            data=payload,
            headers={"User-Agent": "WiFiDoctor/2.0", "Content-Type": "application/octet-stream"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20, context=ctx) as resp:
            resp.read()
        return len(payload)

    t1 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=3) as ex:
        f_ul = [ex.submit(ul_worker) for _ in range(2)]
        f_ulp = ex.submit(run_ping, "1.1.1.1", "LoadedUp", 10, False)
        ul_bytes = sum(f.result() for f in f_ul)
        loaded_ul_ping = f_ulp.result()
    ul_sec = max(0.1, time.perf_counter() - t1)
    up_mbps = (ul_bytes * 8.0) / ul_sec / 1e6

    loaded_vals = [p["avg_ms"] for p in (loaded_dl_ping, loaded_ul_ping) if p["reachable"]]
    resp_ms = max(loaded_vals) if loaded_vals else idle_ms
    resp_rpm = int(60000.0 / max(1.0, resp_ms))
    idle_rpm = int(60000.0 / max(1.0, idle_ms))
    rating = "High" if resp_rpm >= 600 else ("Medium" if resp_rpm >= 250 else "Low")

    return {
        "engine": "Cloudflare Multi-Stream (Cross-Platform)",
        "downlink_mbps": round(down_mbps, 1),
        "uplink_mbps": round(up_mbps, 1),
        "idle_ms": round(idle_ms, 1),
        "idle_rpm": idle_rpm,
        "resp_ms": round(resp_ms, 1),
        "resp_rpm": resp_rpm,
        "rating": rating,
        "endpoint": "speed.cloudflare.com",
        "error": None,
    }


# ---------------------------------------------------------------------------
# Cross-Platform Safe Local Actions (macOS + Windows)
# ---------------------------------------------------------------------------

def refresh_wifi_adapter(interface_name="en0", ssid=""):
    if IS_MAC:
        iface = interface_name or "en0"
        run_cmd(["/usr/sbin/networksetup", "-setairportpower", iface, "off"], 10)
        time.sleep(2.0)
        code, _, err = run_cmd(["/usr/sbin/networksetup", "-setairportpower", iface, "on"], 10)
        return code == 0, err
    elif IS_WIN:
        run_cmd(["netsh", "wlan", "disconnect"], 8)
        time.sleep(2.0)
        if ssid:
            code, _, err = run_cmd(["netsh", "wlan", "connect", f"name={ssid}"], 10)
            return code == 0, err
        return True, ""
    return False, "לא נתמך במערכת הפעלה זו"


def flush_dns_cache():
    if IS_MAC:
        c1, _, e1 = run_cmd(["/usr/bin/dscacheutil", "-flushcache"], 8)
        return c1 == 0, e1
    elif IS_WIN:
        c1, _, e1 = run_cmd(["ipconfig", "/flushdns"], 8)
        return c1 == 0, e1
    return False, "לא נתמך"


def set_local_ipv6_mode(mode: str, interface_name="Wi-Fi"):
    """mode: 'linklocal' or 'automatic'. Currently supports macOS cleanly without sudo."""
    if IS_MAC:
        flag = "-setv6linklocal" if mode == "linklocal" else "-setv6automatic"
        c, _, e = run_cmd(["/usr/sbin/networksetup", flag, "Wi-Fi"], 10)
        return c == 0, e
    elif IS_WIN:
        action = "Disable-NetAdapterBinding" if mode == "linklocal" else "Enable-NetAdapterBinding"
        ps = f"{action} -Name '{interface_name}' -ComponentID ms_tcpip6"
        c, _, e = run_cmd(["powershell", "-NoProfile", "-Command", ps], 10)
        return c == 0, e
    return False, "לא נתמך"
