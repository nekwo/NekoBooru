// The Posts page with only this booru ticked.
export const searchOn = ({ source }, q) => ({ path: '/', query: { q: q || undefined, sources: source } })
