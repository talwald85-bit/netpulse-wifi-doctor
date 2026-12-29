"""
Universal, ISP-Agnostic & Router-Agnostic Diagnostic Analyzer.
Produces Health Score, Topology Hops, Prioritized Issues, Optimal Channel Picks, and Hebrew Report.
"""

from datetime import datetime


def recommend_best_5ghz(router_diag=None, os_info=None):
    non_dfs = [44, 48, 40, 36]
    if router_diag and router_diag.get("noise_5"):
        cands = [c for c in router_diag["noise_5"] if c["channel"] in non_dfs]
        if cands:
            cands.sort(key=lambda c: (c["intf"], c["noise"], non_dfs.index(c["channel"])))
            return cands[0]["channel"]
    if os_info and os_info.get("other_networks"):
        busy = {n["channel"] for n in os_info["other_networks"] if n["band"] == "5GHz"}
        for ch in non_dfs:
            if ch not in busy:
                return ch
    return 44


def recommend_best_24ghz(router_diag=None, os_info=None):
    clean24 = [11, 1, 6]
    if router_diag and router_diag.get("noise_24"):
        cands = [c for c in router_diag["noise_24"] if c["channel"] in clean24]
        if cands:
            cands.sort(key=lambda c: (c["noise"], c["intf"]))
            return cands[0]["channel"]
    if os_info and os_info.get("other_networks"):
        busy = {n["channel"] for n in os_info["other_networks"] if n["band"] == "2.4GHz"}
        for ch in clean24:
            if ch not in busy:
                return ch
    return 11


def build_suggested_fix_plan(router_diag=None, os_info=None):
    best5 = recommend_best_5ghz(router_diag, os_info)
    best24 = recommend_best_24ghz(router_diag, os_info)
    plan = {
        "fix_5ghz": True,
        "target_5ghz": best5,
        "fix_24ghz": True,
        "target_24ghz": best24,
        "fix_dhcp": True,
        "target_dhcp": 86400,
    }
    if router_diag:
        ch5 = router_diag.get("active_ch_5", 0)
        auto5 = router_diag.get("radio_5", {}).get("channel", 0) == 0
        plan["fix_5ghz"] = (52 <= ch5 <= 144) or auto5
        if not plan["fix_5ghz"] and ch5 > 0:
            plan["target_5ghz"] = ch5

        auto24 = router_diag.get("radio_24", {}).get("channel", 0) == 0
        plan["fix_24ghz"] = auto24
        if not auto24 and router_diag.get("active_ch_24", 0) > 0:
            plan["target_24ghz"] = router_diag["active_ch_24"]

        plan["fix_dhcp"] = router_diag.get("dhcp", {}).get("leaseTime", 3600) < 43200
    return plan


