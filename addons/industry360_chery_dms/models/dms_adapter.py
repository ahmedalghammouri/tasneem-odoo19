"""Chery DMS adapter: deliberately not implemented.

No endpoint, path, field name or authentication scheme is known yet. Every method raises
DmsNotConfigured and makes no network call. Nothing schedules these methods (no ir.cron).
See docs/DMS_INTEGRATION_PENDING.md for what is needed before building the connector.
"""
from odoo.exceptions import UserError


class DmsNotConfigured(UserError):
    """Raised by every adapter method until the Chery DMS specification is available."""


class CheryDmsAdapter:

    def __init__(self, env):
        self.env = env

    def _not_configured(self, operation):
        raise DmsNotConfigured(self.env._(
            'DMS integration not configured: waiting for Chery DMS specification (%s).', operation))

    def fetch_vehicles(self, **kwargs):
        """Would read vehicles (VINs) from the DMS. Not implemented."""
        self._not_configured('fetch vehicles')

    def push_sale(self, sale_order, **kwargs):
        """Would send a sale to the DMS. Not implemented."""
        self._not_configured('push sale')

    def fetch_status(self, reference, **kwargs):
        """Would read the status of a DMS record. Not implemented."""
        self._not_configured('fetch status')
