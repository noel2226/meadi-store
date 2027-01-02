export const deliveryStatuses = ["pending", "preparing", "ready_for_pickup", "shipped", "in_transit", "out_for_delivery", "delivered", "failed", "returned", "cancelled"];

export function nextDeliveryStatuses(status, shippedAt) {
  const next = {
    pending: ["preparing", "cancelled"],
    preparing: ["ready_for_pickup", "failed", "cancelled"],
    ready_for_pickup: ["shipped", "failed", "cancelled"],
    shipped: ["in_transit", "out_for_delivery", "delivered", "failed", "returned"],
    in_transit: ["out_for_delivery", "delivered", "failed", "returned"],
    out_for_delivery: ["delivered", "failed", "returned"],
    failed: shippedAt ? ["in_transit", "out_for_delivery", "returned"] : ["preparing", "cancelled"],
  };
  return next[status] || [];
}

export const statusLabel = (status) => status.replaceAll("_", " ");
export const dateLabel = (value) => value ? new Date(value).toLocaleString() : "Not yet";
export const addressPayload = (value) => ({ ...value, district: value.district?.trim() || null, postal_code: value.postal_code?.trim() || null });
