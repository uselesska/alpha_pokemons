import { demoCompanies } from '../../data/mock.js'

function normalizeCompanyQuery(value) {
  return value.trim().toLowerCase().replaceAll('ё', 'е')
}

export function searchDemoCompanies(value) {
  const query = normalizeCompanyQuery(value)
  if (!query) return { company: undefined, matches: [], noMatches: false }

  const company = demoCompanies.find((item) => normalizeCompanyQuery(item.id) === query)
  if (company) return { company, matches: [], noMatches: false }

  const words = query.split(/\s+/)
  const matches = demoCompanies.filter((item) => {
    const searchableText = normalizeCompanyQuery(`${item.id} ${item.industry} ${item.region}`)
    return words.every((word) => searchableText.includes(word))
  })
  return { company, matches, noMatches: matches.length === 0 }
}
