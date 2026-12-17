# FiboFLEURS partner outreach

*All 12 leads are unverified. Confirm each site or account and the contact before messaging.*

## 1. WhatsApp / DM message (Track 2 and website shops)
Hi {name}, I'm {you} from FiboFLEURS. We built a free bouquet designer where customers build their bouquet in aerial view with real flower photos, then pick a florist to make it.
Customers who design with us arrive with the exact stem list and a picture, so no back-and-forth and fewer "can I get something like this?" chats.
You only pay when an order comes through: {X}% of the order (no setup fee, no monthly fee).
Can I show you a 2-minute demo with your own prices loaded?

## 2. What a shop must supply (becomes a `shops.json` record)
| Field | Example |
|---|---|
| id / name | `purpink` / Purpink Gifts |
| area + delivery fee per zone | Kilimani 0, Westlands 250, CBD 300 |
| WhatsApp number | 2547XXXXXXXX |
| per-stem price + in_stock for each of the 38 SKUs | `FF-ROS-001: {price: 180, in_stock: true}` |
| commission % agreed | 10 |
| logo (1 letter works at first) | P |

Shortcut: send them the stem list (`inventory.json`) as a sheet; they fill in a price and Y/N per stem.

## 3. How each track goes live
- **Track 1 (website):** one line on their site, placed before `</body>`:
  `<script src="https://YOUR-HOST/fibofleurs-embed.js" data-shop="their-shop-id"></script>`
  A floating "Design your bouquet" button opens the studio locked to their shop (their prices only, then straight to WhatsApp / M-Pesa).
- **Track 2 (Instagram):** put this link in their bio: `https://YOUR-HOST/fibofleurs-studio.html?shop=their-shop-id`
  The order lands in their WhatsApp with the stem list.

## 4. Before the first real partner
1. Host the `output` folder on HTTPS (Netlify / Cloudflare Pages / GitHub Pages work), then replace `YOUR-HOST`.
2. Replace the demo shops with real records and delete the `demo-` ones.
3. Real M-Pesa STK Push needs a Daraja backend (and a Safaricom shortcode); today it is a stub.
4. Billing: the orders log only exists in the customer's browser. You need a server endpoint to record orders for commission invoicing.
5. Agree on what counts as a "converted order" (WhatsApp handoff is hard to track; M-Pesa or a confirm link is better).
