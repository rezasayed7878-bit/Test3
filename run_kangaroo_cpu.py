import os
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


def atomic_copy(src: str, dst: str) -> bool:
    if not os.path.exists(src) or os.path.getsize(src) == 0:
        return False
    dst_dir = os.path.dirname(os.path.abspath(dst))
    if dst_dir:
        os.makedirs(dst_dir, exist_ok=True)
    tmp_dst = dst + ".tmp"
    shutil.copy2(src, tmp_dst)
    os.replace(tmp_dst, dst)
    return True


def sync_to_drive(stop_event: threading.Event) -> None:
    while not stop_event.wait(backup_interval_sec):
        try:
            if not os.path.isdir(drive_dir):
                continue
            if atomic_copy(work_file, drive_work_file):
                print(f"[Drive Sync] Saved {work_file} -> {drive_work_file}", flush=True)
            for local_p, drive_p in [
                (victory_file, drive_victory_file),
                (found_file, drive_found_file),
                (output_file, drive_output_file),
            ]:
                atomic_copy(local_p, drive_p)
        except Exception as e:
            print(f"[Drive Sync Warning] {e}", flush=True)


# اگر در Drive فایل DP از قبل هست، اول کپی کن تا ادامه همان مسیر برود
if os.path.exists(drive_work_file) and os.path.getsize(drive_work_file) > 0:
    atomic_copy(drive_work_file, work_file)
    print(f"[Drive Load] Loaded existing {drive_work_file} -> ./{work_file}", flush=True)

with open(input_file, "w", encoding="utf-8") as f:
    f.write(f"{start_hex}\n{end_hex}\n{target_pubkey}\n")

for old_file in [found_file, output_file]:
    if os.path.exists(old_file):
        os.remove(old_file)

threads = os.cpu_count() or 2
binary_name = "./kangaroo-256" if os.path.exists("./kangaroo-256") else "./kangaroo"

cmd = [
    binary_name,
    "-gpu",
    "-t",
    str(threads),
    "-d",
    str(dp_bits),
    "-o",
    output_file,
    "-ws",
    "-w",
    work_file,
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

try:
    while True:
        if time.time() - start_time >= max_runtime_sec:
            print("\nReached 6-hour runtime limit.", flush=True)
            break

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
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
    check_found_files()
    stop_sync.set()
    sync_thread.join(timeout=5)
    if os.path.isdir(drive_dir):
        try:
            if atomic_copy(work_file, drive_work_file):
                print(f"[Drive Final Sync] Saved {drive_work_file}", flush=True)
            for local_p, drive_p in [
                (victory_file, drive_victory_file),
                (found_file, drive_found_file),
                (output_file, drive_output_file),
            ]:
                atomic_copy(local_p, drive_p)
        except Exception as e:
            print(f"[Drive Final Sync Warning] {e}", flush=True)
            