def analyze_all(os_info, isp_info, router_fp, router_diag, pings, dns_bench, speed):
    issues = []
    penalty = 0

    isp_name = (isp_info or {}).get("isp") or "ספק התקשורת"
    router_name = " ".join(x for x in [(router_fp or {}).get("brand", ""), (router_fp or {}).get("model", "")] if x).strip() or "הנתב הראשי"

    rp = (pings or {}).get("router")
    gp = (pings or {}).get("google")
    v4 = (pings or {}).get("cf4")
    v6 = (pings or {}).get("cf6")

    # 1. 5GHz DFS / Auto check
    ch5 = (router_diag or {}).get("active_ch_5") or (os_info["channel"] if os_info and os_info.get("band") == "5GHz" else 0)
    auto5 = (router_diag or {}).get("radio_5", {}).get("channel", 0) == 0 if router_diag else False
    best5 = recommend_best_5ghz(router_diag, os_info)

    if 52 <= ch5 <= 144:
        penalty += 18
        issues.append({
            "severity": "critical",
            "category": "ניתן לתיקון בנתב",
            "title": f"ערוץ 5GHz יושב על ערוץ DFS בעייתי (ערוץ {ch5})",
            "details": f"ערוץ {ch5} משותף למכ\"מים — כל זיהוי מכ\"ם מאלץ את {router_name} להפסיק שידור או לקפוץ ערוץ וגורם לתקיעות וניתוקים.",
            "recommendation": f"העבר בנתב לערוץ קבוע שאינו DFS (הערוץ הנקי המומלץ כרגע: ערוץ {best5} ברוחב 80MHz).",
        })
    elif auto5 and ch5 > 0:
        penalty += 5
        issues.append({
            "severity": "warning",
            "category": "ניתן לתיקון בנתב",
            "title": f"ערוץ 5GHz מוגדר על Auto (פעיל כרגע: {ch5})",
            "details": "במצב Auto הנתב עלול לעבור בעצמו לערוצי DFS רועשים.",
            "recommendation": f"קבע את ערוץ ה-5GHz ידנית על ערוץ {best5}.",
        })
    elif 36 <= ch5 <= 48:
        issues.append({
            "severity": "ok",
            "category": "תקין",
            "title": f"ערוץ 5GHz נקי וללא DFS (ערוץ {ch5})",
            "details": "רשת ה-5GHz פועלת בערוץ יציב שאינו מושפע מהפרעות מכ\"ם.",
            "recommendation": "אין צורך בשינוי.",
        })

    # 2. 2.4GHz Auto or Mac stuck on 2.4GHz
    if os_info and os_info.get("band") == "2.4GHz" and os_info.get("channel", 0) > 0:
        penalty += 12
        issues.append({
            "severity": "warning",
            "category": "מקומי במחשב",
            "title": f"המחשב מחובר לתדר 2.4GHz האיטי (ערוץ {os_info['channel']}, {os_info['tx_rate_mbps']} Mbps)",
            "details": "תדר 2.4GHz צפוף ומוגבל במהירות משמעותית לעומת 5GHz.",
            "recommendation": "לחץ על \"רענן Wi-Fi במחשב\" כדי לעבור חזרה ל-5GHz המהיר.",
        })

    if router_diag and router_diag.get("radio_24", {}).get("channel", 0) == 0:
        best24 = recommend_best_24ghz(router_diag, os_info)
        penalty += 4
        issues.append({
            "severity": "warning",
            "category": "ניתן לתיקון בנתב",
            "title": f"ערוץ 2.4GHz על Auto (פעיל: {router_diag.get('active_ch_24')})",
            "details": "קיבוע 2.4GHz מונע קפיצות לערוצים רועשים שמשבשים מכשירי בית חכם.",
            "recommendation": f"קבע את ערוץ ה-2.4GHz על ערוץ {best24} (רוחב 20MHz).",
        })

    # 3. Router-internal checks (DHCP, Mesh, Sticky clients, LAN 100M, Optical)
    if router_diag:
        lease = router_diag.get("dhcp", {}).get("leaseTime", 86400)
        if lease < 43200:
            penalty += 5
            issues.append({
                "severity": "warning",
                "category": "ניתן לתיקון בנתב",
                "title": f"זמן חכירת DHCP קצר מדי ({lease} שניות)",
                "details": "חכירה קצרה גורמת לעשרות מכשירים לחדש כתובת IP לעיתים תכופות.",
                "recommendation": "הגדל את זמן החכירה ל-24 שעות (86,400 שניות).",
            })

        for c in router_diag.get("wifi_clients", []):
            if c["is_mesh"] and (c["loss_pct"] >= 5.0 or c["rssi"] <= -68 or c["last_mbps"] <= 50):
                penalty += 20 if c["loss_pct"] >= 10.0 else 10
                issues.append({
                    "severity": "critical" if c["loss_pct"] >= 10.0 else "warning",
                    "category": "בדיקה פיזית בדירה",
                    "title": f"יחידת Mesh ({c['mac']}) ב-Wi-Fi Backhaul חלש!",
                    "details": f"קליטה {c['rssi']} dBm (CNR {c['cnr']} dB), קצב אחרון {c['last_mbps']} Mbps, איבוד מנות {c['loss_pct']}% ({c['lost']}/{c['tx']}).",
                    "recommendation": "בדוק את כבל הרשת/MoCA של יחידה זו, או נתק אותה אם היא מיותרת — משדר איטי מאט את כל הערוץ.",
                })
            elif not c["is_mesh"] and c["rssi"] <= -75:
                penalty += 4
                issues.append({
                    "severity": "info",
                    "category": "בדיקה פיזית בדירה",
                    "title": f"מכשיר \"דביק\" בקליטה חלשה ({c['mac']}, {c['rssi']} dBm)",
                    "details": "המכשיר נצמד לנתב הראשי הרחוק במקום לעבור לנקודת גישה קרובה יותר.",
                    "recommendation": "כבה והדלק Wi-Fi במכשיר זה או שפר את פריסת יחידות ה-Mesh.",
                })

        if router_diag.get("mesh_units_count", 0) >= 4:
            penalty += 8
            n_m = router_diag["mesh_units_count"]
            issues.append({
                "severity": "warning",
                "category": "בדיקה פיזית בדירה",
                "title": f"עומס משדרים על אותו ערוץ ({n_m} יחידות Mesh + נתב ראשי)",
                "details": f"{n_m + 1} נקודות גישה חולקות אותו ערוץ 5GHz ויוצרות הפרעה הדדית.",
                "recommendation": "בדוק אם ניתן להסיר 1–2 יחידות קרובות מדי כדי לצמצם רעש עצמי.",
            })

        slow_ports = [p for p in router_diag.get("lan_ports", []) if p["up"] and 0 < p["speed_mbps"] < 1000]
        if slow_ports:
            penalty += 8
            names = ", ".join(f"LAN {p['port']} ({p['speed_mbps']}M)" for p in slow_ports)
            issues.append({
                "severity": "warning",
                "category": "בדיקה פיזית בדירה",
                "title": f"יציאת LAN מוגבלת ל-100 Mbps ({names})",
                "details": "כבל פגום או ציוד ישן מורידים את היציאה מ-1000 Mbps ל-100 Mbps.",
                "recommendation": "החלף לכבל Cat5e/Cat6 תקין.",
            })
        elif router_diag.get("lan_ports"):
            issues.append({
                "severity": "ok",
                "category": "תקין",
                "title": "כל יציאות ה-LAN הפעילות על 1000 Mbps Full",
                "details": "אין צוואר בקבוק במהירות יציאות הכבלים בנתב.",
                "recommendation": "תקין.",
            })

        rx_opt = router_diag.get("optical_rx_dbm")
        if rx_opt is not None:
            if rx_opt < -26.0 or rx_opt > -8.0 or router_diag.get("wan_errors", 0) > 0:
                penalty += 20
                issues.append({
                    "severity": "critical",
                    "category": f"מול הספק ({isp_name})",
                    "title": f"חריגה בסיב האופטי ({rx_opt:.1f} dBm) או שגיאות WAN",
                    "details": f"עוצמת קליטה אופטית {rx_opt:.1f} dBm, שגיאות WAN: {router_diag.get('wan_errors', 0)}.",
                    "recommendation": f"פנה לתמיכה של {isp_name} לבדיקת עוצמות הסיב.",
                })
            else:
                issues.append({
                    "severity": "ok",
                    "category": "תקין",
                    "title": f"הסיב האופטי תקין ({rx_opt:.1f} dBm, 0 שגיאות WAN)",
                    "details": f"חיבור הסיב של {isp_name} יציב וללא איבודי מנות ({router_diag.get('wan_rx_gb', 0)} GB הורדה).",
                    "recommendation": "תקין.",
                })

    # 4. Internal LAN/MoCA Latency Isolation (Router Ping vs Internet Ping)
    if rp and rp.get("reachable"):
        if rp["avg_ms"] >= 7.0 or rp["jitter_ms"] >= 3.0:
            penalty += 14 if rp["jitter_ms"] >= 3.0 else 9
            extra = ""
            if gp and gp.get("reachable"):
                isp_hop = max(0.0, gp["avg_ms"] - rp["avg_ms"])
                extra = f" (קו הספק החוצה לגוגל מוסיף רק ~{isp_hop:.1f} ms!)"
            issues.append({
                "severity": "critical" if rp["jitter_ms"] >= 3.0 else "warning",
                "category": "בדיקה פיזית בדירה",
                "title": f"שיהוי פנימי גבוה אל {router_name} ({rp['avg_ms']:.1f} ms, Jitter {rp['jitter_ms']:.2f} ms)",
                "details": f"פינג תקין בתוך הדירה הוא 1–3 ms. כאן המינימום הוא {rp['min_ms']:.1f} ms והשיא {rp['max_ms']:.1f} ms{extra}.",
                "recommendation": "חשד למתאם MoCA ישן, כבל קואקס/מפצל, או קפיצת Mesh אלחוטית. כבל Cat6 ישיר או MoCA 2.5 יפתרו זאת.",
            })
        else:
            issues.append({
                "severity": "ok",
                "category": "תקין",
                "title": f"פינג פנימי לנתב מצוין ({rp['avg_ms']:.1f} ms)",
                "details": f"תקשורת פנימית יציבה ומהירה (Jitter {rp['jitter_ms']:.2f} ms).",
                "recommendation": "תקין.",
            })

    # 5. Speed & Bufferbloat
    if speed and not speed.get("error"):
        if speed["uplink_mbps"] < 45:
            penalty += 12
            issues.append({
                "severity": "warning",
                "category": f"מול הספק ({isp_name})",
                "title": f"מהירות העלאה (Upload) נמוכה ({speed['uplink_mbps']:.1f} Mbps)",
                "details": f"ההורדה {speed['downlink_mbps']:.1f} Mbps, אך ההעלאה נמוכה ונסתמת בזמן גיבויי ענן או שיחות וידאו.",
                "recommendation": f"בדוק מול {isp_name} שדרוג מהירות Upload בחבילה.",
            })
        if 0 < speed["resp_rpm"] < 400:
            penalty += 16 if speed["resp_rpm"] < 200 else 10
            issues.append({
                "severity": "critical" if speed["resp_rpm"] < 200 else "warning",
                "category": f"מול הספק ({isp_name})",
                "title": f"Bufferbloat תחת עומס ({speed['resp_rpm']} RPM / {speed['resp_ms']:.0f} ms)",
                "details": f"השיהוי קופץ מ-{speed['idle_ms']:.0f} ms במנוחה ל-{speed['resp_ms']:.0f} ms תחת עומס ({speed['rating']}).",
                "recommendation": f"שדרוג Upload מול {isp_name} או שימוש בנתב שתומך ב-SQM/QoS.",
            })

    # 6. DNS comparison
    if dns_bench and len(dns_bench) >= 2:
        cur = dns_bench[0]
        others = [x for x in dns_bench[1:] if x.get("avg_ms") is not None]
        if cur.get("avg_ms") and others:
            fastest = min(others, key=lambda x: x["avg_ms"])
            if cur["avg_ms"] > fastest["avg_ms"] + 25:
                penalty += 5
                issues.append({
                    "severity": "warning",
                    "category": "מקומי במחשב",
                    "title": f"שרת ה-DNS הנוכחי איטי יחסית ({cur['avg_ms']} ms מול {fastest['label']} ב-{fastest['avg_ms']} ms)",
                    "details": f"שרת {fastest['label']} ({fastest['ip']}) הגיב מהר יותר משמעותית משרת הספק ({cur['ip']}).",
                    "recommendation": f"ניתן לשקול שימוש ב-{fastest['ip']} כ-DNS ראשי.",
                })

    # 7. CGNAT / IPv6 Routing Note
    if isp_info and isp_info.get("is_cgnat"):
        detail = f"הספק ({isp_name}) מקצה כתובת IPv4 מאחורי CGNAT."
        if v4 and v6 and v4.get("reachable") and v6.get("reachable"):
            detail += f" פינג IPv4: {v4['avg_ms']:.1f} ms | IPv6: {v6['avg_ms']:.1f} ms."
        issues.append({
            "severity": "info",
            "category": f"מול הספק ({isp_name})",
            "title": f"זוהה חיבור CGNAT אצל {isp_name}",
            "details": detail,
            "recommendation": "בחיבור CGNAT מומלץ להשאיר IPv6 דולק כדי למנוע צוואר בקבוק בעומסים (ניתן לבדוק בבדיקת IPv6 במרכז התיקונים).",
        })

    score = max(15, min(100, 100 - penalty))

    # Build visual Topology Hops for the UI!
    isp_delta = None
    if rp and rp.get("reachable") and gp and gp.get("reachable"):
        isp_delta = round(max(0.5, gp["avg_ms"] - rp["avg_ms"]), 1)

    topology = [
        {
            "id": "device",
            "title": f"המחשב ({(os_info or {}).get('os', 'PC')})",
            "subtitle": (os_info or {}).get("local_ipv4") or "מקומי",
            "metric": f"{(os_info or {}).get('tx_rate_mbps', 0)} Mbps" if os_info else "—",
            "status": "warn" if (os_info and os_info.get("band") == "2.4GHz") else "ok",
        },
        {
            "id": "wifi",
            "title": f"Wi-Fi {(os_info or {}).get('band', '')}".strip() or "Wi-Fi",
            "subtitle": f"ערוץ {ch5 or (os_info or {}).get('channel', '—')}" + (" (DFS)" if 52 <= ch5 <= 144 else ""),
            "metric": f"{(os_info or {}).get('rssi', 0)} / {(os_info or {}).get('noise', 0)} dBm" if os_info and os_info.get("rssi") else "—",
            "status": "bad" if (52 <= ch5 <= 144) else ("warn" if (rp and rp.get("avg_ms", 0) >= 7) else "ok"),
        },
        {
            "id": "router",
            "title": router_name,
            "subtitle": (router_fp or {}).get("gateway_ip") or (os_info or {}).get("gateway_ip", "192.168.1.1"),
            "metric": f"{rp['avg_ms']:.1f} ms" if (rp and rp.get("reachable")) else "לא נבדק",
            "status": "bad" if (rp and rp.get("jitter_ms", 0) >= 3) else ("warn" if (rp and rp.get("avg_ms", 0) >= 7) else "ok"),
        },
        {
            "id": "isp",
            "title": isp_name,
            "subtitle": (isp_info or {}).get("asn") or (isp_info or {}).get("public_ip") or "ספק תקשורת",
            "metric": f"+{isp_delta:.1f} ms" if isp_delta is not None else "—",
            "status": "warn" if (speed and not speed.get("error") and speed.get("resp_rpm", 999) < 350) else "ok",
        },
        {
            "id": "internet",
            "title": "אינטרנט (8.8.8.8)",
            "subtitle": (isp_info or {}).get("city") or "חיבור חיצוני",
            "metric": f"{gp['avg_ms']:.1f} ms" if (gp and gp.get("reachable")) else "—",
            "status": "ok" if (gp and gp.get("reachable") and gp.get("loss_pct", 0) == 0) else "warn",
        },
    ]

    return score, issues, topology


