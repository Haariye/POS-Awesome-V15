import frappe
from frappe import _
from frappe.utils import flt
from posawesome.posawesome.api.item_processing.barcode import _parse_scale_barcode_data


@frappe.whitelist()
def update_price_list_rate(item_code, price_list, rate, uom=None):
    """Create or update Item Price for the given item and price list."""
    if not item_code or not price_list:
        frappe.throw(_("Item Code and Price List are required"))

    rate = flt(rate)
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

    frappe.db.commit()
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
