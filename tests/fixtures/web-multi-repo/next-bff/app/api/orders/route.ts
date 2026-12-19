export async function GET() {
  const response = await fetch("http://nest-orders/api/orders");
  return Response.json(await response.json());
}

export async function POST() {
  await fetch("http://nest-orders/api/orders", { method: "POST" });
  return Response.json({ ok: true }, { status: 201 });
}
