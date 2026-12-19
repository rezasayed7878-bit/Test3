import os
import subprocess
import time

base_dir = os.path.dirname(os.path.abspath(__file__))
kangaroo_dir = os.path.join(base_dir, "Kangaroo-256-bit")
if os.path.isdir(kangaroo_dir):
    os.chdir(kangaroo_dir)

start_hex = "80000000000000000000000000000000000"
end_hex = "fffffffffffffffffffffffffffffffffff"
target_pubkey = "031f6a332d3c5c4f2de2378c012f429cd109ba07d69690c6c701b6bb87860d6640"

# تعداد بیت‌های DP را کوچک‌تر کنید تا نقاط بیشتری ذخیره شوند و رم بیشتر پر شود
# مقدار را با پایش مصرف رم در لاگ/سیستم تنظیم کنید تا پیش از ۶ ساعت پر نشود
dp_bits = 26
max_runtime_sec = 6 * 3600

input_file = "puzzle140.txt"
found_file = "KEYFOUNDKEYFOUND.txt"
output_file = "found_key.txt"
victory_file = "FINAL_VICTORY.txt"
work_file = "kangaroo_work.dat"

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
    "-w",
    work_file,
    "-wi",
    "120",
    input_file,
]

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
    return found_any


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
    
