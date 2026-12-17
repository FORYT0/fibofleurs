# Put FiboFLEURS on a real server (Oracle Cloud Always Free, about 45 minutes)

This runs your Python server 24/7 with HTTPS, nightly backups and automatic restarts, for USD 0/month.
Your website can stay on Vercel for now. It will talk to this server for orders and M-Pesa.

## Step 1. Create the free server
1. Sign up at https://signup.oraclecloud.com (needs a card for identity check; "Always Free" resources are not charged). Choose your home region carefully, it cannot be changed (Johannesburg is the closest to Nairobi).
2. Console > Compute > Instances > Create instance.
   - Image: **Ubuntu 22.04** (Canonical).
   - Shape: **VM.Standard.E2.1.Micro** (AMD, always free) or **VM.Standard.A1.Flex** with 1 OCPU / 6 GB (ARM, always free; may say "out of capacity", just retry later).
   - Networking: keep the defaults, make sure it has a **public IPv4 address**.
   - SSH keys: choose **Generate a key pair** and **download both keys**. Keep the private key safe (e.g. `C:\Users\User\.ssh\oracle.key`).
3. After it starts, note the **public IP** (say `129.151.10.20`).
4. Open the ports: Instance > Subnet > Security List > **Add ingress rules**: source `0.0.0.0/0`, TCP, destination ports `80` and `443` (two rules).

## Step 2. A name for the server (needed for HTTPS)
- Best: a subdomain of a domain you own, e.g. `api.yourdomain.co.ke` with an **A record** to the public IP.
- Free test option, no signup: use `129-151-10-20.sslip.io` (your IP with dashes). It gets a real certificate automatically.

## Step 3. Connect and install (PowerShell on your PC)
```powershell
icacls "C:\Users\User\.ssh\oracle.key" /inheritance:r /grant:r "$($env:USERNAME):(R)"
ssh -i "C:\Users\User\.ssh\oracle.key" ubuntu@129.151.10.20
```
Then, on the server:
```bash
sudo apt-get install -y git
git clone https://github.com/FORYT0/fibofleurs.git
cd fibofleurs
sudo bash deploy/oracle-setup.sh
```
(If the GitHub repo is private, make it public for the moment or use a personal access token in the clone URL. Never put keys in the repo.)

The script asks for your domain, your website address and an admin password (or generates one and shows it **once**). When it finishes open `https://YOUR-DOMAIN/api/health`. You should see `{"ok": true, ...}`.

## Step 4. Point the website at the server
Edit `config.js` in your project (the folder `C:\sheets\output`) so it says:
```js
window.FIBO_API = "https://YOUR-DOMAIN";
```
Then `git add . && git commit -m "Use live server" && git push`. Vercel redeploys, and the studio now saves real orders. Check `https://YOUR-DOMAIN/admin.html` (log in with the admin password) and place a test order.
Prefer to try before changing the live site? Open `https://fibofleur.vercel.app/?api=https://YOUR-DOMAIN` once. It uses the server for that visit only.

## Step 5. Real M-Pesa (when you are ready)
1. https://developer.safaricom.co.ke > create an app > get **Consumer Key/Secret**, your **Shortcode** and **Passkey** (sandbox first).
2. On the server: `sudo nano /etc/fibofleurs.env`, remove the `#` on the MPESA lines and fill them in (`MPESA_ENV=sandbox` first), save, then `sudo systemctl restart fibofleurs`.
3. `https://YOUR-DOMAIN/api/health` now says `"mpesa": true`. Pay a test order. It flips to **paid** only when Safaricom confirms the right amount, and the admin page shows the receipt number.
4. Going live: switch to `MPESA_ENV=production` with your live shortcode and passkey after Safaricom approves your Go-Live.
Note: customers pay **your** shortcode. Splitting money to florists is a business and legal decision, so talk to your accountant first.

## Day to day
| Task | Command (on the server) |
|---|---|
| See logs | `sudo journalctl -u fibofleurs -f` |
| Restart | `sudo systemctl restart fibofleurs` |
| Update after you push code | `cd ~/fibofleurs && git pull && sudo bash deploy/update.sh` |
| List backups | `ls /var/backups/fibofleurs` |
| Restore a backup | `sudo bash deploy/restore.sh /var/backups/fibofleurs/fibofleurs-YYYY-MM-DD.db` |
| Change admin password | `sudo nano /etc/fibofleurs.env` then restart |

Also set a free uptime alert at https://uptimerobot.com on `https://YOUR-DOMAIN/api/health`.
Copy a backup to your PC now and then (`scp -i oracle.key ubuntu@IP:/var/backups/fibofleurs/*.db .`). Oracle can reclaim idle free servers, so do not rely on one copy.

## What is protected
- Passwords and keys live only in `/etc/fibofleurs.env` (root-only), never in the repo.
- Orders: 8 per hour per connection; M-Pesa prompts: 3 per order; 10 wrong admin/shop passwords locks that IP for 15 minutes.
- M-Pesa callbacks carry a secret signature, so nobody can fake "paid".
- Only your website address may call the API from a browser (`ALLOWED_ORIGINS`).

## Before real customers
- Disable the `demo-` shops in the admin page and add real florists.
- Register with the Kenya Office of the Data Protection Commissioner and publish a privacy policy and terms.
- Vercel's free plan is non-commercial. Move the website to Vercel Pro, or serve it from this same server (it already serves the studio at `https://YOUR-DOMAIN/fibofleurs-studio.html`).
