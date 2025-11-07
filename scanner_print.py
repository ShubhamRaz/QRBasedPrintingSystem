# scanner_print.py
import time
import requests
import cv2
from pyzbar import pyzbar
from config import CAMERA_DEVICE_INDEX, PRINTER_NAME
import subprocess

# URL of the Flask server running on the same machine
FLASK_BASE = "http://localhost:5000"

# keep track of last seen token to avoid duplicate processing
last_seen = None
last_seen_time = 0

#After the Flask server is running, you can use this function to fetch the job and print it.

# def fetch_job_and_print(token):
#     """
#     Ask Flask for the job filepath (by token), then print it using lp.
#     Returns True on success, False otherwise.
#     """
#     try:
#         r = requests.get(f"{FLASK_BASE}/file_by_token/{token}", timeout=5)
#     except Exception as e:
#         print("[ERROR] Could not contact server:", e)
#         return False

#     if r.status_code != 200:
#         print(f"[INFO] Server rejected token {token}: {r.status_code} {r.text}")
#         return False

#     data = r.json()
#     filepath = data.get("filepath")
#     if not filepath:
#         print("[ERROR] No filepath returned by server")
#         return False

#     # Print via CUPS (lp). If PRINTER_NAME is set, use it.
#     try:
#         if PRINTER_NAME:
#             cmd = ["lp", "-d", PRINTER_NAME, filepath]
#         else:
#             cmd = ["lp", filepath]
#         print("[INFO] Printing:", " ".join(cmd))
#         subprocess.run(cmd, check=True)
#         # inform server that job was printed
#         try:
#             requests.post(f"{FLASK_BASE}/mark_printed/{token}", timeout=3)
#         except Exception as e:
#             print("[WARN] Mark printed request failed:", e)
#         print("[OK] Printed and marked:", token)
#         return True
#     except subprocess.CalledProcessError as e:
#         print("[ERROR] Print command failed:", e)
#         return False
#     except FileNotFoundError:
#         print("[ERROR] 'lp' command not found. Install CUPS or adjust printing command.")
#         return False


# This function is used to fetch the job and simulate printing by copying the file to a printed directory.
# It then notifies the Flask server that the job was printed.
# This is useful for testing without needing an actual printer setup.
# It assumes the Flask server is running and accessible at the specified FLASK_BASE URL.
def fetch_job_and_print(token):
    """
    Simulate printing: fetch file path and print settings from Flask server,
    copy the file(s) to ./printed/, then call the Flask endpoint to mark the job printed.
    Handles both single files and batch jobs with multiple files.
    Returns True on success, False on failure.
    """
    try:
        r = requests.get(f"{FLASK_BASE}/file_by_token/{token}", timeout=5)
    except Exception as e:
        print("[ERROR] Could not contact server:", e)
        return False

    if r.status_code != 200:
        print(f"[INFO] Server rejected token {token}: {r.status_code} {r.text}")
        return False

    data = r.json()
    is_batch = data.get("is_batch", False)
    
    # Handle batch jobs with multiple files
    if is_batch:
        filepaths = data.get("filepaths", [])
        if not filepaths:
            print("[ERROR] No filepaths returned by server for batch job")
            return False
        
        print(f"[INFO] Batch job detected: {len(filepaths)} files to print")
        
        # Process each file in the batch
        all_success = True
        for idx, filepath in enumerate(filepaths, 1):
            print(f"[INFO] Processing file {idx}/{len(filepaths)}: {os.path.basename(filepath)}")
            
            # Simulate printing by copying file to printed/ folder
            try:
                import shutil, os
                printed_dir = os.path.join(os.path.dirname(filepath), "..", "printed")
                # Normalize and ensure absolute path
                printed_dir = os.path.abspath(printed_dir)
                os.makedirs(printed_dir, exist_ok=True)
                dst = os.path.join(printed_dir, os.path.basename(filepath))
                shutil.copy2(filepath, dst)
                print(f"[OK] Simulated print: copied to {dst}")
            except Exception as e:
                print(f"[ERROR] Failed to simulate print (copy) for file {idx}:", e)
                all_success = False
        
        if not all_success:
            print("[WARN] Some files in batch failed to print")
            return False
            
    else:
        # Handle single file job
        filepath = data.get("filepath")
        if not filepath:
            print("[ERROR] No filepath returned by server")
            return False

        # Get print settings
        color_mode = data.get("color_mode", "bw")
        double_sided = data.get("double_sided", False)
        copies = data.get("copies", 1)
        page_range = data.get("page_range", "all")

        print(f"[INFO] Print settings: {color_mode}, {'double-sided' if double_sided else 'single-sided'}, {copies} copies, pages: {page_range}")

        # Simulate printing by copying file to printed/ folder
        try:
            import shutil, os
            printed_dir = os.path.join(os.path.dirname(filepath), "..", "printed")
            # Normalize and ensure absolute path
            printed_dir = os.path.abspath(printed_dir)
            os.makedirs(printed_dir, exist_ok=True)
            dst = os.path.join(printed_dir, os.path.basename(filepath))
            shutil.copy2(filepath, dst)
            print("[OK] Simulated print: copied to", dst)
            print(f"[INFO] Would print {copies} copies in {color_mode} mode")
        except Exception as e:
            print("[ERROR] Failed to simulate print (copy):", e)
            return False

    # Notify the server that the job was printed
    try:
        resp = requests.post(f"{FLASK_BASE}/mark_printed/{token}", timeout=3)
        if resp.status_code == 200:
            print("[OK] Server marked job printed for token:", token)
        else:
            print("[WARN] Server mark_printed returned:", resp.status_code, resp.text)
        return True
    except Exception as e:
        print("[WARN] Mark printed request failed, but file(s) copied:", e)
        return True

def scan_loop():
    global last_seen, last_seen_time
    print("[INFO] Starting camera scan on device index:", CAMERA_DEVICE_INDEX)
    cap = cv2.VideoCapture(CAMERA_DEVICE_INDEX)
    if not cap.isOpened():
        print("[ERROR] Cannot open camera. Check camera index or permissions.")
        return

    cooldown = 3.0  # seconds to ignore the same token after successful processing
    while True:
        ret, frame = cap.read()
        if not ret:
            # short sleep to avoid busy loop when camera frames are not ready
            time.sleep(0.1)
            continue

        barcodes = pyzbar.decode(frame)
        for b in barcodes:
            try:
                token = b.data.decode('utf-8').strip()
            except Exception:
                continue

            now = time.time()
            # skip if same token processed recently
            if last_seen is not None and token == last_seen and (now - last_seen_time) < cooldown:
                # already processed recently
                continue

            print("[DETECTED] token:", token)
            ok = fetch_job_and_print(token)
            if ok:
                last_seen = token
                last_seen_time = now
            else:
                print("[INFO] Token processing failed or was rejected by server:", token)

        # small delay to reduce CPU usage
        time.sleep(0.1)

if __name__ == "__main__":
    try:
        last_seen = None
        last_seen_time = 0
        scan_loop()
    except KeyboardInterrupt:
        print("\n[INFO] Scanner stopped by user")
