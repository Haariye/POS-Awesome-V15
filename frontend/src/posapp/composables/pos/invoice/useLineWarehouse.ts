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

const optionsByKey: Record<string, Ref<string[]>> = {};
const loading: Record<string, Promise<void> | undefined> = {};

// Allowed store types from the POS Profile (empty = all stores).
export function pickupWarehouseTypes(profile: any): string[] {
	return (profile?.posa_pickup_warehouse_types || [])
		.map((r: any) => r?.warehouse_type)
		.filter(Boolean)
		.sort();
}

export function useLineWarehouseOptions(profile: any) {
	const company = profile?.company;
	const types = pickupWarehouseTypes(profile);
	const key = `${company || ""}|${types.join(",")}`;
	if (!optionsByKey[key]) optionsByKey[key] = ref<string[]>([]);
	const options = optionsByKey[key];

	const load = async () => {
		if (options.value.length) return;
		if (!loading[key]) {
			loading[key] = (async () => {
				try {
					const filters: Record<string, any> = { company, is_group: 0, disabled: 0 };
					if (types.length) filters.warehouse_type = ["in", types];
					const r = await (window as any).frappe.call({
						method: "frappe.client.get_list",
						args: {
							doctype: "Warehouse",
							filters,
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

// Available qty of one item in each of the given stores: { warehouse: qty }.
export async function fetchStoreQtys(item: any, warehouses: string[]): Promise<Record<string, number>> {
	if (!item?.item_code || !warehouses.length) return {};
	try {
		const r = await (window as any).frappe.call({
			method: "posawesome.posawesome.api.items.get_available_qty",
			args: {
				items: JSON.stringify(
					warehouses.map((wh) => ({ item_code: item.item_code, warehouse: wh, batch_no: item.batch_no })),
				),
			},
		});
		const out: Record<string, number> = {};
		for (const row of r?.message || []) out[row.warehouse] = Number(row.available_qty || 0);
		return out;
	} catch (e) {
		console.error("Failed to fetch store qtys", e);
		return {};
	}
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
