
from flask import Flask, request, render_template_string, redirect, send_file, jsonify
from datetime import datetime
import os, csv, glob, json, io, math

app = Flask(__name__)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
EVENT_FILE = os.path.join(BASE_DIR, "events.jsonl")
os.makedirs(UPLOAD_DIR, exist_ok=True)

def safe_text(value):
    return str(value or "").strip()

def pretty_upload_time(value):
    raw = safe_text(value)
    parts = raw.split("_")
    if len(parts) >= 3:
        try:
            return datetime.strptime(parts[-2] + parts[-1], "%Y%m%d%H%M%S").strftime("%b %d, %Y %I:%M:%S %p")
        except Exception:
            return raw
    return raw

def guess_vendor(address, name=""):
    name_l = safe_text(name).lower()
    addr = safe_text(address).lower()
    if "airpods" in name_l: return "Apple AirPods"
    if any(x in name_l for x in ["iphone", "ipad", "apple"]): return "Apple"
    if any(x in name_l for x in ["galaxy", "samsung"]): return "Samsung"
    if "fitbit" in name_l: return "Fitbit"
    if "tile" in name_l: return "Tile"
    if "roku" in name_l: return "Roku"
    if any(x in name_l for x in ["echo", "alexa"]): return "Amazon"
    if any(x in name_l for x in ["nest", "google"]): return "Google/Nest"
    if "printer" in name_l: return "Printer"
    prefix_map = {
        "04:52:c7": "Apple", "10:40:f3": "Apple", "18:34:51": "Apple",
        "24:a0:74": "Apple", "28:cf:e9": "Apple", "3c:2e:f9": "Apple",
        "40:30:04": "Apple", "58:55:ca": "Apple", "60:f8:1d": "Apple",
        "70:3e:ac": "Apple", "88:66:5a": "Apple", "98:01:a7": "Apple",
        "ac:bc:32": "Apple", "d8:30:62": "Apple",
        "08:37:3d": "Samsung", "10:30:47": "Samsung", "40:0e:85": "Samsung",
        "50:32:37": "Samsung", "68:eb:c5": "Samsung", "90:18:7c": "Samsung",
    }
    return prefix_map.get(addr[:8], "Unknown")

def add_event(device, message, detail=""):
    now = datetime.now()
    item = {"time": now.isoformat(timespec="seconds"), "display_time": now.strftime("%b %d, %Y %I:%M:%S %p"), "device": device, "message": message, "detail": detail}
    with open(EVENT_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(item) + "\n")

