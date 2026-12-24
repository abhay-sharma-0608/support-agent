const API = process.env.NEXT_PUBLIC_API_URL ?? (process.env.NODE_ENV === "production" ? "" : "http://localhost:8010");

export type Request = {
  id: number;
  chat_id: string;
  kind: "refund" | "cancel";
  order_id: string;
  item: string | null;
  amount: number;
  status: "pending" | "approved" | "declined";
  reason: string;
  details: string;
  customer: string;
};
export type Event = {
  id: number;
  kind: "customer" | "agent" | "tool" | "staff";
  text?: string;
  policies?: string[];
  problem?: string | null;
  name?: string;
  arguments?: Record<string, unknown>;
  result?: Record<string, unknown>;
};
export type Chat = { id: string; status: "open" | "with_staff"; customer: string; events: Event[]; requests: Request[] };

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

export async function call<T>(path: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API}${path}`, body === undefined ? { credentials: "include" } : {
      credentials: "include",
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error("The app's server isn't answering. Check that it is running.");
  }
  const data = await res.json().catch(() => null);
  if (!res.ok || !data) throw new ApiError(typeof data?.detail === "string" ? data.detail : "Something went wrong. Please try again.", res.status);
  return data;
}

export const rupees = (n: number) => `₹${n.toLocaleString("en-IN")}`;
export const title = (r: Request) =>
  r.kind === "refund" ? `Refund ${rupees(r.amount)} for ${r.item}` : `Cancel order ${r.order_id} (${rupees(r.amount)})`;
export const statusText = { pending: "Waiting for staff", approved: "Approved", declined: "Declined" };
export type Usage = { left: number | null; why: string };
export type Order = {
  id: string;
  status: "processing" | "shipped" | "delivered" | "cancelled";
  ordered_on: string;
  delivered_on: string | null;
  items: { name: string; price: number; quantity: number; refunded: number }[];
};
export const day = (iso: string) => new Date(`${iso}T00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
