from urllib.parse import urljoin

import requests
from markupsafe import Markup
from requests.adapters import HTTPAdapter
from requests.exceptions import HTTPError, RequestException
from urllib3.util import connection
from urllib3.connection import HTTPSConnection
from urllib3.connectionpool import HTTPSConnectionPool

from odoo import _, models
from odoo.addons.l10n_sa_edi.models.account_journal import ZATCA_API_URLS


ZATCA_HOST = "gw-fatoora.zatca.gov.sa"

# Temporary fallback obtained from a successful DNS-over-HTTPS lookup
# and tested for TCP/TLS reachability in this environment.
# If ZATCA changes its DNS records, this address must be refreshed.
ZATCA_FALLBACK_IPS = ("82.197.55.5",)


class FlousFlowHTTPSConnection(HTTPSConnection):
    """Connect to the ZATCA IP while retaining the original hostname for TLS SNI."""

    def _new_conn(self):
        if (self.host or "").lower() != ZATCA_HOST:
            return super()._new_conn()

        last_error = None

        # First try the normal operating-system resolver, in case DNS recovers.
        try:
            return connection.create_connection(
                (self.host, self.port),
                self.timeout,
                source_address=self.source_address,
                socket_options=self.socket_options,
            )
        except OSError as exc:
            last_error = exc

        # Fallback to the last verified ZATCA gateway address.
        for address in ZATCA_FALLBACK_IPS:
            try:
                return connection.create_connection(
                    (address, self.port),
                    self.timeout,
                    source_address=self.source_address,
                    socket_options=self.socket_options,
                )
            except OSError as exc:
                last_error = exc

        raise OSError(
            "Could not connect to ZATCA. DNS resolution failed and the "
            "configured fallback address was unreachable: %s" % last_error
        )


class FlousFlowHTTPSConnectionPool(HTTPSConnectionPool):
    ConnectionCls = FlousFlowHTTPSConnection


class FlousFlowHTTPAdapter(HTTPAdapter):
    def init_poolmanager(self, connections, maxsize, block=False, **pool_kwargs):
        super().init_poolmanager(
            connections, maxsize, block=block, **pool_kwargs
        )
        # Copy the mapping so this adapter does not mutate urllib3's global map.
        self.poolmanager.pool_classes_by_scheme = (
            self.poolmanager.pool_classes_by_scheme.copy()
        )
        self.poolmanager.pool_classes_by_scheme["https"] = (
            FlousFlowHTTPSConnectionPool
        )


def _new_session():
    session = requests.Session()
    adapter = FlousFlowHTTPAdapter(
        pool_connections=2,
        pool_maxsize=2,
        max_retries=0,
    )
    session.mount("https://%s/" % ZATCA_HOST, adapter)
    return session


class AccountJournal(models.Model):
    _inherit = "account.journal"

    def _l10n_sa_call_api(self, request_data, request_url, method):
        api_url = ZATCA_API_URLS[self.company_id.l10n_sa_api_mode]
        request_url = urljoin(api_url, request_url)
        request_response = None
        status_code = False

        try:
            with _new_session() as session:
                request_response = session.request(
                    method,
                    request_url,
                    data=request_data.get("body"),
                    headers={
                        **self._l10n_sa_api_headers(),
                        **(request_data.get("header") or {}),
                    },
                    timeout=30,
                )
            request_response.raise_for_status()

        except HTTPError as ex:
            request_response = ex.response
            status_code = (
                request_response.status_code if request_response is not None else False
            )
            if status_code not in {400, 409}:
                response_text = (
                    request_response.text if request_response is not None else str(ex)
                )
                return {
                    "error": (
                        Markup("<b>[%s]</b>") % status_code
                        + _("Server returned an unexpected error: %(error)s",
                            error=(response_text or str(ex)))
                    ),
                    "blocking_level": "warning",
                    "status_code": status_code,
                    "excepted": True,
                }

        except (RequestException, OSError, ValueError) as ex:
            return {
                "error": str(ex),
                "blocking_level": "warning",
                "excepted": True,
            }

        if request_response is None:
            return {
                "error": _("No response was received from ZATCA."),
                "blocking_level": "warning",
                "excepted": True,
            }

        if request_response.status_code == 303:
            return {
                "error": _("Clearance and reporting seem to have been mixed up. "),
                "blocking_level": "warning",
                "excepted": True,
            }

        try:
            response_data = request_response.json()
        except ValueError:
            return {
                "error": _("JSON response from ZATCA could not be decoded"),
                "blocking_level": "error",
            }

        response_data["status_code"] = request_response.status_code

        if status_code == 409:
            return response_data

        val_res = response_data.get("validationResults", {})
        if not request_response.ok and (
            val_res.get("errorMessages") or val_res.get("warningMessages")
        ):
            error = "" if not status_code else Markup("<b>[%s]</b>") % status_code
            if isinstance(response_data, dict) and val_res.get("errorMessages"):
                error += _("Invoice submission to ZATCA returned errors")
                return {
                    "error": error,
                    "json_errors": response_data,
                    "blocking_level": "error",
                }
            error += request_response.reason
            return {"error": error, "blocking_level": "error"}

        return response_data
