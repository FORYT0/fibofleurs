# FiboFLEURS server - run and deploy

## Run on your PC (test it today)
1. Double-click `run-server.bat`, choose an admin password.
2. The first start prints a **portal key for each demo shop**. Copy one to test the shop portal.
3. Open `http://localhost:8000/fibofleurs-studio.html`. Design, order and see the order in `http://localhost:8000/admin.html`.
   Shops use `http://localhost:8000/portal.html?shop=<shop-id>` with their key.
4. Data lives in `data/` (SQLite database + proof pictures). Back this folder up.

## Your day-to-day flow
- Admin > "Add a partner shop" gives you the shop's portal link, key (shown once), website embed line and link-in-bio URL.
- The shop opens the portal, sets its price and stock for each stem, and confirms/delivers orders.
- You are owed the platform fee on orders marked **confirmed** or **delivered**. Admin > "Mark fees paid" settles them after the shop pays you.
- Delete the `demo-` shops (Disable them in admin) before real customers arrive.

## Put it on the internet
**Easiest path: see `deploy/DEPLOY-ORACLE.md`** (free Oracle server, HTTPS, backups, one command).

Other hosts:
The server is plain Python with no packages. Any host that runs Python and keeps a disk works: a small VPS (about USD 5 a month), Render or Railway with a persistent disk.
- Put it behind HTTPS (Caddy or the host's built-in HTTPS). Passwords and keys must never travel over plain HTTP.
- Set env vars: `ADMIN_PASSWORD`, `PUBLIC_URL=https://your-domain`, `PORT`.
- Upload the whole `output` folder (including `botanical-assets/hd` and `4k`).

## Real M-Pesa (Daraja STK Push)
1. Create an app on developer.safaricom.co.ke, then get the consumer key/secret, shortcode and passkey (sandbox first).
2. Set `MPESA_KEY`, `MPESA_SECRET`, `MPESA_SHORTCODE`, `MPESA_PASSKEY`, `MPESA_ENV=sandbox` (or `production`) and `PUBLIC_URL` (the callback needs a public HTTPS URL).
3. The STK Push is sent and the signed callback marks the order **paid** only for a successful payment of the right amount (receipt shown in admin). Customer money goes to **your** shortcode, not the shop's. Splitting payouts to shops is a business/legal decision (see below).

## Known limits (be honest with partners)
- Single server, SQLite; fine for a pilot of tens of shops, not thousands of orders per minute.
- Basic rate limiting is built in (orders, M-Pesa prompts, login attempts). There is no captcha yet.
- WhatsApp handoff cannot prove the shop actually fulfilled the order; that's why fees are billed only on shop-**confirmed** orders.
- Not yet built: customer accounts, shop logo upload, email/SMS notifications to shops, refunds, Kenya Data Protection Act registration, terms and privacy pages.
