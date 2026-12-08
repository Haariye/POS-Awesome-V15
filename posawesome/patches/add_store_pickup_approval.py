"""Fields for per-line pickup store and store pickup approval.

Everything is off by default and only acts for POS Profiles that enable it.
Role lists are table fields on POS Profile; no role is hardcoded.
"""

from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def get_fields():
    return {
        "POS Profile": [
            {
                "fieldname": "posa_allow_line_warehouse",
                "label": "Allow Pickup Store per Item",
                "fieldtype": "Check",
                "default": "0",
                "insert_after": "warehouse",
                "description": "Users with the roles below can choose a different store for each item line in POS.",
            },
            {
                "fieldname": "posa_line_warehouse_roles",
                "label": "Pickup Store Roles",
                "fieldtype": "Table MultiSelect",
                "options": "Has Role",
                "insert_after": "posa_allow_line_warehouse",
                "depends_on": "posa_allow_line_warehouse",
                "description": "Empty = nobody.",
            },
            {
                "fieldname": "posa_store_approval",
                "label": "Store Pickup Approval",
                "fieldtype": "Check",
                "default": "0",
                "insert_after": "posa_line_warehouse_roles",
                "description": "Invoices with items from another store create Delivery Notes: own store delivered at once, other stores wait for approval. Invoices with only own-store items work as before.",
            },
            {
                "fieldname": "posa_pickup_approver_roles",
                "label": "Pickup Approver Roles",
                "fieldtype": "Table MultiSelect",
                "options": "Has Role",
                "insert_after": "posa_store_approval",
                "depends_on": "posa_store_approval",
                "description": "Who can approve or reject pickups. Empty = nobody.",
            },
            {
                "fieldname": "posa_pickup_alert_roles",
                "label": "Pickup Rejection Alert Roles",
                "fieldtype": "Table MultiSelect",
                "options": "Has Role",
                "insert_after": "posa_pickup_approver_roles",
                "depends_on": "posa_store_approval",
                "description": "Notified when a pickup is rejected (the cashier is always notified).",
            },
        ],
        "Sales Invoice": [
            {
                "fieldname": "posa_store_pickup",
                "label": "Store Pickup",
                "fieldtype": "Check",
                "insert_after": "pos_profile",
                "read_only": 1,
                "no_copy": 1,
                "print_hide": 1,
                "depends_on": "posa_store_pickup",
            },
            {
                "fieldname": "posa_pickup_status",
                "label": "Pickup Status",
                "fieldtype": "Select",
                "options": "\nPending\nPartly Collected\nCollected\nRejected",
                "insert_after": "posa_store_pickup",
                "read_only": 1,
                "no_copy": 1,
                "allow_on_submit": 1,
                "print_hide": 1,
                "in_standard_filter": 1,
                "depends_on": "posa_store_pickup",
            },
        ],
        "Delivery Note": [
            {
                "fieldname": "posa_pos_invoice",
                "label": "POS Invoice",
                "fieldtype": "Link",
                "options": "Sales Invoice",
                "insert_after": "customer",
                "read_only": 1,
                "no_copy": 1,
                "in_standard_filter": 1,
                "in_list_view": 1,
                "search_index": 1,
            },
            {
                "fieldname": "posa_pickup_state",
                "label": "Pickup State",
                "fieldtype": "Select",
                "options": "\nPending Approval\nApproved\nRejected\nDelivered",
                "insert_after": "posa_pos_invoice",
                "read_only": 1,
                "no_copy": 1,
                "allow_on_submit": 1,
                "in_standard_filter": 1,
                "in_list_view": 1,
                "depends_on": "posa_pos_invoice",
            },
            {
                "fieldname": "posa_reject_reason",
                "label": "Reject Reason",
                "fieldtype": "Small Text",
                "insert_after": "posa_pickup_state",
                "read_only": 1,
                "no_copy": 1,
                "depends_on": "posa_reject_reason",
            },
            {
                "fieldname": "posa_pickup_action_by",
                "label": "Pickup Action By",
                "fieldtype": "Link",
                "options": "User",
                "insert_after": "posa_reject_reason",
                "read_only": 1,
                "no_copy": 1,
                "allow_on_submit": 1,
                "depends_on": "posa_pickup_action_by",
            },
            {
                "fieldname": "posa_pickup_action_on",
                "label": "Pickup Action On",
                "fieldtype": "Datetime",
                "insert_after": "posa_pickup_action_by",
                "read_only": 1,
                "no_copy": 1,
                "allow_on_submit": 1,
                "depends_on": "posa_pickup_action_on",
            },
        ],
    }


def execute():
    create_custom_fields(get_fields(), update=True)
