# BIET FinAssist

College financial analytics project with a FastAPI backend, React web app, and Flutter Android app.

> You do not need a USB cable to use the installed APK. The phone and computer
> only need the same Wi-Fi network. The APK uses the Wi-Fi address of the
> computer to connect to the backend.

## Quick start: run the web frontend, backend, and Flutter app

Open three separate PowerShell terminals. These commands start the React
frontend, FastAPI backend, and Flutter app in Chrome. Keep each terminal open
while using its service.

### Terminal 1: backend

Use this host address when connecting from a phone on the same Wi-Fi:

```powershell
Set-Location "e:\Major Project\Phase 2\college-financial-rag-updated\college-financial-rag\backend"
.\venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### Terminal 2: React frontend

```powershell
Set-Location "e:\Major Project\Phase 2\college-financial-rag-updated\college-financial-rag\frontend"
npm run dev -- --host 127.0.0.1
```

Open the React site on the computer at <http://127.0.0.1:5173/>.

To open the React site from the Redmi phone's browser instead, use
`npm run dev -- --host 0.0.0.0` in Terminal 2 and visit
`http://<computer-IPv4>:5173/` on the phone. The computer and phone must be on
the same Wi-Fi; Windows Firewall may need to allow port 5173 on a Private
network. This is the React website, not the installed Flutter app.

### Terminal 3: Flutter app in Chrome

```powershell
$env:Path = "C:\src\flutter\bin;$env:Path"
Set-Location "e:\Major Project\Phase 2\college-financial-rag-updated\college-financial-rag\flutter_app"
flutter run -d chrome --web-port 8080
```

Flutter opens the app in Chrome. To stop any of these services, focus its
terminal and press **Ctrl+C**.

### Use the installed app on a Redmi phone

The Flutter app on the phone is separate from the Flutter app running in
Chrome. Connect the phone and computer to the same Wi-Fi, then follow the
phone setup below. The backend must be running in Terminal 1 with
`--host 0.0.0.0`; do not use `127.0.0.1` for phone access.
To run Flutter source directly on the phone instead of opening the installed
APK, follow **Optional: Deploy source changes with `flutter run`** below.

## Daily use: Run the Flutter APK on your phone

Every time you want to use the app:

### 1. Connect to the same network

Connect the Redmi phone and computer to the same Wi-Fi network. Avoid a guest
Wi-Fi network, which may block devices from connecting to each other. On the
phone, open **Settings → Wi-Fi** and confirm it is connected to that network.
On the computer, check the connected network and profile with:

```powershell
Get-NetConnectionProfile | Select-Object InterfaceAlias,Name,NetworkCategory
```

### 2. Start the backend

Open a new PowerShell terminal and run this command. Keep it open. The
`0.0.0.0` host setting is required so the phone can reach the backend:

```powershell
Set-Location "e:\Major Project\Phase 2\college-financial-rag-updated\college-financial-rag\backend"
.\venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Keep this terminal open while using the app.

### 3. Find the computer's Wi-Fi IP address

In another PowerShell terminal, run:

```powershell
Get-NetConnectionProfile | Select-Object InterfaceAlias,Name,NetworkCategory
ipconfig
```

Under the active **Wireless LAN adapter Wi-Fi**, copy its **IPv4 Address**.
Do not use the Default Gateway, an IPv6 address, or an address from a VPN or
virtual adapter. For example:

```text
192.168.1.3
```

The computer's address can change when it reconnects to Wi-Fi, so check it
again whenever the phone stops connecting.

### 4. Check the connection

In PowerShell, paste this and enter the Wi-Fi IPv4 Address from `ipconfig`
when prompted:

```powershell
$computerIp = Read-Host "Enter the computer Wi-Fi IPv4 address"
curl.exe "http://${computerIp}:8000/api/health"
```

It should return `{"status":"healthy"}`. Then open Chrome on the Redmi phone
and visit this URL, replacing the example IP with the same address:

```text
http://192.168.1.3:8000/api/health
```

If that returns `{"status":"healthy"}`, the phone can reach the backend. The
interactive API page is also available at
`http://192.168.1.3:8000/docs`.

If the Wi-Fi network is trusted (for example, your home network), set its
Windows network profile to **Private** in **Settings → Network & internet →
Wi-Fi → the connected network → Network profile type**. Do not change a public
or guest network to Private. If Windows Firewall still blocks the phone, use
the port 8000 firewall command in the troubleshooting section below.

### 5. Enter the server URL in the Flutter app

1. Open **BIET FinAssist** on the phone.
2. Tap **Configure server**.
3. Enter:

   ```text
   http://192.168.1.3:8000
   ```

4. Save it.
5. Sign in.

