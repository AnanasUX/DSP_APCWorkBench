"""Kiểm tra môi trường trước khi chạy ANX MVSilicon AI DSP. Chạy: python check_env.py"""
import importlib, os, sys

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ok = True

def line(label, good, detail=""):
    global ok
    ok = ok and good
    print(f"[{'OK' if good else 'LOI'}] {label}" + (f" - {detail}" if detail else ""))

line("Python", sys.version_info >= (3, 9), sys.version.split()[0])
for mod in ["webview", "requests", "serial", "hid"]:
    try:
        importlib.import_module(mod)
        line(f"Thu vien {mod}", True)
    except Exception as e:  # noqa: BLE001
        line(f"Thu vien {mod}", False, f"{type(e).__name__}: {e}")

dist = os.path.join(APP_DIR, "code", "dist", "index.html")
line("Giao dien code\\dist\\index.html", os.path.isfile(dist),
     "" if os.path.isfile(dist) else "chua co, chay: cd code && pnpm build")
line("ACPWorkbench.exe", os.path.isfile(os.path.join(APP_DIR, "ACPWorkbench.exe")))

try:
    import hid
    devs = [d for d in hid.enumerate() if d.get("vendor_id") == 0x8888 or d.get("product_string")]
    line("Thiet bi HID", bool(devs), "; ".join(f"{d.get('product_string')} VID={d['vendor_id']:#06x} PID={d['product_id']:#06x}" for d in devs) or "khong thay, kiem tra cap OTG")
except Exception as e:  # noqa: BLE001
    line("Liet ke thiet bi HID", False, f"{type(e).__name__}: {e}")

print("\nKet qua:", "san sang chay app" if ok else "con muc LOI o tren, gui toan bo output cho nguoi ho tro")
