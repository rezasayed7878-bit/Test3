import fcntl
import os
import selectors
import shutil
import subprocess
import threading
import time

base_dir = os.path.dirname(os.path.abspath(__file__))
kangaroo_dir = os.path.join(base_dir, "Kangaroo-256")
if os.path.isdir(kangaroo_dir):
    os.chdir(kangaroo_dir)

start_hex = "80000000000000000000000000000000000"
end_hex = "fffffffffffffffffffffffffffffffffff"
target_pubkey = "031f6a332d3c5c4f2de2378c012f429cd109ba07d69690c6c701b6bb87860d6640"

dp_bits = 26
max_runtime_sec = 6 * 3600

drive_dir = "/content/drive/MyDrive"
drive_work_file = os.path.join(drive_dir, "kangaroo_work.dat")
drive_victory_file = os.path.join(drive_dir, "FINAL_VICTORY.txt")
drive_found_file = os.path.join(drive_dir, "KEYFOUNDKEYFOUND.txt")
drive_output_file = os.path.join(drive_dir, "found_key.txt")

input_file = "puzzle140.txt"
found_file = "KEYFOUNDKEYFOUND.txt"
output_file = "found_key.txt"
victory_file = "FINAL_VICTORY.txt"
work_file = "kangaroo_work.dat"

backup_interval_sec = 180  # هر ۳ دقیقه یک بکاپ امن در Drive
sync_lock = threading.Lock()


def atomic_copy(src: str, dst: str) -> bool:
    if not os.path.exists(src) or os.path.getsize(src) == 0:
        return False
    dst_dir = os.path.dirname(os.path.abspath(dst))
    if dst_dir:
        os.makedirs(dst_dir, exist_ok=True)
    tmp_dst = f"{dst}.tmp.{os.getpid()}"
    lock_path = f"{os.path.abspath(src)}.lock"
    with open(lock_path, "w", encoding="utf-8") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            with open(src, "rb") as fsrc, open(tmp_dst, "wb") as fdst:
                shutil.copyfileobj(fsrc, fdst, length=1024 * 1024)
                fdst.flush()
                os.fsync(fdst.fileno())
            try:
                shutil.copystat(src, tmp_dst)
            except OSError:
                pass
            try:
                os.replace(tmp_dst, dst)
            except OSError:
                with open(tmp_dst, "rb") as ftmp, open(dst, "wb") as fdst:
                    shutil.copyfileobj(ftmp, fdst, length=1024 * 1024)
                    fdst.flush()
                    os.fsync(fdst.fileno())
                if os.path.exists(tmp_dst):
                    os.remove(tmp_dst)
            return True
        finally:
            if os.path.exists(tmp_dst):
                try:
                    os.remove(tmp_dst)
                except OSError:
                    pass
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


def sync_all_to_drive(prefix: str = "Drive Sync") -> None:
    if not os.path.isdir(drive_dir):
        return
    with sync_lock:
        if atomic_copy(work_file, drive_work_file):
            print(f"[{prefix}] Saved {work_file} -> {drive_work_file}", flush=True)
        for local_p, drive_p in [
            (victory_file, drive_victory_file),
            (found_file, drive_found_file),
            (output_file, drive_output_file),
        ]:
            atomic_copy(local_p, drive_p)


def sync_to_drive(stop_event: threading.Event) -> None:
    while not stop_event.wait(backup_interval_sec):
        try:
            sync_all_to_drive("Drive Sync")
        except Exception as e:
            print(f"[Drive Sync Warning] {e}", flush=True)


threads = os.cpu_count() or 2
binary_name = "./kangaroo-256" if os.path.exists("./kangaroo-256") else "./kangaroo"


def is_workfile_healthy(path: str) -> bool:
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return False
    if not os.path.exists(binary_name):
        return True
    try:
        res = subprocess.run(
            [binary_name, "-wcheck", path],
            capture_output=True,
            text=True,
            timeout=60,
        )
        return res.returncode == 0
    except Exception:
        return True