Replace `192.168.1.3` with the computer's current Wi-Fi IPv4 address. Do not
enter `localhost`, `127.0.0.1`, or `/api`.

- `localhost` means the phone, not the computer.
- The app automatically adds `/api`.
- Update the server IP whenever the Wi-Fi or computer IP changes.

The Flutter app includes dataset and audit-PDF uploads in **Reports**, filtered
financial report exports, and dataset/annual-budget selectors on the dashboard.
Open **Forecast** for annual budget planning: administrators can generate and
revise allocations, set department priorities, and approve budgets; HODs can
review their department allocation and submit a requirement for review.

### If the phone says "Cannot reach the server"

This usually means the Windows firewall is blocking port 8000 or the app is
still using an old server address.

1. Confirm this works on the computer:

   ```powershell
   $computerIp = Read-Host "Enter the computer Wi-Fi IPv4 address"
   curl.exe "http://${computerIp}:8000/api/health"
   ```

   It should return `{"status":"healthy"}`.

2. Open **PowerShell as Administrator** and run:

   ```powershell
   New-NetFirewallRule -DisplayName "BIET FinAssist Port 8000" `
     -Direction Inbound -Action Allow -Protocol TCP `
     -LocalPort 8000 -Profile Private
   ```

   ---

   ## Annual budget allocation

   After updating an existing installation, apply the additive database migration
   from the project root:

   ```powershell
   cd "e:\Major Project\Phase 2\college-financial-rag-updated\college-financial-rag\backend"
   .\venv\Scripts\python.exe -m alembic upgrade head
   ```

   In the React web app, sign in as an administrator and open **Forecasting**.
   Create a budget for a financial year, optionally set department priority
   weights, then generate recommendations. Review the historical evidence and
   forecasts, edit allocations with a reason, add departments if needed, and
   approve the budget. Approved allocation and total-budget changes are retained
   in the revision history. HODs can submit requirements for their assigned
   department; other non-admin roles have read-only budget access.

   Recommendations use existing transaction history and the forecasting service.
   They blend forecast (50%), latest historical expenditure (30%), historical
   annual average (20%), optionally blend the previous approved budget (15%) and
   submitted requirements (25%), and adjust for trend, recurring spending,
   utilisation, and management priority. If there is not enough evidence, the
   amount remains unallocated and the UI reports the data gap rather than
   inventing a share.

   Run the focused backend tests with:

   ```powershell
   cd "e:\Major Project\Phase 2\college-financial-rag-updated\college-financial-rag\backend"
   .\venv\Scripts\python.exe -m unittest tests.test_budget_allocation tests.test_budget_api tests.test_chat_query_engine
   ```

   Set the Windows Wi-Fi network profile to **Private**, not Public.

3. On the phone, open Chrome and test:

   ```text
   http://192.168.1.3:8000/docs
   ```

   Replace `192.168.1.3` with the computer's current Wi-Fi IPv4 address. This
   must open before the app can connect.

4. In the app, tap **Configure server** and enter exactly:

   ```text
   http://192.168.1.3:8000
   ```

   Replace the example IP with the computer's current Wi-Fi IPv4 address. Do
   not enter `localhost`, `127.0.0.1`, `10.0.2.2`, or `/api`.

## Demo login

| Role | Email | Password |
|---|---|---|
| Admin | `admin@college.edu` | `Admin@123` |
| Accounts staff | `accounts@college.edu` | `Accounts@123` |
| HOD | `hod.aiml@college.edu` | `Hod@123` |
| Principal | `principal@college.edu` | `Principal@123` |

---

## First-time setup

Run these steps only once when setting up the project.

### 1. Start the backend setup

```powershell
cd "e:\Major Project\Phase 2\college-financial-rag-updated\college-financial-rag\backend"

python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -m alembic upgrade head
python seed_data.py
```

If PowerShell blocks activation:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv\Scripts\Activate.ps1
```

Activation is optional. You can use the commands below directly:

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m alembic upgrade head
.\venv\Scripts\python.exe seed_data.py
```

### 2. Install Flutter dependencies

If `flutter` is not recognized, add it temporarily:

```powershell
$env:Path = "C:\src\flutter\bin;$env:Path"
```

Then:

```powershell
cd "e:\Major Project\Phase 2\college-financial-rag-updated\college-financial-rag\flutter_app"
flutter pub get
flutter analyze
flutter doctor
```

### 3. Build and install the APK

```powershell
cd "e:\Major Project\Phase 2\college-financial-rag-updated\college-financial-rag\flutter_app"
flutter build apk --debug
```

The APK will be created at:

```text
flutter_app\build\app\outputs\flutter-apk\app-debug.apk
```

Copy this APK to the phone and install it.

If installing through a USB-connected phone:

