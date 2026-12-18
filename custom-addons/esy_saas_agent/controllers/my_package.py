# -*- coding: utf-8 -*-
"""«باقتي» — the tenant's own subscription page (owner order 2026-12-11).

Linked from the user menu (odoo_esy_brand replaces Odoo's account item
with «باقتي» pointing at the portal_url parameter; this module sets
that parameter to /my/package in tenant databases). Standalone HTML on
purpose: tenant databases vary in installed apps, this page must work
in all of them with no template dependency.
"""
import html

from odoo import http
from odoo.http import request

PLAN_NAMES = {
    "basic": "الأساسية",
    "commercial": "التجارية",
    "full": "الشاملة",
}
STATE_NAMES = {
    "trial": "فترة تجريبية",
    "active": "اشتراك فعّال",
    "suspended": "موقوف مؤقتًا",
    "expired": "منتهٍ",
}


class MyPackageController(http.Controller):

    @http.route("/my/package", type="http", auth="user", website=False)
    def my_package(self, **kwargs):
        guard = request.env["esy.saas.guard"]
        params = guard._params()
        if not params:
            body = self._page(
                "باقتي",
                "<p>هذه قاعدة بيانات محلية وليست اشتراكًا سحابيًا، "
                "فلا توجد باقة مرتبطة بها.</p>")
            return request.make_response(
                body, headers=[("Content-Type", "text/html; charset=utf-8")])

        status = guard._status()
        plan = PLAN_NAMES.get(params["plan"], params["plan"] or "—")
        state = STATE_NAMES.get(params["state"], params["state"] or "—")
        expiry = params["expiry"].isoformat() if params["expiry"] else "—"
        days_left = status.get("days_left")
        days_text = (
            f"{days_left} يومًا متبقيًا" if days_left is not None
            else "—")
        if status.get("mode") == "grace":
            days_text = (
                f"انتهى الاشتراك وأنت في فترة السماح "
                f"({params['grace_days']} أيام، للاطّلاع فقط)")
        max_users = params["max_users"]
        current_users = request.env["res.users"].sudo().search_count([
            ("active", "=", True),
            ("share", "=", False),
            ("login", "!=", params["provider_login"]),
        ])
        users_text = (
            f"{current_users} من {max_users}" if max_users
            else f"{current_users} (بلا حد)")

        rows = [
            ("الباقة", plan),
            ("الحالة", state),
            ("تاريخ الانتهاء", expiry),
            ("المتبقي", days_text),
            ("المستخدمون الداخليون", users_text),
        ]
        rows_html = "".join(
            f"<tr><th>{html.escape(k)}</th>"
            f"<td>{html.escape(str(v))}</td></tr>"
            for k, v in rows)
        body = self._page(
            "باقتي",
            f"<table>{rows_html}</table>"
            "<p>للتجديد أو الترقية أو أي استفسار عن اشتراكك، "
            "تواصل مع مزوّد الخدمة.</p>")
        return request.make_response(
            body, headers=[("Content-Type", "text/html; charset=utf-8")])

    def _page(self, title, content):
        return f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{html.escape(title)} | OdooESY</title>
<style>
body {{ font-family: sans-serif; background: #f9f9f9; color: #212529;
       margin: 0; padding: 24px; }}
.card {{ max-width: 560px; margin: 40px auto; background: #fff;
        border-radius: 12px; padding: 28px;
        box-shadow: 0 2px 12px rgba(0,0,0,.08); }}
h1 {{ color: #714b67; margin-top: 0; font-size: 24px; }}
table {{ width: 100%; border-collapse: collapse; margin: 16px 0; }}
th, td {{ padding: 10px 8px; border-bottom: 1px solid #eee;
         text-align: right; }}
th {{ color: #875a7b; width: 45%; }}
a.back {{ display: inline-block; margin-top: 16px; color: #fff;
         background: #714b67; padding: 8px 18px; border-radius: 8px;
         text-decoration: none; }}
</style>
</head>
<body>
<div class="card">
<h1>{html.escape(title)}</h1>
{content}
<a class="back" href="/odoo">عودة إلى النظام</a>
</div>
</body>
</html>"""
