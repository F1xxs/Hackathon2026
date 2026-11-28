export interface Teacher {
  id: string
  display_name: string
}

export interface Subject {
  id: string
  name: string
  teacher: Teacher
}

/** Returned only once, from createSubject. Share it with students to join. */
export interface SubjectWithCode extends Subject {
  join_code: string
}

export interface Page<T> {
  items: T[]
  next_cursor: string | null
}
