export function archiveMonthsUrl(member: string, type: string, favorite = false): string {
  const params = new URLSearchParams();
  params.set("member", member);
  if (type) params.set("type", type);
  if (favorite) params.set("favorite", "1");
  return `/api/archive/months?${params.toString()}`;
}
