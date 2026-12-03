[← Docs index](../index.md)

# Tailscale

[Tailscale](https://tailscale.com) puts the phone and the Hermes machine on one private network (a tailnet), so the
phone reaches Izmir from anywhere, and only your tailnet can reach it. Content is then encrypted three times:
Tailscale's tunnel, HTTPS, and Izmir's end-to-end encryption.

1. Create a Tailscale account. Install the Tailscale app on the phone, sign in, and turn the VPN on.
2. Install Tailscale where Hermes runs (inside the VM, if there is one), and sign in to the same account:
   - Linux: install it as [tailscale.com/download/linux](https://tailscale.com/download/linux) shows, then, as an
     administrator, `tailscale up --hostname=my-hermes`, and open the login link it prints.
   - macOS or Windows: install the app from [tailscale.com/download](https://tailscale.com/download).
3. On the same machine, as an administrator:

   ```
   tailscale serve --bg --tcp=8790 tcp://127.0.0.1:8790
   ```

4. Run `hermes izmir setup`:
   - Route: choose **1**
   - Address: enter `my-hermes:8790` (the machine's Tailscale name)
   - Profiles: choose the profiles to serve
5. Run `hermes gateway restart`, then `hermes izmir pair`, and scan the QR in the app.

To check: turn Wi-Fi off on the phone, keep Tailscale on, and open this Hermes in the app.

[← Docs index](../index.md)
