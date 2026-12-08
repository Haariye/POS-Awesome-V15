"""POS Profile field: allowed pickup store types (Warehouse Type).

Empty = all stores of the company (previous behaviour).
"""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def get_fields():
    return {
        "POS Profile": [
            {
                "fieldname": "posa_pickup_warehouse_types",
                "label": "Pickup Store Types",
                "fieldtype": "Table MultiSelect",
                "options": "POSA Pickup Warehouse Type",
                "insert_after": "posa_line_warehouse_roles",
                "depends_on": "posa_allow_line_warehouse",
                "description": "Only stores of these Warehouse Types show in the pickup list. Empty = all stores.",
            },
        ],
    }


def execute():
    frappe.reload_doc("posawesome", "doctype", "posa_pickup_warehouse_type")
    create_custom_fields(get_fields(), ignore_validate=True)
