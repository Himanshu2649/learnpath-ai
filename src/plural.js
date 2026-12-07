// "1 lesson", "2 lessons", "0 lessons": a count with the right English noun form.
export const plural = (n, one, many = `${one}s`) => `${n} ${Number(n) === 1 ? one : many}`;
