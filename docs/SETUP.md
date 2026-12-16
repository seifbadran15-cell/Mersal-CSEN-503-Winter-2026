# Setup and running — step by step

## 1. Install (once, on the laptop that will be the server)

1. Install **Python 3.10 or newer** from python.org. On Windows, tick **"Add python.exe to PATH"** in the installer.
   Check in a terminal: `python --version`
2. Open a terminal **in the project folder** (in VS Code: *Terminal → New Terminal*).
3. (Recommended) create a virtual environment so the packages stay inside the project:
   ```
   python -m venv .venv
   .venv\Scripts\activate          # Windows
   source .venv/bin/activate       # Mac / Linux
   ```
4. Install the packages:
   ```
   pip install -r requirements.txt
   ```

## 2. Network

1. Turn on a **phone hotspot** (or a small router). Do **not** use university Wi-Fi — it blocks devices from reaching each other.
2. Connect the laptop and all phones to it.
3. Windows: when Windows asks whether Python may use the network, choose **Private networks → Allow**. If you missed it: *Settings → Network → (your hotspot) → Network profile: Private*, then *Windows Defender Firewall → Allow an app → Python*.

## 3. Run

```
python -m server            (or double-click start-server.bat on Windows)
```

The terminal prints the address (e.g. `http://192.168.43.20:3000`) and a QR code.
Each phone: scan the QR code or type the address → **Create account** → chat.
The laptop browser: open `http://<address>/dashboard` for live metrics.

Stop the server with `Ctrl+C`. Data is kept in `mersal.db`; delete that file to start fresh.

## 4. Tests and benchmarks

```
python -m pytest                                   # 36 automatic tests
python bench/load_test.py protocols --count 200    # server must be running
python bench/load_test.py groups --sizes 2 5 20 50 --repeats 20
python bench/load_test.py connections --sizes 10 50 100 --count 50
```

Results are saved as CSV in `bench/results/`. Phone-to-phone tests: in the app, *Settings → Latency test* (needs a second phone online). Results also appear on `/dashboard`.

## 5. Troubleshooting

| Problem | Fix |
|---|---|
| Phone can't open the address | Firewall (step 2.3), or the phone is not on the same hotspot. |
| `python` is not recognised | Reinstall Python with "Add to PATH", or use `py` instead of `python` on Windows. |
| `ModuleNotFoundError` | Run `pip install -r requirements.txt` (with the virtual environment activated). |
| Address changed | Hotspots can give a new IP; read the new one from the terminal / QR code. |
| Port already in use | Another server is running. Close it, or start with `set PORT=4000` (Windows) / `PORT=4000 python -m server`. |
| Phone shows an old version of the app | Pull to refresh; the server already sends `Cache-Control: no-cache`. |
| Stuck on "Connecting…" | Check the server terminal for errors; check the phone is still on the hotspot. |
