export type Subject = {
  id: string
  title: string
  description: string
  icon: 'leaf' | 'calculator' | 'globe' | 'book'
  materialCount: number
  materials: string[]
  joinCode?: string
}

// Preview data. Replace this catalog when a student-facing subject API is available.
export const subjects: Subject[] = [
  { id: 'biology', title: 'Biology', description: 'Cells, genetics and plant biology', icon: 'leaf', materialCount: 12, materials: ['Plant biology', 'Cell structure & organelles', 'Genetics'] },
  { id: 'mathematics', title: 'Mathematics', description: 'Algebra, calculus and geometry', icon: 'calculator', materialCount: 8, materials: ['Algebra', 'Calculus', 'Geometry'] },
  { id: 'world-history', title: 'World history', description: 'Civilizations, revolutions and society', icon: 'globe', materialCount: 10, materials: ['The Industrial Revolution', 'Ancient civilizations', 'Twentieth-century history'] },
]

export const activities = [
  { id: 'test', title: 'Create a test', description: 'Check your understanding.', icon: 'test', question: 'Which material should your test cover?', request: 'Create a test' },
  { id: 'flashcards', title: 'Make flashcards', description: 'Revise the key ideas.', icon: 'layers', question: 'Which material should the flashcards cover?', request: 'Make flashcards' },
  { id: 'summary', title: 'Create a summary', description: 'Get a clear overview.', icon: 'bookActivity', question: 'Which material would you like to summarise?', request: 'Create a summary' },
] as const

export type Activity = (typeof activities)[number]
export type Message = { id: string; role: 'user' | 'assistant'; text: string; time: number; example?: 'photosynthesis' }
export type Chat = { id: string; subjectId: string; title: string; draft: string; messages: Message[]; saved?: boolean }

const exampleTime = (hour: number, minute: number) => new Date(2026, 10, 28, hour, minute).getTime()

export function initialChats(): Chat[] {
  const rows = [
    ['photosynthesis', 'biology', 'Understanding photosynthesis'],
    ['cells', 'biology', 'Cell structure & organelles'],
    ['revision', 'biology', 'Exam revision plan'],
    ['integration', 'mathematics', 'Integration step by step'],
    ['quadratics', 'mathematics', 'Practice: quadratic equations'],
    ['industrial-revolution', 'world-history', 'The Industrial Revolution'],
    ['essay', 'world-history', 'Essay outline'],
  ]
  return rows.map(([id, subjectId, title]) => ({
    id, subjectId, title, draft: '', messages: id === 'photosynthesis' ? [
      { id: 'example-question', role: 'user', text: 'Can you explain photosynthesis in a simple way?', time: exampleTime(10, 24) },
      { id: 'example-answer', role: 'assistant', text: 'Think of a leaf as a tiny solar-powered kitchen. It takes in sunlight, water, and carbon dioxide, then turns them into food for the plant.', time: exampleTime(10, 24), example: 'photosynthesis' },
      { id: 'example-follow-up', role: 'user', text: 'So the glucose stores the Sun’s energy.\nWhat does the plant use it for?', time: exampleTime(10, 26) },
    ] : [],
  }))
}
