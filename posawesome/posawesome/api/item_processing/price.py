import frappe
from frappe import _
from frappe.utils import cint, cstr, flt

from posawesome.posawesome.api.item_processing.barcode import _parse_scale_barcode_data
from posawesome.posawesome.api.pos_access import (
    get_authorized_pos_item,
    get_authorized_pos_profile,
    require_pos_profile_feature,
)


def _get_allowed_price_lists(profile, customer=None):
    allowed = {cstr(profile.get("selling_price_list")).strip()}
    customer = cstr(customer).strip()
    if customer:
        from posawesome.posawesome.api.customers import get_customer_groups

        customer_doc = frappe.get_doc("Customer", customer)
        customer_doc.check_permission("read")
        if cint(customer_doc.get("disabled")):
            frappe.throw(_("Customer {0} is disabled.").format(customer), frappe.PermissionError)

        allowed_groups = get_customer_groups(profile)
        if allowed_groups and customer_doc.get("customer_group") not in allowed_groups:
            frappe.throw(
                _("Customer {0} is not available in this POS Profile.").format(customer),
                frappe.PermissionError,
            )

        allowed.add(cstr(customer_doc.get("default_price_list")).strip())
        if customer_doc.get("customer_group"):
            allowed.add(
                cstr(
                    frappe.db.get_value(
                        "Customer Group",
                        customer_doc.get("customer_group"),
                        "default_price_list",
                    )
                ).strip()
            )
    allowed.discard("")
    return allowed


@frappe.whitelist()
def update_price_list_rate(item_code, price_list, rate, uom=None, pos_profile=None, customer=None):
    """Create or update Item Price for the given item and price list."""
    item_code = cstr(item_code).strip()
    price_list = cstr(price_list).strip()
    uom = cstr(uom).strip() or None
    if not item_code or not price_list:
        frappe.throw(_("Item Code and Price List are required"))

    profile = get_authorized_pos_profile(pos_profile)
    require_pos_profile_feature(
        profile,
        "posa_allow_price_list_rate_change",
        "Price List rate changes",
    )
    item_doc = get_authorized_pos_item(item_code, profile)

    valid_uoms = {cstr(item_doc.get("stock_uom")).strip()}
    valid_uoms.update(
        cstr(row.get("uom")).strip()
        for row in (item_doc.get("uoms") or [])
        if hasattr(row, "get") and row.get("uom")
    )
    valid_uoms.discard("")
    if uom and uom not in valid_uoms:
        frappe.throw(_("UOM {0} is not configured for Item {1}.").format(uom, item_code))

    allowed_price_lists = _get_allowed_price_lists(profile, customer=customer)
    if price_list not in allowed_price_lists:
        frappe.throw(
            _("Price List {0} is not available in this POS Profile.").format(price_list),
            frappe.PermissionError,
        )
    if not cint(frappe.db.get_value("Price List", price_list, "enabled")) or not cint(
        frappe.db.get_value("Price List", price_list, "selling")
    ):
        frappe.throw(_("Price List {0} is not an enabled selling Price List.").format(price_list))

    rate = flt(rate)
    if rate < 0:
        frappe.throw(_("Price List rate cannot be negative."))
    filters = {"item_code": item_code, "price_list": price_list}
    if uom:
        filters["uom"] = uom
    else:
        filters["uom"] = ["in", ["", None]]

    name = frappe.db.exists("Item Price", filters)
    if name:
        doc = frappe.get_doc("Item Price", name)
        doc.price_list_rate = rate
        doc.save(ignore_permissions=True)
    else:
        doc = frappe.get_doc(
            {
                "doctype": "Item Price",
                "item_code": item_code,
                "price_list": price_list,
                "uom": uom,
                "price_list_rate": rate,
                "selling": 1,
            }
        )
        doc.insert(ignore_permissions=True)

    return _("Item Price has been added or updated")


def _customer_price_rank(row_customer, customer=None, customer_group=None):
    """Priority: customer-specific (3) > customer group (2) > general (1).
    Rows for another customer/group return 0 and are ignored."""
    rc = (row_customer or "").strip()
    if not rc:
        return 1
    if customer and rc == customer:
        return 3
    if customer_group and rc == customer_group:
        return 2
    return 0


def _best_customer_rate(rows, customer=None, customer_group=None):
    best_rank, best_rate = -1, None
    for row in rows:
        rank = _customer_price_rank(row.get("customer"), customer, customer_group)
        if rank > best_rank:
            best_rank, best_rate = rank, row.get("price_list_rate")
    return best_rate if best_rank > 0 else None


@frappe.whitelist()
def get_price_for_uom(item_code, price_list, uom, customer=None):
    """Return the Item Price rate for an item, price list and UOM.

    Rows are chosen deterministically: customer-specific, then customer group,
    then general. Tries the exact UOM first; falls back to a price without a UOM.
    """
    if not (item_code and price_list):
        return None

    customer_group = ""
    if customer:
        customer_group = frappe.db.get_value("Customer", customer, "customer_group") or ""

    base = {"item_code": item_code, "price_list": price_list}
    fields = ["price_list_rate", "customer"]

    if uom:
        rows = frappe.get_all("Item Price", filters={**base, "uom": uom}, fields=fields)
        rate = _best_customer_rate(rows, customer, customer_group)
        if rate is not None:
            return rate

    rows = frappe.get_all("Item Price", filters={**base, "uom": ["in", ["", None]]}, fields=fields)
    return _best_customer_rate(rows, customer, customer_group)
