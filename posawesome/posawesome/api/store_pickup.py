"""Store pickup approval for POS invoices.

Off unless the invoice's POS Profile has ``posa_store_approval`` ticked.
When an invoice from such a profile has a stock line from a store other than
the profile's own warehouse, the invoice does not move stock itself. Instead
one Delivery Note is created per store: the profile's own store is delivered
at once, other stores wait for approval by the profile's Approver Roles.
Invoices whose lines are all from the profile's own store work as before.

No roles are hardcoded: every role list comes from POS Profile table fields.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, now_datetime, nowdate

PENDING = "Pending Approval"
APPROVED = "Approved"
REJECTED = "Rejected"
DELIVERED = "Delivered"


# ---------------------------------------------------------------- helpers


def _enabled_profile(pos_profile):
    if not pos_profile or not frappe.get_meta("POS Profile").has_field("posa_store_approval"):
        return None
    profile = frappe.get_cached_doc("POS Profile", pos_profile)
    return profile if cint(profile.get("posa_store_approval")) else None


def _roles(profile, fieldname):
    return {row.role for row in (profile.get(fieldname) or []) if row.get("role")}


def _user_has_any(roles):
    return bool(roles) and bool(roles.intersection(frappe.get_roles()))


def _is_stock_item(item_code):
    return cint(frappe.get_cached_value("Item", item_code, "is_stock_item"))


def _other_store_lines(doc, own_warehouse):
    return [
        row
        for row in doc.get("items") or []
        if row.get("warehouse") and row.warehouse != own_warehouse and _is_stock_item(row.item_code)
    ]


def _new_target(doctype):
    """A target doc that skips the mapper's create-permission check, so a cashier
    without Delivery Note rights can still trigger the pickup notes."""
    doc = frappe.new_doc(doctype)
    doc.flags.ignore_permissions = True
    return doc


def _pickup_status(invoice):
    rows = frappe.get_all(
        "Delivery Note",
        filters={"posa_pos_invoice": invoice, "is_return": 0, "docstatus": ["<", 2]},
        fields=["docstatus", "posa_pickup_state"],
    )
    if not rows:
        return ""
    if any(r.posa_pickup_state == REJECTED for r in rows):
        return "Rejected"
    done = len([r for r in rows if r.docstatus == 1])
    if done == len(rows):
        return "Collected"
    return "Partly Collected" if done else "Pending"


def update_invoice_status(invoice):
    if invoice and frappe.db.exists("Sales Invoice", invoice):
        frappe.db.set_value(
            "Sales Invoice", invoice, "posa_pickup_status", _pickup_status(invoice), update_modified=False
        )


# ------------------------------------------------------ Sales Invoice hooks


def si_before_validate(doc, method=None):
    if doc.doctype != "Sales Invoice" or not frappe.get_meta("Sales Invoice").has_field("posa_store_pickup"):
        return

    if doc.is_return:
        # A return follows its original invoice.
        if doc.return_against and cint(frappe.db.get_value("Sales Invoice", doc.return_against, "posa_store_pickup")):
            doc.posa_store_pickup = 1
            doc.update_stock = 0
        return

    profile = _enabled_profile(doc.pos_profile) if doc.is_pos else None
    if profile and _other_store_lines(doc, profile.warehouse):
        doc.posa_store_pickup = 1
        doc.update_stock = 0
    elif cint(doc.get("posa_store_pickup")):
        # No other-store line any more: back to the normal flow.
        doc.posa_store_pickup = 0
        doc.update_stock = 1


def si_on_submit(doc, method=None):
    if doc.doctype != "Sales Invoice" or not cint(doc.get("posa_store_pickup")) or doc.update_stock:
        return
    if doc.is_return:
        _process_return(doc)
        update_invoice_status(doc.return_against)
    else:
        _create_pickups(doc)
        update_invoice_status(doc.name)


def si_before_cancel(doc, method=None):
    if doc.doctype != "Sales Invoice" or not cint(doc.get("posa_store_pickup")):
        return
    notes = frappe.get_all(
        "Delivery Note",
        filters={"posa_pos_invoice": doc.name, "docstatus": ["<", 2]},
        fields=["name", "docstatus"],
        order_by="is_return desc",
    )
    for row in notes:
        if row.docstatus == 0:
            frappe.delete_doc("Delivery Note", row.name, ignore_permissions=True)
        else:
            dn = frappe.get_doc("Delivery Note", row.name)
            dn.flags.ignore_permissions = True
            dn.cancel()


def _create_pickups(doc):
    from erpnext.accounts.doctype.sales_invoice.sales_invoice import make_delivery_note

    own = frappe.db.get_value("POS Profile", doc.pos_profile, "warehouse")
    stores = []
    for row in doc.items:
        if row.warehouse and row.warehouse not in stores and _is_stock_item(row.item_code):
            stores.append(row.warehouse)

    for store in stores:
        dn = make_delivery_note(doc.name, target_doc=_new_target("Delivery Note"))
        dn.set("items", [i for i in dn.items if i.warehouse == store and _is_stock_item(i.item_code)])
        if not dn.items:
            continue
        dn.set_warehouse = store
        dn.posa_pos_invoice = doc.name
        dn.posa_pickup_state = DELIVERED if store == own else PENDING
        dn.run_method("calculate_taxes_and_totals")
        dn.flags.ignore_permissions = True
        dn.insert()
        if store == own:
            dn.flags.posa_pickup_ok = True
            dn.submit()


def _process_return(doc):
    """Shrink pending pickups first; return the rest from delivered notes."""
    to_return = {}
    for row in doc.items:
        left = abs(flt(row.qty))
        if not row.get("sales_invoice_item") or not left:
            continue
        lines = frappe.get_all(
            "Delivery Note Item",
            filters={"si_detail": row.sales_invoice_item, "docstatus": ["<", 2]},
            fields=["name", "parent", "qty", "docstatus"],
            order_by="docstatus asc",
        )
        for line in lines:
            if left <= 0:
                break
            if cint(frappe.db.get_value("Delivery Note", line.parent, "is_return")):
                continue
            take = min(left, flt(line.qty))
            if line.docstatus == 0:
                _shrink_pending(line.parent, line.name, take)
            else:
                to_return.setdefault(line.parent, {})
                to_return[line.parent][line.name] = to_return[line.parent].get(line.name, 0) + take
            left -= take

    for dn_name, lines in to_return.items():
        source = frappe.get_doc("Delivery Note", dn_name)
        ret = frappe.copy_doc(source)
        ret.is_return = 1
        ret.return_against = source.name
        ret.posting_date = nowdate()
        ret.set_posting_time = 0
        keep = []
        for src_item, item in zip(source.items, ret.items):
            if src_item.name in lines:
                item.dn_detail = src_item.name
                item.qty = -flt(lines[src_item.name])
                item.stock_qty = flt(item.qty) * flt(item.conversion_factor or 1)
                keep.append(item)
        ret.set("items", keep)
        ret.posa_pos_invoice = doc.name
        ret.posa_pickup_state = DELIVERED
        for field in ("posa_pickup_action_by", "posa_pickup_action_on", "posa_reject_reason"):
            ret.set(field, None)
        ret.run_method("calculate_taxes_and_totals")
        ret.flags.ignore_permissions = True
        ret.flags.posa_pickup_ok = True
        ret.insert()
        ret.submit()


def _shrink_pending(dn_name, line_name, qty):
    dn = frappe.get_doc("Delivery Note", dn_name)
    keep = []
    for item in dn.items:
        if item.name == line_name:
            item.qty = flt(item.qty) - qty
            item.stock_qty = flt(item.qty) * flt(item.conversion_factor or 1)
            if item.qty > 0:
                keep.append(item)
        else:
            keep.append(item)
    if not keep:
        frappe.delete_doc("Delivery Note", dn.name, ignore_permissions=True)
        return
    dn.set("items", keep)
    dn.run_method("calculate_taxes_and_totals")
    dn.flags.ignore_permissions = True
    dn.save()


# ------------------------------------------------------ Delivery Note hooks


def dn_before_submit(doc, method=None):
    if doc.get("posa_pos_invoice") and not doc.flags.get("posa_pickup_ok"):
        frappe.throw(_("This pickup is submitted through Approve, not Submit."))


def dn_status_changed(doc, method=None):
    invoice = doc.get("posa_pos_invoice")
    if not invoice:
        return
    if doc.is_return:
        invoice = frappe.db.get_value("Sales Invoice", invoice, "return_against") or invoice
    update_invoice_status(invoice)


# ---------------------------------------------------------- approval API


def _load_pending(dn_name, allowed_states):
    dn = frappe.get_doc("Delivery Note", dn_name)
    if not dn.get("posa_pos_invoice") or dn.docstatus != 0 or dn.posa_pickup_state not in allowed_states:
        frappe.throw(_("This pickup cannot be changed in its current state."))
    invoice = frappe.get_doc("Sales Invoice", dn.posa_pos_invoice)
    profile = frappe.get_cached_doc("POS Profile", invoice.pos_profile) if invoice.pos_profile else None
    if not profile or not _user_has_any(_roles(profile, "posa_pickup_approver_roles")):
        frappe.throw(_("You are not allowed to approve pickups for this POS Profile."), frappe.PermissionError)
    return dn, invoice, profile


def _stamp(dn, state, reason=None):
    dn.posa_pickup_state = state
    dn.posa_pickup_action_by = frappe.session.user
    dn.posa_pickup_action_on = now_datetime()
    if reason is not None:
        dn.posa_reject_reason = reason


@frappe.whitelist()
def approve_pickup(delivery_note):
    dn, _invoice, _profile = _load_pending(delivery_note, (PENDING,))
    _stamp(dn, APPROVED, "")
    dn.flags.ignore_permissions = True
    dn.flags.posa_pickup_ok = True
    dn.submit()
    return dn.name


@frappe.whitelist()
def reject_pickup(delivery_note, reason):
    reason = (reason or "").strip()
    if not reason:
        frappe.throw(_("A reason is required to reject a pickup."))
    dn, invoice, profile = _load_pending(delivery_note, (PENDING,))
    _stamp(dn, REJECTED, reason)
    dn.flags.ignore_permissions = True
    dn.save()
    update_invoice_status(invoice.name)
    _notify_rejection(dn, invoice, profile, reason)
    return dn.name


@frappe.whitelist()
def resend_pickup(delivery_note):
    dn, invoice, _profile = _load_pending(delivery_note, (REJECTED,))
    _stamp(dn, PENDING, "")
    dn.flags.ignore_permissions = True
    dn.save()
    update_invoice_status(invoice.name)
    return dn.name


def _notify_rejection(dn, invoice, profile, reason):
    from frappe.desk.doctype.notification_log.notification_log import enqueue_create_notification

    users = {invoice.owner}
    alert_roles = _roles(profile, "posa_pickup_alert_roles")
    if alert_roles:
        users.update(
            frappe.get_all(
                "Has Role",
                filters={"role": ["in", list(alert_roles)], "parenttype": "User"},
                pluck="parent",
            )
        )
    users = [
        u for u in users if u and u not in ("Guest", "Administrator") and frappe.db.get_value("User", u, "enabled")
    ]
    if not users:
        return
    enqueue_create_notification(
        users,
        {
            "type": "Alert",
            "document_type": "Delivery Note",
            "document_name": dn.name,
            "subject": _("Pickup rejected at {0} for invoice {1}: {2}").format(
                dn.set_warehouse or "", invoice.name, reason
            ),
            "from_user": frappe.session.user,
        },
    )


@frappe.whitelist()
def can_approve_pickup(delivery_note):
    invoice = frappe.db.get_value("Delivery Note", delivery_note, "posa_pos_invoice")
    pos_profile = invoice and frappe.db.get_value("Sales Invoice", invoice, "pos_profile")
    if not pos_profile:
        return False
    profile = frappe.get_cached_doc("POS Profile", pos_profile)
    return _user_has_any(_roles(profile, "posa_pickup_approver_roles"))
