"""
OUI Vendor & ISP Database for automatic router, mesh, LAN device, and ISP detection.
Works offline (MAC OUI + DNS + IPv6 prefixes) and enhances with online ASN/ISP lookup.
"""

OUI_VENDORS = {
    # ISP Gateways & Fiber/Cable Routers
    "D8:78:7F": ("Ubee / Altice Labs", "router"),
    "C8:70:23": ("Altice Labs (Mesh AP)", "mesh"),
    "FC:8F:7D": ("T&W (MoCA / Gateway)", "moca"),
    "00:1E:46": ("Cisco / Technicolor", "router"),
    "C4:EA:1D": ("Technicolor / Bezeq", "router"),
    "E8:9F:80": ("Sagemcom", "router"),
    "34:8A:AE": ("Sagemcom", "router"),
    "7C:03:D8": ("Sagemcom", "router"),
    "00:26:44": ("Sercomm", "router"),
    "F4:6B:EF": ("Sercomm / Bezeq Be", "router"),
    "C0:3E:0F": ("ZTE", "router"),
    "D4:72:26": ("ZTE", "router"),
    "48:46:FB": ("Huawei", "router"),
    "00:E0:FC": ("Huawei", "router"),
    "10:47:80": ("Huawei", "router"),
    "A4:93:3F": ("Nokia Fiber", "router"),
    "70:62:B8": ("D-Link", "router"),
    "C8:BE:19": ("D-Link", "router"),
    "28:10:7B": ("D-Link", "router"),
    "E0:B9:E5": ("Technicolor", "router"),
    "AC:22:0B": ("Zyxel", "router"),
    "00:13:49": ("Zyxel", "router"),
    "90:9A:4A": ("TP-Link", "router"),
    "50:C7:BF": ("TP-Link", "router"),
    "B0:95:75": ("TP-Link / Deco", "router"),
    "98:DA:C4": ("TP-Link / Deco", "router"),
    "30:DE:4B": ("TP-Link", "router"),
    "AC:84:C6": ("TP-Link", "router"),
    "04:D9:F5": ("ASUS", "router"),
    "38:D5:47": ("ASUS", "router"),
    "F0:2F:74": ("ASUS", "router"),
    "2C:FD:A1": ("ASUS", "router"),
    "B0:6E:BF": ("ASUS", "router"),
    "C0:56:27": ("Linksys", "router"),
    "14:91:82": ("Linksys", "router"),
    "20:4E:7F": ("Netgear / Orbi", "router"),
    "A0:40:A0": ("Netgear / Orbi", "router"),
    "CC:40:D0": ("Netgear", "router"),
    "78:8A:20": ("Ubiquiti UniFi", "router"),
    "F0:9F:C2": ("Ubiquiti UniFi", "router"),
    "24:5A:4C": ("Ubiquiti UniFi", "router"),
    "4C:5E:0C": ("MikroTik", "router"),
    "CC:2D:E0": ("MikroTik", "router"),
    "64:09:80": ("Xiaomi", "router"),
    "28:6C:07": ("Xiaomi", "router"),
    "88:C3:97": ("Xiaomi", "router"),
    "34:CE:00": ("Xiaomi", "router"),
    "44:07:0B": ("Google Nest WiFi", "router"),
    "F4:F5:D8": ("Google Nest WiFi", "router"),
    "74:AC:B9": ("Eero / Ubiquiti", "router"),
    "DC:A6:32": ("Raspberry Pi", "device"),
    "B0:44:9C": ("August Smart Lock", "iot"),
    "24:D7:EB": ("Espressif (IoT)", "iot"),
    "C8:C9:A3": ("Espressif (IoT)", "iot"),
    "A4:22:49": ("HOT Streamer", "tv"),
    "60:95:F8": ("LG Smart TV", "tv"),
    "88:5E:54": ("Samsung", "device"),
    "D0:C2:4E": ("Samsung", "device"),
    "A0:D0:5B": ("Samsung", "device"),
    "74:56:3C": ("Giga-Byte PC", "pc"),
}

DNS_ISP_HINTS = {
    "213.57.": ("HOT / HOTnet (הוט)", "IL"),
    "2a00:a040:": ("HOT / HOTnet (הוט)", "IL"),
    "2a00:a041:": ("HOT / HOTnet (הוט)", "IL"),
    "192.115.": ("Bezeq International (בזק בינלאומי)", "IL"),
    "62.219.": ("Bezeq International (בזק בינלאומי)", "IL"),
    "147.235.": ("Bezeq (בזק)", "IL"),
    "2a02:ed0:": ("Bezeq (בזק)", "IL"),
    "2a06:c701:": ("Bezeq (בזק)", "IL"),
    "194.90.": ("Partner / 012 (פרטנר)", "IL"),
    "212.143.": ("Cellcom / Partner", "IL"),
    "199.203.": ("Cellcom / 013 Netvision (סלקום)", "IL"),
    "80.179.": ("Bezeq / 014", "IL"),
    "1.1.1.": ("Cloudflare DNS (מותאם אישית)", ""),
    "8.8.8.": ("Google DNS (מותאם אישית)", ""),
    "8.8.4.": ("Google DNS (מותאם אישית)", ""),
    "9.9.9.": ("Quad9 DNS (מותאם אישית)", ""),
}


def lookup_mac_vendor(mac: str):
    if not mac:
        return ("לא ידוע", "device")
    norm = mac.upper().replace("-", ":")
    parts = [p.zfill(2) for p in norm.split(":") if p]
    if len(parts) < 3:
        return ("לא ידוע", "device")
    prefix = ":".join(parts[:3])
    if prefix in OUI_VENDORS:
        return OUI_VENDORS[prefix]
    # Check locally administered bit (random private MAC on iOS/Android/macOS)
    try:
        first_byte = int(parts[0], 16)
        if first_byte & 0x02:
            return ("מכשיר פרטי (MAC אקראי)", "mobile")
    except ValueError:
        pass
    return ("לא מזוהה", "device")


def infer_isp_from_dns(dns_servers, ipv6_addr=""):
    candidates = list(dns_servers or []) + ([ipv6_addr] if ipv6_addr else [])
    for item in candidates:
        low = (item or "").lower()
        for prefix, (isp_name, country) in DNS_ISP_HINTS.items():
            if low.startswith(prefix.lower()):
                return isp_name, country
    return None, None
