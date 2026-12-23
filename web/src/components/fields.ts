export const FIELD_LABELS: Record<string, string> = {
  software: 'Software Engineering',
  data: 'Data & AI',
  it: 'IT & Infrastructure',
  hardware: 'Hardware & Automation',
  product: 'Product & Design',
  pm: 'Project & Program Mgmt',
  sales: 'Sales & Business Dev',
  marketing: 'Marketing & Comms',
  support: 'Customer Support',
  hr: 'HR & Recruiting',
  finance: 'Finance & Legal',
  operations: 'Operations & Logistics',
  other: 'Other',
}

export const fieldLabel = (code: string) => FIELD_LABELS[code] ?? code
