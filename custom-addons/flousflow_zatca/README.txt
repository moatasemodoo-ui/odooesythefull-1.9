Version 19.0.1.0.1

Fixes DoH bootstrap: Cloudflare DoH is reached through its anycast IPs 1.1.1.1 / 1.0.0.1, while TLS SNI and certificate validation retain cloudflare-dns.com. ZATCA is resolved via DoH and its original hostname is retained for TLS verification. Certificate verification remains enabled.

Replace the old addon folder with this one, restart Odoo, update Apps list, then upgrade the addon. Do not press Onboard until a separate connectivity test passes. Syntax has been checked; live Odoo connectivity still needs testing.
