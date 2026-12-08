// Store pickup approval buttons. Shown only on Delivery Notes created from a
// POS invoice with store pickup; roles are checked on the server from the
// invoice's POS Profile (nothing hardcoded here).
frappe.ui.form.on("Delivery Note", {
	refresh(frm) {
		if (!frm.doc.posa_pos_invoice || frm.doc.docstatus !== 0 || frm.is_new()) return;
		const state = frm.doc.posa_pickup_state;
		if (state !== "Pending Approval" && state !== "Rejected") return;

		frm.disable_save();
		frm.page.clear_primary_action();
		frm.dashboard.set_headline_alert(
			state === "Rejected"
				? __("Pickup rejected: {0}", [frappe.utils.escape_html(frm.doc.posa_reject_reason || "")])
				: __("Waiting for store approval"),
			state === "Rejected" ? "red" : "orange",
		);

		frappe
			.call("posawesome.posawesome.api.store_pickup.can_approve_pickup", {
				delivery_note: frm.doc.name,
			})
			.then((r) => {
				if (!r.message) return;
				const run = (method, args, msg) =>
					frappe
						.call(`posawesome.posawesome.api.store_pickup.${method}`, {
							delivery_note: frm.doc.name,
							...args,
						})
						.then(() => {
							frappe.show_alert({ message: msg, indicator: "green" });
							frm.reload_doc();
						});

				if (state === "Pending Approval") {
					frm.page.set_primary_action(__("Approve"), () =>
						frappe.confirm(__("Hand over these items and take them out of stock?"), () =>
							run("approve_pickup", {}, __("Pickup approved")),
						),
					);
					frm.add_custom_button(__("Reject"), () =>
						frappe.prompt(
							{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 },
							(v) => run("reject_pickup", { reason: v.reason }, __("Pickup rejected")),
							__("Reject Pickup"),
							__("Reject"),
						),
					);
				} else {
					frm.page.set_primary_action(__("Send Back for Approval"), () =>
						run("resend_pickup", {}, __("Sent back for approval")),
					);
				}
			});
	},
});