```powershell
adb install -r build\app\outputs\flutter-apk\app-debug.apk
```

---

## Optional: Deploy source changes with `flutter run`

This is for running the Flutter source directly on the phone. It requires
wireless ADB debugging, and it is not required to use the installed APK.

1. On the Android phone, enable **Developer options → Wireless debugging**.
2. Open **Pair device with pairing code** and note both values:

   ```text
   Pairing IP and port: 192.168.1.25:37291
   Pairing code:        123456
   ```

3. On the computer, pair once:

   ```powershell
   $adb = "E:\tools\android-sdk\platform-tools\adb.exe"
   & $adb pair 192.168.1.25:37291
   ```

   Enter the six-digit pairing code when prompted.

4. On the phone, note the **IP address and port** shown in the Wireless
   debugging screen. It is different from the pairing port.
5. Connect and verify:

   ```powershell
   & $adb connect 192.168.1.25:5555
   & $adb devices
   ```

6. Run the app:

   ```powershell
   $env:Path = "C:\src\flutter\bin;$env:Path"
   cd "e:\Major Project\Phase 2\college-financial-rag-updated\college-financial-rag\flutter_app"
   flutter devices
   flutter run -d 192.168.1.25:5555
   ```

If the connection port, pairing code, or phone IP is not shown, enable
Wireless debugging again and provide the values shown on the phone.

## Run Flutter in Chrome

Start the backend, then run:

```powershell
$env:Path = "C:\src\flutter\bin;$env:Path"
cd "e:\Major Project\Phase 2\college-financial-rag-updated\college-financial-rag\flutter_app"
flutter run -d chrome --web-port 8080
```

Use this server URL in Chrome:

```text
http://127.0.0.1:8000
```

---

## Windows Firewall

Run this if the phone cannot open the `/docs` page:

```powershell
New-NetFirewallRule -DisplayName "BIET FinAssist Port 8000" `
  -Direction Inbound -Action Allow -Protocol TCP `
  -LocalPort 8000 -Profile Private
```

---

## Cloud deployment: Vercel + Railway + Neon

Use Vercel for the React web app, Railway for the FastAPI service, and Neon
for PostgreSQL. The Flutter app can use the Railway API URL directly, so it
does not need to be on the same Wi-Fi network as your computer.

### 1. Create the Neon database

1. Create a Neon project and database.
2. Copy the pooled PostgreSQL connection string from **Connect**. Keep it
   private; it contains the database password.

### 2. Deploy the backend to Railway

1. Create a Railway project from this GitHub repository and set the service's
   **Root Directory** to `/backend`.
2. Set the **Pre-deploy Command** to:

   ```text
   alembic upgrade head
   ```

3. Set the **Start Command** to:

   ```text
   uvicorn app.main:app --host 0.0.0.0 --port $PORT
   ```

4. Create and attach a Railway volume mounted at `/data`.
5. Add these Railway variables:

   | Variable | Value |
   |---|---|
   | `DATABASE_URL` | Neon connection string |
   | `SECRET_KEY` | A newly generated, private random value |
   | `STORAGE_DIR` | `/data` |
   | `ENV` | `production` |
   | `RAILPACK_PYTHON_VERSION` | `3.11` |

   `GOOGLE_API_KEY` is optional; without it, the assistant uses its non-Gemini
   response modes. Do not run `seed_data.py` in production; it creates
   accounts with public demo passwords.

6. Generate a Railway public domain and verify
   `https://<your-backend-domain>/api/health` returns
   `{"status":"healthy"}`.

### 3. Deploy the web app to Vercel

1. Import the same repository into Vercel.
2. Set **Root Directory** to `frontend`; use the Vite preset, build command
   `npm run build`, and output directory `dist`.
3. Add this Vercel environment variable, replacing the host with your Railway
   domain:

   ```text
   VITE_API_BASE_URL=https://<your-backend-domain>/api
   ```

4. Deploy the project. Vercel needs this variable at build time; redeploy after
   changing it.

### 4. Allow the Vercel site and create an administrator

1. Copy your Vercel production URL and set Railway's `ALLOWED_ORIGINS` to a
   JSON array containing that exact origin, for example:

   ```text
   ["https://<your-vercel-project>.vercel.app"]
   ```

   Add any custom domain or Vercel preview origins that should access the API,
   then redeploy the backend.
2. Open a Railway shell for the backend service and run:

   ```text
   python create_admin.py
   ```

   The script prompts for the initial administrator credentials without
   printing the password. Use a unique password of at least 12 characters.
3. In the Flutter app, tap **Configure server** and enter the Railway domain
   without `/api`; the app adds that path automatically.

Never commit database URLs, API keys, or production secrets to this repository.