def generate_report_text(state):
    os_info = state.get("os_info") or {}
    isp_info = state.get("isp_info") or {}
    router_fp = state.get("router_fp") or {}
    router_diag = state.get("router_diag")
    pings = state.get("pings") or {}
    speed = state.get("speed")
    issues = state.get("issues") or []
    before = state.get("before_bench")
    after = state.get("after_bench")

    lines = [
        "=== דוח אבחון רשת Wi-Fi אוניברסלי (WiFiDoctor v2.0) ===",
        f"תאריך: {datetime.now().strftime('%d/%m/%Y %H:%M')}",
        f"מערכת הפעלה: {os_info.get('os', '')} {os_info.get('os_version', '')}",
        f"ספק תקשורת שזוהה: {isp_info.get('isp', 'לא זוהה')} ({isp_info.get('asn', '')}) | IP ציבורי: {isp_info.get('public_ip', '')}",
        f"נתב שזוהה: {router_fp.get('brand', '')} {router_fp.get('model', '')} ({router_fp.get('gateway_ip', '')} | MAC: {router_fp.get('gateway_mac', '')})",
        "",
        "— נתוני Wi-Fi מקומיים —",
        f"תדר/ערוץ: {os_info.get('band', '')} ערוץ {os_info.get('channel', 0)} ({os_info.get('width_mhz', 0)}MHz){' [DFS]' if os_info.get('is_dfs') else ''}",
        f"אות / רעש: {os_info.get('rssi', 0)} / {os_info.get('noise', 0)} dBm (SNR {os_info.get('snr', 0)} dB) | קצב קישור: {os_info.get('tx_rate_mbps', 0)} Mbps",
        f"DNS: {os_info.get('dns_query_ms', '—')} ms ({os_info.get('dns_server_used', '')}) | IPv6: {'פעיל' if os_info.get('has_global_ipv6') else 'כבוי'}",
    ]

    rp = pings.get("router")
    gp = pings.get("google")
    if rp and rp.get("reachable"):
        lines.append(f"פינג לנתב ({rp['target']}): ממוצע {rp['avg_ms']} ms | שיא {rp['max_ms']} ms | Jitter {rp['jitter_ms']} ms | איבוד {rp['loss_pct']}%")
    if gp and gp.get("reachable"):
        lines.append(f"פינג לגוגל (8.8.8.8): ממוצע {gp['avg_ms']} ms | שיא {gp['max_ms']} ms | Jitter {gp['jitter_ms']} ms | איבוד {gp['loss_pct']}%")

    if speed and not speed.get("error"):
        lines += [
            "",
            "— מהירות ותגובתיות (Bufferbloat) —",
            f"מנוע בדיקה: {speed.get('engine', '')}",
            f"הורדה: {speed['downlink_mbps']} Mbps | העלאה: {speed['uplink_mbps']} Mbps",
            f"שיהוי במנוחה: {speed['idle_ms']} ms ({speed['idle_rpm']} RPM) | תחת עומס: {speed['resp_ms']} ms ({speed['resp_rpm']} RPM — {speed['rating']})",
        ]

    if router_diag:
        lines += [
            "",
            f"— נתוני נתב פנימיים ({router_diag.get('name', '')}) —",
            f"קושחה: {router_diag.get('sw_version', '')} | זמן פעולה: {router_diag.get('uptime', '')}",
            f"Wi-Fi: 5GHz ערוץ {router_diag.get('active_ch_5')} | 2.4GHz ערוץ {router_diag.get('active_ch_24')} | DHCP Lease: {router_diag.get('dhcp', {}).get('leaseTime')}s",
            f"יחידות Mesh: {router_diag.get('mesh_units_count', 0)}",
        ]
        if router_diag.get("optical_rx_dbm") is not None:
            lines.append(f"סיב אופטי: {router_diag.get('optical_status')} | RX {router_diag['optical_rx_dbm']} dBm | TX {router_diag.get('optical_tx_dbm')} dBm")

    if before and after:
        lines += [
            "",
            "— השוואת לפני מול אחרי —",
            f"ערוץ Wi-Fi: {before.get('channel')} -> {after.get('channel')} | קצב: {before.get('tx_rate_mbps')} -> {after.get('tx_rate_mbps')} Mbps",
            f"פינג לנתב: {before.get('router_ping_avg')} ms -> {after.get('router_ping_avg')} ms | Jitter: {before.get('router_jitter')} -> {after.get('router_jitter')} ms",
        ]

    lines += ["", "— ממצאים והמלצות —"]
    for i in issues:
        if i["severity"] != "ok":
            lines.append(f"[{i['severity'].upper()} | {i['category']}] {i['title']}")
            lines.append(f"  פרטים: {i['details']}")
            lines.append(f"  המלצה: {i['recommendation']}")

    return "\n".join(lines)
