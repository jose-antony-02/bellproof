# Use Bellproof on your phone

The laptop does the work (it runs Claude), so it must be on, awake, and have Bellproof open.

## At home

1. On the laptop, open Bellproof, press **Settings** at the top right, then **Phone**.
2. Press **Turn on** (with Tailscale installed it says **Turn on at home**).
3. Windows may ask if Python may use the network. That is this app. See below.
4. Scan the square code with your phone's camera and open the link.
5. Press **Pair this phone**. The code works once and dies after 5 minutes or 5 wrong tries.
6. Add it to your home screen:
   - Android, Chrome: menu, then **Add to home screen**.
   - iPhone, Safari: **Share**, then **Add to Home Screen**.

Next time: start Bellproof on the laptop, open **Settings**, **Phone**, press **Turn on**, and tap the icon. A paired phone stays paired for 30 days, as long as your laptop keeps the same address.

**What Windows asks**

- Windows calls it "Windows Security Alert" or "Do you want to allow public and private networks to access this app?".
- Allow it only for the kind of network your home Wi-Fi is set to. You can see that in Settings, Network & internet, Wi-Fi, your network's properties.
- "Private network" is the right setting for a home Wi-Fi.
- If you pressed Cancel, Windows blocks Python and does not ask again. Search Windows for "Allow an app through Windows Firewall" and tick Python there.
- Bellproof never changes these settings itself.

**Good to know**

- Turn it on only at home. On this way the page is not encrypted, so someone on the same Wi-Fi with the right tools could listen in.
- It is off again each time you close Bellproof.
- The router can give your laptop a new address. Then the old icon stops working: scan the code again.

## Away from home (free and private)

[Tailscale](https://tailscale.com) makes a private, encrypted line between your own devices. Its personal plan is free. You set it up yourself:

1. Install Tailscale on the laptop and on the phone.
2. Sign in to the same account on both.
3. In Bellproof open **Settings**, then **Phone**. Press **Turn on with Tailscale** and pair as above.

This address stays the same, so the home-screen icon keeps working. It works at home too.

Do not use Tailscale **Funnel**, and do not open a port on your router. Both would put the app on the public internet. Bellproof refuses visitors from public addresses, but that is only a safety net.

## If a phone is lost

Open **Settings**, then **Phone**, and press **Forget** beside it.
