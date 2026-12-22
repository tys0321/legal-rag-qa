export function paginate<T>(items: T[], page: number, pageSize: number) {
  const pageCount = Math.max(1, Math.ceil(items.length / pageSize));
  const safePage = Math.max(1, Math.min(page, pageCount));
  return {
    pageCount,
    safePage,
    slice: items.slice((safePage - 1) * pageSize, safePage * pageSize),
  };
}
