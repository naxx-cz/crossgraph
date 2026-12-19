export async function GET() {
  const response = await fetch("http://nest-orders/api/orders/1");
  return Response.json(await response.json());
}