def load_events(limit=250):
    if not os.path.exists(EVENT_FILE): return []
    events = []
    with open(EVENT_FILE, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            try: events.append(json.loads(line))
            except Exception: pass
    return events[-limit:][::-1]

@app.route("/upload", methods=["POST"])
def upload():
    device = request.headers.get("X-Device-Name", "UnknownDevice")
    safe_device = "".join(c for c in device if c.isalnum() or c in "-_")
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{safe_device}_{timestamp}.csv"
    path = os.path.join(UPLOAD_DIR, filename)
    data = request.data.decode("utf-8", errors="ignore")
    with open(path, "w", encoding="utf-8") as f:
        f.write(data)
    add_event(safe_device, "Upload received", f"Saved {filename}")
    print(f"[UPLOAD] Saved {path}")
    return "OK", 200

@app.route("/event", methods=["POST"])
def event():
    payload = request.get_json(force=True, silent=True) or {}
    device = safe_text(payload.get("device")) or request.headers.get("X-Device-Name", "UnknownDevice")
    message = safe_text(payload.get("message")) or "Event received"
    detail = "uptime: " + str(payload.get("uptime", "unknown")) + "s"
    add_event(device, message, detail)
    return "OK", 200

def load_rows():
    rows = []
    for file in glob.glob(os.path.join(UPLOAD_DIR, "*.csv")):
        upload_raw = os.path.basename(file).replace(".csv", "")
        upload_display = pretty_upload_time(upload_raw)
        with open(file, "r", encoding="utf-8", errors="ignore") as f:
            reader = csv.DictReader(f)
            for row in reader:
                row["upload_time"] = upload_raw
                row["upload_display"] = upload_display
                row["source_file"] = os.path.basename(file)
                rows.append(row)
    return rows

def better_name(row):
    r_type = safe_text(row.get("type"))
    raw_name = safe_text(row.get("name"))
    address = safe_text(row.get("address"))
    if raw_name and raw_name.upper() != "UNKNOWN":
        return raw_name
    if r_type == "BLE":
        vendor = guess_vendor(address, raw_name)
        if vendor != "Unknown":
            return vendor + " BLE Device"
        return "Unknown BLE Device"
    return "Hidden/Unnamed Network"

def build_inventory(rows):
    items = {}
    for r in rows:
        r_type = safe_text(r.get("type")) or "UNKNOWN"
        address = safe_text(r.get("address")) or "UNKNOWN"
        key = f"{r_type}-{address}"
        try: rssi = int(r.get("rssi", "-999"))
        except Exception: rssi = -999
        name = better_name(r)
        vendor = guess_vendor(address, name)
        upload_raw = safe_text(r.get("upload_time"))
        upload_display = safe_text(r.get("upload_display"))
        if key not in items:
            items[key] = {
                "type": r_type, "name": name, "vendor": vendor, "address": address,
                "best_rssi": rssi, "channel": safe_text(r.get("channel")),
                "encryption": safe_text(r.get("encryption")), "tag": safe_text(r.get("tag")),
                "first_seen_raw": upload_raw, "last_seen_raw": upload_raw,
                "first_seen": upload_display, "last_seen": upload_display,
                "sightings": 1, "source_file": safe_text(r.get("source_file")),
                "seen_by_set": set([safe_text(r.get("device")) or "Unknown"])
            }
        else:
            item = items[key]
            item["sightings"] += 1
            item["last_seen_raw"] = upload_raw
            item["last_seen"] = upload_display
            item["seen_by_set"].add(safe_text(r.get("device")) or "Unknown")
            if item["name"] in ["Unknown BLE Device", "Hidden/Unnamed Network", "UNKNOWN"] and name not in ["Unknown BLE Device", "Hidden/Unnamed Network"]:
                item["name"] = name
                item["vendor"] = vendor
            if rssi > item["best_rssi"]:
                item["best_rssi"] = rssi
                item["channel"] = safe_text(r.get("channel"))
                item["encryption"] = safe_text(r.get("encryption"))
                item["tag"] = safe_text(r.get("tag"))
                item["source_file"] = safe_text(r.get("source_file"))
    final = []
    for item in items.values():
        item["seen_by"] = ", ".join(sorted(item.pop("seen_by_set")))
        final.append(item)
    return final

def get_stats(data, rows):
    wifi = [x for x in data if x["type"] == "WIFI"]
    ble = [x for x in data if x["type"] == "BLE"]
    open_networks = [x for x in wifi if x["encryption"] == "OPEN"]
    wpa3 = [x for x in wifi if "WPA3" in x["encryption"]]
    weak = [x for x in wifi if x["tag"] == "WEAK_SECURITY"]
    strong = [x for x in data if x["tag"] in ["STRONG_SIGNAL", "CLOSE_BLE"]]
    named_ble = [x for x in ble if x["name"] != "Unknown BLE Device"]
    channel_counts, encryption_counts, tag_counts, vendor_counts, scout_counts = {}, {}, {}, {}, {}
    for x in wifi:
        ch = x.get("channel") or "UNKNOWN"
        enc = x.get("encryption") or "UNKNOWN"
        channel_counts[ch] = channel_counts.get(ch, 0) + 1
        encryption_counts[enc] = encryption_counts.get(enc, 0) + 1
    for x in data:
        tag = x.get("tag") or "UNKNOWN"
        vendor = x.get("vendor") or "Unknown"
        tag_counts[tag] = tag_counts.get(tag, 0) + 1
        vendor_counts[vendor] = vendor_counts.get(vendor, 0) + 1
    for r in rows:
        scout = r.get("device", "Unknown")
        scout_counts[scout] = scout_counts.get(scout, 0) + 1
    files = sorted(glob.glob(os.path.join(UPLOAD_DIR, "*.csv")))
    latest_upload = pretty_upload_time(os.path.basename(files[-1]).replace(".csv", "")) if files else "No uploads yet"
    return {
        "total_raw": len(rows), "total_unique": len(data), "wifi": len(wifi), "ble": len(ble),
        "named_ble": len(named_ble), "open": len(open_networks), "wpa3": len(wpa3),
        "weak": len(weak), "strong": len(strong), "channels": channel_counts,
        "encryption": encryption_counts, "tags": tag_counts, "vendors": vendor_counts,
        "scouts": scout_counts, "latest_upload": latest_upload, "upload_files": len(files)
    }

def suggest_channel(channel_counts):
    candidates = [1, 6, 11]
    return min(candidates, key=lambda c: channel_counts.get(str(c), 0))

def recon_score(stats):
    return stats["wifi"]*5 + stats["ble"]*5 + stats["wpa3"]*10 + stats["open"]*3 + stats["strong"]*2 + stats["total_unique"]

def level_info(xp):
    level = max(1, xp // 150 + 1)
    current_floor = (level - 1) * 150
    next_floor = level * 150
    progress = int(((xp - current_floor) / 150) * 100)
    titles = ["Scout", "Explorer", "Analyst", "Investigator", "Recon Specialist", "Signal Hunter", "Field Master"]
    title = titles[min(len(titles)-1, level // 5)]
    return level, title, next_floor, progress

def activity_rating(stats):
    total = stats["wifi"] + stats["ble"]
    if total >= 250: return "EXTREME"
    if total >= 120: return "HIGH"
    if total >= 50: return "MEDIUM"
    return "LOW"

def achievements(stats, xp):
    items = [
        ("🥉 First Contact", "Detect first wireless device", stats["total_unique"] >= 1),
        ("🥈 Explorer", "Detect 100 unique devices", stats["total_unique"] >= 100),
        ("🥇 Mapper", "Detect 500 unique devices", stats["total_unique"] >= 500),
        ("🏆 Neighborhood Watch", "Collect 1000 total observations", stats["total_raw"] >= 1000),
        ("🔥 Bluetooth Hunter", "Detect 100 BLE devices", stats["ble"] >= 100),
        ("📡 WPA3 Expert", "Detect 25 WPA3 networks", stats["wpa3"] >= 25),
        ("🟢 Open Spotter", "Observe an open network", stats["open"] >= 1),
        ("⚡ Signal Hunter", "Find 25 strong signals", stats["strong"] >= 25),
        ("🎮 Level Grinder", "Reach 1000 XP", xp >= 1000),
    ]
    return items

def missions(stats):
    return [
        ("Discover 25 Wi-Fi networks", stats["wifi"], 25),
        ("Discover 10 BLE devices", stats["ble"], 10),
        ("Find 1 WPA3 network", stats["wpa3"], 1),
        ("Build 100 unique inventory items", stats["total_unique"], 100),
        ("Collect 250 observations", stats["total_raw"], 250),
    ]

def field_badges(stats):
    badges = [
        ("🏠 Home Survey", "Complete", stats["wifi"] >= 10),
        ("📡 Dense RF Environment", "Unlocked", stats["wifi"] + stats["ble"] >= 100),
        ("🔵 BLE Heavy Area", "Unlocked", stats["ble"] >= 50),
        ("🔒 WPA3 Discovery", "Unlocked", stats["wpa3"] >= 1),
        ("🟢 Open Network Awareness", "Unlocked", stats["open"] >= 1),
        ("⚡ Strong Signal Zone", "Unlocked", stats["strong"] >= 10),
    ]
    return badges

def timeline_items(rows, limit=30):
    items = []
    for r in rows[-limit:]:
        name = better_name(r)
        r_type = safe_text(r.get("type"))
        tag = safe_text(r.get("tag"))
        msg = f"{r_type}: {name}"
        if tag and tag != "NORMAL":
            msg += f" • {tag}"
        items.append({"time": safe_text(r.get("upload_display")), "msg": msg})
    return items[::-1]

def html_page(title, body):
    css = """
    :root{--bg:#070807;--panel:#111714;--panel2:#1b2520;--border:#2f4038;--green:#00ff99;--red:#ff5555;--yellow:#ffaa00;--blue:#66b3ff;--text:#eee;--muted:#aaa}
    *{box-sizing:border-box}body{margin:0;font-family:Arial,Helvetica,sans-serif;background:radial-gradient(circle at top,#143524 0,#070807 38%);color:var(--text);padding-bottom:76px}
    header{padding:20px;border-bottom:1px solid var(--border);background:rgba(7,8,7,.92);position:sticky;top:0;z-index:10}
    h1{color:var(--green);margin:0 0 6px 0;font-size:26px;letter-spacing:.5px}h2{color:var(--green)}.subtitle{color:var(--muted);margin:0}.container{padding:18px;max-width:1500px;margin:0 auto}
    .nav{display:flex;gap:10px;flex-wrap:wrap;margin-top:14px}.nav a,.button,button{background:var(--panel);color:var(--text);border:1px solid var(--border);padding:10px 12px;border-radius:10px;text-decoration:none;cursor:pointer}
    .nav a:hover,.button:hover,button:hover{border-color:var(--green)}
    .bottomnav{position:fixed;bottom:0;left:0;right:0;background:#090d0b;border-top:1px solid var(--border);display:flex;justify-content:space-around;z-index:20}
    .bottomnav a{color:var(--text);text-decoration:none;padding:10px 6px;font-size:12px;text-align:center;flex:1}.bottomnav a:hover{color:var(--green)}
    .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:18px 0}.hero{display:grid;grid-template-columns:1.2fr .8fr;gap:14px}
    .card{background:linear-gradient(180deg,var(--panel2),var(--panel));border:1px solid var(--border);border-radius:16px;padding:16px;box-shadow:0 10px 22px rgba(0,0,0,.2)}
    .card h3{margin:0 0 10px 0;color:var(--muted);font-size:13px}.num{font-size:30px;color:var(--green);font-weight:bold}.big{font-size:44px}.red{color:var(--red)}.yellow{color:var(--yellow)}.blue{color:var(--blue)}
    .progress{background:#27332e;border-radius:999px;overflow:hidden;height:14px;margin:8px 0}.progress div{height:14px;background:linear-gradient(90deg,var(--green),#7fffd4)}
    .controls{display:flex;gap:10px;flex-wrap:wrap;margin:18px 0;align-items:center}input,select{background:var(--panel);color:var(--text);border:1px solid var(--border);padding:10px 12px;border-radius:10px}input{min-width:300px;flex:1}
    .devicegrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:12px}.devicecard{background:#111714;border:1px solid var(--border);border-radius:16px;padding:14px}.devicecard h3{margin:0;color:var(--green)}
    .chartgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:14px;margin:18px 0}.bar{display:flex;align-items:center;margin:9px 0;gap:10px}.label{width:125px;color:#ccc;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.fill{height:17px;background:linear-gradient(90deg,var(--green),#60ffd0);border-radius:999px;min-width:6px}
    .table-wrap{overflow-x:auto;border:1px solid var(--border);border-radius:16px;background:var(--panel)}table{width:100%;border-collapse:collapse;min-width:950px}th,td{padding:10px;border-bottom:1px solid #29352f;font-size:14px;text-align:left}
    th{color:var(--green);cursor:pointer;user-select:none}tr:hover{background:#1d2822}.badge{padding:4px 8px;border-radius:999px;background:#26332d;display:inline-block;white-space:nowrap}a{color:var(--green)}
    .notice{background:#1f1717;border:1px solid #4a2c2c;color:#ffbbbb;padding:12px;border-radius:12px;margin:14px 0}.timeline{border-left:2px solid var(--green);padding-left:14px}.timeline div{margin:12px 0}.locked{opacity:.4}
    pre{white-space:pre-wrap;background:#0b0f0d;padding:12px;border-radius:10px;border:1px solid var(--border);max-height:520px;overflow:auto}.footer{color:var(--muted);margin:18px 0;font-size:13px}
    @media(max-width:760px){header{position:static}.nav{display:none}.hero{grid-template-columns:1fr}.container{padding:12px}.grid{grid-template-columns:repeat(2,1fr);gap:10px}.card{padding:13px}.num{font-size:24px}.big{font-size:34px}input{min-width:100%}.controls{display:block}.controls input,.controls select,.controls a,.controls button{display:block;width:100%;margin:8px 0}table{min-width:850px}}
    """
    return f"""<!DOCTYPE html><html><head><title>{title}</title><meta name="viewport" content="width=device-width, initial-scale=1"><style>{css}</style></head><body>
<header><h1>{title}</h1><p class="subtitle">Recon Scout v5.6 Field Edition • Passive Wi-Fi + BLE</p>
<div class="nav"><a href="/">Dashboard</a><a href="/signal-hunter">Signals</a><a href="/devices">Devices</a><a href="/missions">Missions</a><a href="/timeline">Timeline</a><a href="/logs">Activity</a><a href="/health">Health</a></div></header>
<div class="container">{body}<p class="footer">Passive metadata logging only. Use only where authorized.</p></div>
<div class="bottomnav"><a href="/">🏠<br>Home</a><a href="/signal-hunter">📡<br>Signals</a><a href="/devices">🧩<br>Devices</a><a href="/missions">🎯<br>Missions</a><a href="/logs">▣<br>Activity</a></div>
</body></html>"""

def chart_script(charts):
    return f"""
<script>
const CHARTS={json.dumps(charts)};
function esc(v){{return String(v??"").replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;")}}
function chart(id,obj){{const el=document.getElementById(id);const entries=Object.entries(obj).sort((a,b)=>b[1]-a[1]).slice(0,12);const max=Math.max(...entries.map(e=>e[1]),1);if(entries.length===0){{el.innerHTML="<p style='color:#aaa'>No data yet.</p>";return;}}entries.forEach(([label,count])=>{{const w=Math.max((count/max)*78,4);const d=document.createElement("div");d.className="bar";d.innerHTML=`<div class="label" title="${{esc(label)}}">${{esc(label)}}</div><div class="fill" style="width:${{w}}%"></div><div>${{count}}</div>`;el.appendChild(d);}});}}
Object.keys(CHARTS).forEach(id=>chart(id,CHARTS[id]));
</script>"""

@app.route("/")
def dashboard():
    rows = load_rows()
    data = build_inventory(rows)
    stats = get_stats(data, rows)
    xp = recon_score(stats)
    level, title, next_xp, progress = level_info(xp)
    rating = activity_rating(stats)
    events = load_events(6)
    best_channel = suggest_channel(stats["channels"])
    events_html = "".join(f"<li><strong>{e.get('display_time','')}</strong> — {e.get('message','')}</li>" for e in events) or "<li>No activity yet.</li>"
    body = f"""
<div class="hero">
<div class="card">
<h2>LEVEL {level} • {title}</h2>
<div class="num big">{xp} XP</div>
<p>Next level at {next_xp} XP</p>
<div class="progress"><div style="width:{progress}%"></div></div>
<p>Wireless Activity: <strong class="yellow">{rating}</strong></p>
</div>
<div class="card">
<h2>Today's Recon</h2>
<p>Wi-Fi Networks: <strong>{stats['wifi']}</strong></p>
<p>BLE Devices: <strong>{stats['ble']}</strong></p>
<p>Unique Inventory: <strong>{stats['total_unique']}</strong></p>
<p>Suggested Channel: <strong class="yellow">{best_channel}</strong></p>
</div>
</div>
<div class="grid">
<div class="card"><h3>Open Networks</h3><div class="num red">{stats['open']}</div></div>
<div class="card"><h3>WPA3 Networks</h3><div class="num blue">{stats['wpa3']}</div></div>
<div class="card"><h3>Strong Signals</h3><div class="num">{stats['strong']}</div></div>
<div class="card"><h3>Upload Files</h3><div class="num">{stats['upload_files']}</div></div>
</div>
<div class="grid">
<div class="card"><h2>Live Activity</h2><ul>{events_html}</ul><p><a href="/logs">View activity log</a></p></div>
<div class="card"><h2>Discovery Timeline</h2><p>See the latest discoveries as a session story.</p><p><a href="/timeline">Open Timeline</a></p></div>
</div>
<div class="chartgrid"><div class="card"><h2>Security Types</h2><div id="security"></div></div><div class="card"><h2>Channel Congestion</h2><div id="channels"></div></div><div class="card"><h2>Vendors</h2><div id="vendors"></div></div></div>
{chart_script({"security": stats["encryption"], "channels": stats["channels"], "vendors": stats["vendors"]})}
"""
    return html_page("Recon Scout v5.6 Field Edition", body)

def device_cards(items):
    html = "<div class='devicegrid'>"
    for x in items:
        signal = max(0, min(100, int((int(x.get("best_rssi", -100)) + 100) * 1.5)))
        html += f"""
<div class="devicecard">
<h3>{x.get('name')}</h3>
<p><span class="badge">{x.get('type')}</span> <span class="badge">{x.get('vendor')}</span></p>
<p>Signal</p><div class="progress"><div style="width:{signal}%"></div></div>
<p>RSSI: <strong>{x.get('best_rssi')}</strong></p>
<p>Sightings: <strong>{x.get('sightings')}</strong></p>
<p>First Seen:<br>{x.get('first_seen')}</p>
<p>Last Seen:<br>{x.get('last_seen')}</p>
</div>"""
    html += "</div>"
    return html

@app.route("/devices")
def devices():
    data = sorted(build_inventory(load_rows()), key=lambda x: x["sightings"], reverse=True)
    body = f"<div class='controls'><a class='button' href='/wifi'>Wi-Fi Table</a><a class='button' href='/bluetooth'>Bluetooth Table</a><a class='button' href='/open-networks'>Open Networks</a></div>{device_cards(data[:80])}"
    return html_page("Device Cards", body)

def inventory_table(items):
    data_json = json.dumps(items)
    return f"""
<div class="controls"><input id="search" placeholder="Search..." oninput="renderTable()"><select id="tagFilter" onchange="renderTable()"><option value="ALL">All Tags</option><option value="NORMAL">Normal</option><option value="OPEN_NETWORK">Open Network</option><option value="WEAK_SECURITY">Weak Security</option><option value="STRONG_SIGNAL">Strong Signal</option><option value="CLOSE_BLE">Close BLE</option></select><a class="button" href="/export">Export CSV</a></div>
<div class="table-wrap"><table><thead><tr><th onclick="sortBy('type')">Type</th><th onclick="sortBy('name')">Name</th><th onclick="sortBy('vendor')">Vendor</th><th onclick="sortBy('address')">Address</th><th onclick="sortBy('best_rssi')">Best RSSI</th><th onclick="sortBy('channel')">Channel</th><th onclick="sortBy('encryption')">Security</th><th onclick="sortBy('tag')">Tag</th><th onclick="sortBy('sightings')">Sightings</th><th onclick="sortBy('first_seen')">First Seen</th><th onclick="sortBy('last_seen')">Last Seen</th></tr></thead><tbody id="tableBody"></tbody></table></div>
<script>
const DATA={data_json};let sortKey="sightings";let sortAsc=false;
function esc(v){{return String(v??"").replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;")}}
function sortBy(k){{if(sortKey===k)sortAsc=!sortAsc;else{{sortKey=k;sortAsc=true}}renderTable()}}
function renderTable(){{const s=document.getElementById("search").value.toLowerCase();const tag=document.getElementById("tagFilter").value;let filtered=DATA.filter(x=>Object.values(x).join(" ").toLowerCase().includes(s)&&(tag==="ALL"||x.tag===tag));filtered.sort((a,b)=>{{let av=a[sortKey],bv=b[sortKey];if(!isNaN(av)&&!isNaN(bv)){{av=Number(av);bv=Number(bv)}}if(av<bv)return sortAsc?-1:1;if(av>bv)return sortAsc?1:-1;return 0;}});const body=document.getElementById("tableBody");body.innerHTML="";filtered.forEach(x=>{{const r=document.createElement("tr");r.innerHTML=`<td><span class="badge">${{esc(x.type)}}</span></td><td>${{esc(x.name)}}</td><td>${{esc(x.vendor)}}</td><td>${{esc(x.address)}}</td><td>${{esc(x.best_rssi)}}</td><td>${{esc(x.channel)}}</td><td>${{esc(x.encryption)}}</td><td>${{esc(x.tag)}}</td><td>${{esc(x.sightings)}}</td><td>${{esc(x.first_seen)}}</td><td>${{esc(x.last_seen)}}</td>`;body.appendChild(r);}});}}
renderTable();
</script>"""

@app.route("/signal-hunter")
def signal_hunter():
    rows = load_rows()
    data = build_inventory(rows)
    stats = get_stats(data, rows)
    wifi = [x for x in data if x["type"] == "WIFI"]
    ble = [x for x in data if x["type"] == "BLE"]
    strongest_wifi = sorted(wifi, key=lambda x: x["best_rssi"], reverse=True)[:12]
    strongest_ble = sorted(ble, key=lambda x: x["best_rssi"], reverse=True)[:12]
    most_seen = sorted(data, key=lambda x: x["sightings"], reverse=True)[:12]
    best_channel = suggest_channel(stats["channels"])
    congested = max(stats["channels"], key=stats["channels"].get) if stats["channels"] else "N/A"
    body = f"""
<div class="grid">
<div class="card"><h3>Suggested Channel</h3><div class="num yellow">{best_channel}</div></div>
<div class="card"><h3>Most Congested</h3><div class="num red">{congested}</div></div>
<div class="card"><h3>Strong Signal Items</h3><div class="num">{stats['strong']}</div></div>
<div class="card"><h3>Open Networks</h3><div class="num red">{stats['open']}</div></div>
</div>
<div class="notice">Signal Hunter is passive. It ranks observed signal strength and channel congestion without connecting to or testing networks.</div>
<h2>Strongest Wi-Fi</h2>{device_cards(strongest_wifi)}
<h2>Strongest BLE</h2>{device_cards(strongest_ble)}
<h2>Most Seen Devices</h2>{device_cards(most_seen)}
"""
    return html_page("Signal Hunter", body)

@app.route("/missions")
def missions_page():
    stats = get_stats(build_inventory(load_rows()), load_rows())
    xp = recon_score(stats)
    level, title, next_xp, progress = level_info(xp)
    m_html = ""
    for name, current, target in missions(stats):
        pct = min(100, int((current / target) * 100)) if target else 0
        mark = "☑" if current >= target else "☐"
        m_html += f"<div class='card'><h3>{mark} {name}</h3><p>{current} / {target}</p><div class='progress'><div style='width:{pct}%'></div></div></div>"
    a_html = ""
    for name, desc, unlocked in achievements(stats, xp):
        a_html += f"<div class='card {'locked' if not unlocked else ''}'><h3>{name}</h3><p>{desc}</p><p>{'Unlocked' if unlocked else 'Locked'}</p></div>"
    b_html = ""
    for name, status, unlocked in field_badges(stats):
        b_html += f"<div class='card {'locked' if not unlocked else ''}'><h3>{name}</h3><p>{status if unlocked else 'Locked'}</p></div>"
    body = f"""
<div class="card"><h2>Level {level} • {title}</h2><div class="num">{xp} XP</div><p>Next level: {next_xp} XP</p><div class="progress"><div style="width:{progress}%"></div></div></div>
<h2>Daily Missions</h2><div class="grid">{m_html}</div>
<h2>Achievements</h2><div class="grid">{a_html}</div>
<h2>Field Badges</h2><div class="grid">{b_html}</div>
"""
    return html_page("Missions & Badges", body)

@app.route("/timeline")
def timeline_page():
    items = timeline_items(load_rows(), 80)
    html = "<div class='card'><h2>Discovery Timeline</h2><div class='timeline'>"
    if not items:
        html += "<p>No discoveries yet.</p>"
    for item in items:
        html += f"<div><strong>{item['time']}</strong><br>{item['msg']}</div>"
    html += "</div></div>"
    return html_page("Discovery Timeline", html)

@app.route("/wifi")
def wifi_page():
    data = build_inventory(load_rows())
    wifi = sorted([x for x in data if x["type"] == "WIFI"], key=lambda x: x["sightings"], reverse=True)
    return html_page("Wi-Fi Inventory", inventory_table(wifi))

@app.route("/open-networks")
def open_networks():
    data = build_inventory(load_rows())
    open_items = sorted([x for x in data if x["type"] == "WIFI" and x["encryption"] == "OPEN"], key=lambda x: x["best_rssi"], reverse=True)
    body = "<div class='notice'>Open networks are listed for awareness only. Recon Scout does not auto-connect to or test random open networks.</div>" + inventory_table(open_items)
    return html_page("Open Networks", body)

@app.route("/bluetooth")
def bluetooth_page():
    data = build_inventory(load_rows())
    ble = sorted([x for x in data if x["type"] == "BLE"], key=lambda x: (x["name"] == "Unknown BLE Device", -x["sightings"]))
    return html_page("Bluetooth Devices", inventory_table(ble))

@app.route("/logs")
def logs_page():
    events = load_events(500)
    lines = "\n".join(f"[{e.get('display_time','')}] {e.get('device','')}: {e.get('message','')} {e.get('detail','')}" for e in events)
    body = f"<div class='card'><h2>Live Activity / Serial-Style Log</h2><pre>{lines if lines else 'No events yet.'}</pre></div><div class='card'><a class='button' href='/clear-events'>Clear Activity Logs</a></div>"
    return html_page("Activity Logs", body)

@app.route("/health")
def health():
    rows = load_rows()
    data = build_inventory(rows)
    stats = get_stats(data, rows)
    scouts_html = "".join(f"<p><strong>{k}</strong>: {v} records</p>" for k,v in stats["scouts"].items()) or "<p>No devices have uploaded yet.</p>"
    body = f"<div class='grid'><div class='card'><h3>Server Status</h3><div class='num'>OK</div></div><div class='card'><h3>Upload Files</h3><div class='num'>{stats['upload_files']}</div></div><div class='card'><h3>Last Upload</h3><div style='font-size:14px;color:#00ff99;word-break:break-word'>{stats['latest_upload']}</div></div><div class='card'><h3>Total Raw Records</h3><div class='num'>{stats['total_raw']}</div></div></div><div class='card'><h2>Recon Scouts</h2>{scouts_html}</div>"
    return html_page("Recon Health", body)

@app.route("/api/inventory")
def api_inventory():
    rows = load_rows()
    data = build_inventory(rows)
    return jsonify({"inventory": data, "stats": get_stats(data, rows)})

@app.route("/api/events")
def api_events():
    return jsonify({"events": load_events(500)})

@app.route("/export")
def export_inventory():
    rows = load_rows()
    data = build_inventory(rows)
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=["type","name","vendor","address","best_rssi","channel","encryption","tag","sightings","seen_by","first_seen","last_seen","source_file"])
    writer.writeheader()
    for item in data:
        writer.writerow(item)
    mem = io.BytesIO()
    mem.write(output.getvalue().encode("utf-8"))
    mem.seek(0)
    return send_file(mem, as_attachment=True, download_name="recon_scout_v56_inventory.csv", mimetype="text/csv")

@app.route("/clear")
def clear():
    for file in glob.glob(os.path.join(UPLOAD_DIR, "*.csv")):
        os.remove(file)
    return redirect("/")

@app.route("/clear-events")
def clear_events():
    if os.path.exists(EVENT_FILE):
        os.remove(EVENT_FILE)
    return redirect("/logs")

if __name__ == "__main__":
    print("Recon Scout v5.6 Field Edition Dashboard")
    print("Open: http://0.0.0.0:5000")
    app.run(host="0.0.0.0", port=5000)
