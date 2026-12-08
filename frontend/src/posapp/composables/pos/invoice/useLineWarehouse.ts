import { ref, type Ref } from "vue";

// Per-line pickup store helpers. Everything here is off unless the POS Profile
// has posa_allow_line_warehouse enabled AND the user holds one of the roles in
// posa_line_warehouse_roles (no role defaults in code).

export function canChangeLineWarehouse(profile: any, isReturnInvoice = false): boolean {
	if (!profile || !Number(profile.posa_allow_line_warehouse)) return false;
	if (isReturnInvoice) return false;
	const allowed: string[] = (profile.posa_line_warehouse_roles || [])
		.map((r: any) => r?.role)
		.filter(Boolean);
	if (!allowed.length) return false;
	const userRoles: string[] = (window as any).frappe?.user_roles || [];
	return allowed.some((r) => userRoles.includes(r));
}

// Short label for the narrow Store column: drop the " - ABBR" company suffix,
// keep the first 4 characters. Full name is shown on hover.
export function shortStoreName(name?: string | null): string {
	if (!name) return "";
	const base = String(name).replace(/\s+-\s+[^-]+$/, "").trim() || String(name);
	return base.slice(0, 4);
}

const optionsByCompany: Record<string, Ref<string[]>> = {};
const loading: Record<string, Promise<void> | undefined> = {};

export function useLineWarehouseOptions(company?: string) {
	const key = company || "";
	if (!optionsByCompany[key]) optionsByCompany[key] = ref<string[]>([]);
	const options = optionsByCompany[key];

	const load = async () => {
		if (options.value.length) return;
		if (!loading[key]) {
			loading[key] = (async () => {
				try {
					const r = await (window as any).frappe.call({
						method: "frappe.client.get_list",
						args: {
							doctype: "Warehouse",
							filters: { company, is_group: 0, disabled: 0 },
							fields: ["name"],
							order_by: "name asc",
							limit_page_length: 200,
						},
					});
					options.value = (r?.message || []).map((w: any) => w.name);
				} catch (e) {
					console.error("Failed to load warehouses", e);
				} finally {
					loading[key] = undefined;
				}
			})();
		}
		await loading[key];
	};

	return { options, load };
}

export async function setLineWarehouse(item: any, value: string) {
	if (!value || value === item.warehouse) return;
	item.warehouse = value;
	item._posa_line_warehouse = value;
	item._posa_line_wh_qty = undefined;
	try {
		const r = await (window as any).frappe.call({
			method: "posawesome.posawesome.api.items.get_available_qty",
			args: {
				items: JSON.stringify([
					{ item_code: item.item_code, warehouse: value, batch_no: item.batch_no },
				]),
			},
		});
		item._posa_line_wh_qty = Number(r?.message?.[0]?.available_qty || 0);
	} catch (e) {
		console.error("Failed to fetch store qty", e);
	}
}