def print_workfile_info(path: str) -> None:
    if not os.path.exists(binary_name) or not os.path.exists(path):
        return
    try:
        res = subprocess.run(
            [binary_name, "-winfo", path],
            capture_output=True,
            text=True,
            timeout=60,
        )
        out = (res.stdout or res.stderr or "").strip()
        if res.returncode == 0 and out:
            print("[Workfile Info]", flush=True)
            for line in out.splitlines():
                if any(k in line for k in ("DP bits", "Count", "DP Count", "Kangaroos", "Start", "Stop")):
                    print(f"  {line.strip()}", flush=True)
        else:
            print(f"[Workfile Info Warning] rc={res.returncode} {out[:200]}", flush=True)
    except Exception as e:
        print(f"[Workfile Info Warning] {e}", flush=True)


# بارگذاری بکاپ قبلی از Drive (شامل DP و کانگوروهای ذخیره‌شده با -ws)
if os.path.exists(drive_work_file) and os.path.getsize(drive_work_file) > 0:
    if atomic_copy(drive_work_file, work_file):
        if is_workfile_healthy(work_file):
            print(f"[Drive Load] Loaded and verified {drive_work_file} -> ./{work_file}", flush=True)
            print_workfile_info(work_file)
        else:
            corrupt_bak = f"{work_file}.corrupt.{int(time.time())}"
            os.replace(work_file, corrupt_bak)
            print(f"[Drive Load Warning] Workfile failed -wcheck; moved to {corrupt_bak}", flush=True)

with open(input_file, "w", encoding="utf-8") as f:
    f.write(f"{start_hex}\n{end_hex}\n{target_pubkey}\n")

for old_file in [found_file, output_file]:
    if os.path.exists(old_file):
        os.remove(old_file)

cmd = [
    binary_name,
    "-gpu",
    "-t",
    str(threads),
    "-d",
    str(dp_bits),
    "-o",
    output_file,
    "-w",
    work_file,
    "-ws",
    "-wi",
    "120",
]
if os.path.exists(work_file) and os.path.getsize(work_file) > 0:
    cmd.extend(["-i", work_file])
cmd.append(input_file)

candidate_files = [found_file, output_file]
seen_contents = set()
last_print_time = 0.0
interval_sec = 15.0
start_time = time.time()


def check_found_files() -> bool:
    found_any = False
    for path in candidate_files:
        if os.path.exists(path) and os.path.getsize(path) > 0:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read().strip()
            if content and content not in seen_contents:
                seen_contents.add(content)
                found_any = True
                print(f"\n🎯 KEY FOUND ({path}):", flush=True)
                print(content, flush=True)
                with open(victory_file, "a", encoding="utf-8") as vf:
                    vf.write(f"\n--- {time.ctime()} [{path}] ---\n{content}\n")
                if os.path.isdir(drive_dir):
                    with sync_lock:
                        atomic_copy(path, os.path.join(drive_dir, os.path.basename(path)))
                        atomic_copy(victory_file, drive_victory_file)
    return found_any


stop_sync = threading.Event()
sync_thread = threading.Thread(target=sync_to_drive, args=(stop_sync,), daemon=True)
sync_thread.start()

process = subprocess.Popen(
    cmd,
    stdout=subprocess.PIPE,
    stderr=subprocess.STDOUT,
    text=True,
    bufsize=1,
)

sel = selectors.DefaultSelector()
if process.stdout is not None:
    sel.register(process.stdout, selectors.EVENT_READ)

try:
    while True:
        elapsed = time.time() - start_time
        if elapsed >= max_runtime_sec:
            print("\nReached 6-hour runtime limit.", flush=True)
            break

        events = sel.select(timeout=min(1.0, max_runtime_sec - elapsed))
        line = ""
        if events:
            line = process.stdout.readline() if process.stdout else ""
            if line:
                clean_line = line.strip()
                now = time.time()
                if clean_line and (now - last_print_time >= interval_sec):
                    print(clean_line, flush=True)
                    last_print_time = now

        if check_found_files():
            break

        if process.poll() is not None and not line:
            break

except KeyboardInterrupt:
    print("\nStopped.", flush=True)
finally:
    sel.close()
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
    check_found_files()
    stop_sync.set()
    sync_thread.join(timeout=5)
    try:
        sync_all_to_drive("Drive Final Sync")
    except Exception as e:
        print(f"[Drive Final Sync Warning] {e}", flush=True)
        
