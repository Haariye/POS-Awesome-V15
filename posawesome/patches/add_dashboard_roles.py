"""Optional POS Profile role list that limits the POS dashboard.

Empty means no extra limit (default), so existing sites are unaffected.
"""

from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def get_fields():
    return {
        "POS Profile": [
            {
                "fieldname": "posa_dashboard_roles",
                "label": "Dashboard Roles",
                "fieldtype": "Table MultiSelect",
                "options": "Has Role",
                "insert_after": "posa_pickup_alert_roles",
                "description": "Only these roles can open the POS dashboard. Empty = no extra limit.",
            }
        ]
    }


def execute():
    create_custom_fields(get_fields(), update=True)
